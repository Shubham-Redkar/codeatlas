import logging
import time
from collections import defaultdict, deque
from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import quote, urlparse, urlunparse
from uuid import UUID

import httpx
from fastapi import APIRouter, Cookie, Header, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse

from ...core.config import Settings, get_settings
from ...core.security import (
    REAUTH_OPERATION_ASSURANCE_POLICY,
    create_reauth_handoff_token,
    decode_oauth_state_token,
)
from ...database.repositories import consume_security_token
from ...schemas.account import (
    AccountIdentitiesResponse,
    AccountProfileUpdateRequest,
    ChangePasswordRequest,
    IdentityLinkStartResponse,
    OAuthReauthStartRequest,
    OAuthReauthStartResponse,
    ReauthenticatePasswordRequest,
    ReauthenticateResponse,
    SetPasswordRequest,
    SupportedProvider,
)
from ...schemas.auth import TokenResponse, UserResponse
from ...services.account import (
    change_existing_password,
    exchange_oauth_reauth_handoff,
    get_connected_identities,
    reauthenticate_with_password,
    set_initial_password,
    start_identity_linking,
    start_oauth_reauthentication,
    unlink_user_identity,
    update_account_profile,
    verify_active_reauth_session_and_identity,
)
from ...services.auth import validate_google_id_token
from ..dependencies import CurrentUserDep, SensitiveSessionDep, SessionDep
from .auth import OAUTH_STATE_COOKIE, _set_refresh_cookie

logger = logging.getLogger(__name__)

REAUTH_OAUTH_STATE_COOKIE = "codeatlas_reauth_oauth_state"
REAUTH_HANDOFF_COOKIE = "codeatlas_reauth_handoff"
COOKIE_PATH = "/"
_PASSWORD_FAILURE_WINDOW_SECONDS = 60
_PASSWORD_FAILURE_MAX_ATTEMPTS = 5
_MAX_THROTTLE_BUCKETS = 4096
_password_failure_attempts: dict[tuple[str, str], deque[float]] = defaultdict(deque)


def _is_secure_cookie(settings: Settings) -> bool:
    return settings.environment == "production" or settings.frontend_origin.startswith("https")


def _prune_expired_throttle_buckets(now: float) -> None:
    cutoff = now - _PASSWORD_FAILURE_WINDOW_SECONDS
    stale_keys = [k for k, q in _password_failure_attempts.items() if not q or q[-1] < cutoff]
    for k in stale_keys:
        _password_failure_attempts.pop(k, None)
    while len(_password_failure_attempts) >= _MAX_THROTTLE_BUCKETS:
        oldest_key = next(iter(_password_failure_attempts))
        _password_failure_attempts.pop(oldest_key, None)


def _check_password_attempt_limit(user_id: UUID, client_ip: str | None) -> None:
    key = (str(user_id), client_ip or "unknown")
    now = time.monotonic()
    cutoff = now - _PASSWORD_FAILURE_WINDOW_SECONDS
    bucket = _password_failure_attempts.get(key)
    if bucket is None:
        return
    while bucket and bucket[0] < cutoff:
        bucket.popleft()
    if not bucket:
        _password_failure_attempts.pop(key, None)
        return
    if len(bucket) >= _PASSWORD_FAILURE_MAX_ATTEMPTS:
        retry_after = max(1, int(bucket[0] + _PASSWORD_FAILURE_WINDOW_SECONDS - now))
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed password attempts. Please wait before retrying.",
            headers={"Retry-After": str(retry_after)},
        )


def _record_password_failure(user_id: UUID, client_ip: str | None) -> None:
    now = time.monotonic()
    if len(_password_failure_attempts) >= _MAX_THROTTLE_BUCKETS:
        _prune_expired_throttle_buckets(now)
    key = (str(user_id), client_ip or "unknown")
    _password_failure_attempts[key].append(now)


def _clear_password_failures(user_id: UUID, client_ip: str | None) -> None:
    _password_failure_attempts.pop((str(user_id), client_ip or "unknown"), None)


router = APIRouter(
    prefix="/account",
    tags=["account"],
)


@router.patch(
    "/profile",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
)
async def update_profile(
    request_data: AccountProfileUpdateRequest,
    current_user: CurrentUserDep,
    session: SessionDep,
) -> UserResponse:
    """Update supported non-sensitive profile fields for the authenticated user."""
    return await update_account_profile(
        session=session,
        user=current_user,
        request=request_data,
    )


@router.get(
    "/identities",
    response_model=AccountIdentitiesResponse,
    status_code=status.HTTP_200_OK,
)
async def list_identities(
    current_user: CurrentUserDep,
    session: SessionDep,
) -> AccountIdentitiesResponse:
    """List locally configured authentication methods for the authenticated user."""
    return await get_connected_identities(
        session=session,
        user=current_user,
    )


@router.post(
    "/reauthenticate",
    response_model=ReauthenticateResponse,
    status_code=status.HTTP_200_OK,
)
async def reauthenticate_password(
    request_data: ReauthenticatePasswordRequest,
    request: Request,
    response: Response,
    ctx: SensitiveSessionDep,
) -> ReauthenticateResponse:
    """Verify current password and issue a short-lived, single-use reauthentication proof."""
    client_ip = request.client.host if request.client else None
    _check_password_attempt_limit(ctx.user.id, client_ip)
    response.headers["Cache-Control"] = "no-store"
    try:
        result = await reauthenticate_with_password(ctx=ctx, request=request_data)
    except HTTPException as exc:
        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            _record_password_failure(ctx.user.id, client_ip)
        raise
    _clear_password_failures(ctx.user.id, client_ip)
    return result


def _reauth_redirect(
    settings: Settings,
    *,
    reauth_status: str,
    reason: str | None = None,
) -> RedirectResponse:
    base = settings.frontend_origin.rstrip("/")
    url = f"{base}/?section=settings&reauth_status={quote(reauth_status)}"
    if reason:
        url = f"{url}&reason={quote(reason)}"
    return RedirectResponse(url=url, status_code=status.HTTP_302_FOUND)


def _delete_reauth_oauth_state_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=REAUTH_OAUTH_STATE_COOKIE,
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=_is_secure_cookie(settings),
    )


def _delete_reauth_handoff_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=REAUTH_HANDOFF_COOKIE,
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=_is_secure_cookie(settings),
    )


def _resolve_oauth_reauth_redirect_uri(
    request: Request,
    provider: SupportedProvider,
    settings: Settings,
) -> str:
    """
    Build the OAuth reauthentication callback URI using the configured provider
    redirect origin and any reverse-proxy path prefix (e.g. ``/api/backend``),
    falling back to request.url_for when no valid provider redirect URI is configured.
    """
    configured_redirect = (
        settings.google_redirect_uri if provider == "google" else settings.github_redirect_uri
    )
    callback_path = str(request.app.url_path_for("oauth_reauth_callback", provider=provider))
    if configured_redirect:
        parsed = urlparse(configured_redirect)
        if parsed.scheme in {"http", "https"} and parsed.netloc:
            prefix = ""
            api_marker = "/api/v1/"
            if api_marker in parsed.path:
                prefix = parsed.path.split(api_marker, 1)[0].rstrip("/")
            return urlunparse(
                (parsed.scheme, parsed.netloc, f"{prefix}{callback_path}", "", "", "")
            )
    return str(request.url_for("oauth_reauth_callback", provider=provider))


@router.post(
    "/reauthenticate/oauth/{provider}/start",
    response_model=OAuthReauthStartResponse,
    status_code=status.HTTP_200_OK,
)
async def start_oauth_reauth(
    provider: SupportedProvider,
    request_data: OAuthReauthStartRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    ctx: SensitiveSessionDep,
) -> OAuthReauthStartResponse:
    """Initiate a session-bound OAuth identity re-verification flow."""
    settings = get_settings()
    redirect_uri = _resolve_oauth_reauth_redirect_uri(request, provider, settings)
    auth_url, state_token = await start_oauth_reauthentication(
        session=session,
        ctx=ctx,
        provider=provider,
        request=request_data,
        redirect_uri=redirect_uri,
    )
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        key=REAUTH_OAUTH_STATE_COOKIE,
        value=state_token,
        max_age=600,
        expires=600,
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=_is_secure_cookie(settings),
    )
    return OAuthReauthStartResponse(authorization_url=auth_url)


@router.get(
    "/reauthenticate/oauth/{provider}/callback",
    name="oauth_reauth_callback",
    status_code=status.HTTP_302_FOUND,
)
async def oauth_reauth_callback(
    provider: SupportedProvider,
    request: Request,
    session: SessionDep,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    reauth_oauth_state_cookie: Annotated[
        str | None, Cookie(alias=REAUTH_OAUTH_STATE_COOKIE)
    ] = None,
) -> RedirectResponse:
    """Handle OAuth callback for sensitive-operation re-verification and set handoff cookie."""
    settings = get_settings()

    def _fail(reason: str) -> RedirectResponse:
        logger.warning("OAuth reauth callback failed: provider=%s reason=%s", provider, reason)
        resp = _reauth_redirect(settings, reauth_status="error", reason=reason)
        _delete_reauth_oauth_state_cookie(resp, settings)
        return resp

    if error:
        return _fail(f"provider_{error}")

    if not code or not state or not reauth_oauth_state_cookie:
        return _fail("missing_callback_parameters")

    try:
        state_payload = decode_oauth_state_token(
            reauth_oauth_state_cookie,
            settings=settings,
            expected_intent="reauthenticate",
        )
    except HTTPException:
        return _fail("invalid_state")

    if state_payload.get("provider") != provider:
        return _fail("provider_mismatch")

    if state_payload.get("state") != state:
        return _fail("state_mismatch")

    jti = str(state_payload.get("jti") or "")
    exp = int(state_payload.get("exp") or 0)
    code_verifier = str(state_payload.get("code_verifier") or "")
    nonce = str(state_payload.get("nonce") or "")
    expected_subject = str(state_payload.get("expected_subject") or "")
    op = str(state_payload.get("op") or "")
    target = state_payload.get("target")

    try:
        user_id = UUID(str(state_payload.get("sub")))
        session_family = UUID(str(state_payload.get("sid")))
        expected_sv_raw = state_payload.get("sv")
        if expected_sv_raw is None or isinstance(expected_sv_raw, bool):
            return _fail("invalid_state_claims")
        expected_sv = int(expected_sv_raw)
    except (ValueError, TypeError):
        return _fail("invalid_state_claims")

    if not jti or not code_verifier or not expected_subject or not op:
        return _fail("invalid_state_claims")

    if provider == "github":
        return _fail("unsupported_assurance")

    if op == "unlink_identity" and target == provider:
        return _fail("unsupported_assurance")

    try:
        consumed = await consume_security_token(
            session,
            purpose="oauth_reauth",
            jti=jti,
            expires_at=datetime.fromtimestamp(exp, tz=UTC),
        )
        if consumed:
            await session.commit()
    except Exception:
        logger.exception("Durable OAuth reauth replay check failed for jti=%s", jti)
        return _fail("server_error")

    if not consumed:
        return _fail("replayed_state")

    pre_user = await verify_active_reauth_session_and_identity(
        session,
        user_id=user_id,
        session_family=session_family,
        provider=provider,
        expected_subject=expected_subject,
        expected_security_version=expected_sv,
    )
    if pre_user is None:
        return _fail("session_or_identity_invalid")

    redirect_uri = _resolve_oauth_reauth_redirect_uri(request, provider, settings)

    try:
        if provider == "google":
            if not settings.google_client_id or not settings.google_client_secret:
                return _fail("provider_not_configured")
            async with httpx.AsyncClient(timeout=15.0) as client:
                token_resp = await client.post(
                    "https://oauth2.googleapis.com/token",
                    data={
                        "client_id": settings.google_client_id,
                        "client_secret": settings.google_client_secret,
                        "code": code,
                        "code_verifier": code_verifier,
                        "grant_type": "authorization_code",
                        "redirect_uri": redirect_uri,
                    },
                )
            if token_resp.status_code != 200:
                return _fail("token_exchange_failed")
            token_data = token_resp.json()
            id_token = token_data.get("id_token")
            if not id_token:
                return _fail("missing_id_token")

            id_claims = validate_google_id_token(id_token, expected_nonce=nonce, settings=settings)
            if str(id_claims.get("sub") or "") != expected_subject:
                return _fail("subject_mismatch")

            auth_time_raw = id_claims.get("auth_time")
            if auth_time_raw is None:
                logger.info(
                    "Google OAuth reauth ID token omitted auth_time; granting google_session_reauth"
                )
                assurance_level = "google_session_reauth"
                auth_verified_at = None
            else:
                if isinstance(auth_time_raw, bool) or not isinstance(auth_time_raw, int):
                    return _fail("invalid_auth_time")
                auth_time = auth_time_raw
                now_ts = int(datetime.now(UTC).timestamp())
                if auth_time > now_ts + 30:
                    return _fail("future_auth_time")
                if now_ts - auth_time > 300:
                    return _fail("stale_auth_time")

                assurance_level = "google_fresh_reauth"
                auth_verified_at = auth_time
        else:
            if not settings.github_client_id or not settings.github_client_secret:
                return _fail("provider_not_configured")
            async with httpx.AsyncClient(timeout=15.0) as client:
                token_resp = await client.post(
                    "https://github.com/login/oauth/access_token",
                    data={
                        "client_id": settings.github_client_id,
                        "client_secret": settings.github_client_secret,
                        "code": code,
                        "code_verifier": code_verifier,
                        "redirect_uri": redirect_uri,
                    },
                    headers={"Accept": "application/json"},
                )
                if token_resp.status_code != 200:
                    return _fail("token_exchange_failed")
                gh_access_token = token_resp.json().get("access_token")
                if not gh_access_token:
                    return _fail("missing_provider_token")
                user_resp = await client.get(
                    "https://api.github.com/user",
                    headers={
                        "Authorization": f"Bearer {gh_access_token}",
                        "Accept": "application/vnd.github+json",
                    },
                )
                if user_resp.status_code != 200:
                    return _fail("provider_userinfo_failed")
                gh_user = user_resp.json()
                if str(gh_user.get("id") or "") != expected_subject:
                    return _fail("subject_mismatch")

            assurance_level = "github_session_reauth"
            auth_verified_at = int(datetime.now(UTC).timestamp())
    except HTTPException:
        return _fail("token_validation_failed")
    except Exception:
        logger.exception("OAuth reauthentication provider verification failed.")
        return _fail("provider_communication_failed")

    if assurance_level not in REAUTH_OPERATION_ASSURANCE_POLICY.get(op, frozenset()):
        return _fail("unsupported_assurance")

    # Re-verify session, identity, and security_version after external HTTP calls
    post_user = await verify_active_reauth_session_and_identity(
        session,
        user_id=user_id,
        session_family=session_family,
        provider=provider,
        expected_subject=expected_subject,
        expected_security_version=expected_sv,
    )
    if post_user is None:
        return _fail("session_or_identity_invalid")

    handoff_token = create_reauth_handoff_token(
        user_id=post_user.id,
        session_family=session_family,
        purpose=op,
        target=str(target) if target is not None else None,
        assurance_level=assurance_level,
        security_version=post_user.security_version,
        auth_verified_at=auth_verified_at,
        settings=settings,
    )

    resp = _reauth_redirect(settings, reauth_status="success")
    _delete_reauth_oauth_state_cookie(resp, settings)
    resp.set_cookie(
        key=REAUTH_HANDOFF_COOKIE,
        value=handoff_token,
        max_age=120,
        expires=120,
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=_is_secure_cookie(settings),
    )
    return resp


@router.post(
    "/reauthenticate/exchange",
    response_model=ReauthenticateResponse,
    status_code=status.HTTP_200_OK,
)
async def exchange_reauth_handoff(
    response: Response,
    session: SessionDep,
    ctx: SensitiveSessionDep,
    reauth_handoff_cookie: Annotated[str | None, Cookie(alias=REAUTH_HANDOFF_COOKIE)] = None,
) -> ReauthenticateResponse:
    """Exchange the HttpOnly OAuth reauthentication handoff cookie for a single-use proof."""
    settings = get_settings()
    response.headers["Cache-Control"] = "no-store"
    _delete_reauth_handoff_cookie(response, settings)
    return await exchange_oauth_reauth_handoff(
        session=session,
        ctx=ctx,
        handoff_token=reauth_handoff_cookie,
    )


@router.post(
    "/password/set",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
)
async def set_password_route(
    request_data: SetPasswordRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    ctx: SensitiveSessionDep,
    x_reauth_token: Annotated[str | None, Header(alias="X-Reauth-Token")] = None,
) -> TokenResponse:
    """Set an initial password on an OAuth-only account after fresh reauthentication."""
    response.headers["Cache-Control"] = "no-store"
    token_response, new_raw_refresh = await set_initial_password(
        session=session,
        ctx=ctx,
        reauth_token=x_reauth_token,
        request=request_data,
        user_agent=request.headers.get("user-agent"),
        ip_address=request.client.host if request.client else None,
    )
    _set_refresh_cookie(response, new_raw_refresh)
    return token_response


@router.post(
    "/password/change",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
)
async def change_password_route(
    request_data: ChangePasswordRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    ctx: SensitiveSessionDep,
) -> TokenResponse:
    """Change an existing password, revoke other sessions, and rotate the current session."""
    client_ip = request.client.host if request.client else None
    _check_password_attempt_limit(ctx.user.id, client_ip)
    response.headers["Cache-Control"] = "no-store"
    try:
        token_response, new_raw_refresh = await change_existing_password(
            session=session,
            ctx=ctx,
            request=request_data,
            user_agent=request.headers.get("user-agent"),
            ip_address=client_ip,
        )
    except HTTPException as exc:
        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            _record_password_failure(ctx.user.id, client_ip)
        raise
    _clear_password_failures(ctx.user.id, client_ip)
    _set_refresh_cookie(response, new_raw_refresh)
    return token_response


@router.post(
    "/identities/{provider}/link",
    response_model=IdentityLinkStartResponse,
    status_code=status.HTTP_200_OK,
)
async def link_identity_start(
    provider: SupportedProvider,
    response: Response,
    session: SessionDep,
    ctx: SensitiveSessionDep,
    x_reauth_token: Annotated[str | None, Header(alias="X-Reauth-Token")] = None,
) -> IdentityLinkStartResponse:
    """Initiate explicit OAuth identity linking for an authenticated account."""
    settings = get_settings()
    auth_url, state_token, max_age_seconds = await start_identity_linking(
        session=session,
        ctx=ctx,
        provider=provider,
        reauth_token=x_reauth_token,
    )
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        key=OAUTH_STATE_COOKIE,
        value=state_token,
        max_age=max_age_seconds,
        expires=max_age_seconds,
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=_is_secure_cookie(settings),
    )
    return IdentityLinkStartResponse(authorization_url=auth_url)


@router.delete(
    "/identities/{provider}",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
)
async def unlink_identity_route(
    provider: SupportedProvider,
    request: Request,
    response: Response,
    session: SessionDep,
    ctx: SensitiveSessionDep,
    x_reauth_token: Annotated[str | None, Header(alias="X-Reauth-Token")] = None,
) -> TokenResponse:
    """Atomically unlink an external OAuth identity while enforcing last-method protection."""
    response.headers["Cache-Control"] = "no-store"
    token_response, new_raw_refresh = await unlink_user_identity(
        session=session,
        ctx=ctx,
        provider=provider,
        reauth_token=x_reauth_token,
        user_agent=request.headers.get("user-agent"),
        ip_address=request.client.host if request.client else None,
    )
    _set_refresh_cookie(response, new_raw_refresh)
    return token_response
