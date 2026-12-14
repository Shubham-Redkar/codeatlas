import logging
from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

import httpx
from fastapi import APIRouter, Cookie, Header, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse

from ...core.config import Settings, get_settings
from ...core.security import create_reauth_handoff_token, decode_oauth_state_token
from ...database.repositories import consume_security_token
from ...schemas.account import (
    AccountIdentitiesResponse,
    AccountProfileUpdateRequest,
    ChangePasswordRequest,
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
    start_oauth_reauthentication,
    update_account_profile,
    verify_active_reauth_session_and_identity,
)
from ...services.auth import validate_google_id_token
from ..dependencies import CurrentUserDep, SensitiveSessionDep, SessionDep
from .auth import _set_refresh_cookie

logger = logging.getLogger(__name__)

REAUTH_OAUTH_STATE_COOKIE = "codeatlas_reauth_oauth_state"
REAUTH_HANDOFF_COOKIE = "codeatlas_reauth_handoff"
COOKIE_PATH = "/"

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
    response: Response,
    ctx: SensitiveSessionDep,
) -> ReauthenticateResponse:
    """Verify current password and issue a short-lived, single-use reauthentication proof."""
    response.headers["Cache-Control"] = "no-store"
    return await reauthenticate_with_password(ctx=ctx, request=request_data)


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
        secure=settings.frontend_origin.startswith("https"),
    )


def _delete_reauth_handoff_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=REAUTH_HANDOFF_COOKIE,
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=settings.frontend_origin.startswith("https"),
    )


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
    redirect_uri = str(request.url_for("oauth_reauth_callback", provider=provider))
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
        secure=settings.frontend_origin.startswith("https"),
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
    except (ValueError, TypeError):
        return _fail("invalid_state_claims")

    if not jti or not code_verifier or not expected_subject or not op:
        return _fail("invalid_state_claims")

    if provider == "github" and op == "set_password":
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
    )
    if pre_user is None:
        return _fail("session_or_identity_invalid")

    redirect_uri = str(request.url_for("oauth_reauth_callback", provider=provider))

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
            if auth_time_raw is not None:
                try:
                    auth_time = int(auth_time_raw)
                except (ValueError, TypeError):
                    return _fail("invalid_auth_time")
                now_ts = int(datetime.now(UTC).timestamp())
                if now_ts - auth_time > 330 or auth_time > now_ts + 60:
                    return _fail("stale_auth_time")

            assurance_level = "google_fresh_reauth"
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
    except HTTPException:
        return _fail("token_validation_failed")
    except Exception:
        logger.exception("OAuth reauthentication provider verification failed.")
        return _fail("provider_communication_failed")

    # Re-verify session and identity after external HTTP calls
    post_user = await verify_active_reauth_session_and_identity(
        session,
        user_id=user_id,
        session_family=session_family,
        provider=provider,
        expected_subject=expected_subject,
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
        secure=settings.frontend_origin.startswith("https"),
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
    response.headers["Cache-Control"] = "no-store"
    token_response, new_raw_refresh = await change_existing_password(
        session=session,
        ctx=ctx,
        request=request_data,
        user_agent=request.headers.get("user-agent"),
        ip_address=request.client.host if request.client else None,
    )
    _set_refresh_cookie(response, new_raw_refresh)
    return token_response
