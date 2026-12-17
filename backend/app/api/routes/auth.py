import logging
from datetime import UTC, datetime
from typing import Annotated, Any
from urllib.parse import quote, urlencode
from uuid import UUID

import httpx
from fastapi import APIRouter, Cookie, Header, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.config import Settings, get_settings
from ...core.security import (
    REAUTH_OPERATION_ASSURANCE_POLICY,
    create_oauth_state_token,
    decode_oauth_state_token,
    generate_pkce_pair,
    generate_secure_random_token,
    hash_token,
)
from ...database.repositories import (
    consume_security_token,
    get_refresh_token_by_hash,
    get_user_by_id,
)
from ...schemas.account import SupportedProvider
from ...schemas.auth import (
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from ...services.account import IdentityLinkCallbackError, complete_oauth_identity_linking
from ...services.auth import (
    GITHUB_EMAILS_ENDPOINT,
    GITHUB_USER_ENDPOINT,
    authenticate_user,
    extract_verified_github_email,
    handle_github_oauth_callback,
    handle_google_oauth_callback,
    logout_user_session,
    refresh_user_session,
    register_user,
    validate_google_id_token,
)
from ...services.quotas import reserve_registration_quotas
from ..dependencies import CurrentUserDep, SessionDep

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/auth",
    tags=["auth"],
)

COOKIE_NAME = "codeatlas_refresh_token"
OAUTH_STATE_COOKIE = "codeatlas_oauth_state"
COOKIE_PATH = "/"


class RefreshRequest(BaseModel):
    """Optional payload fallback for clients that do not use cookies."""

    refresh_token: str | None = Field(default=None, description="Raw refresh token string.")


def _set_refresh_cookie(response: Response, raw_token: str) -> None:
    settings = get_settings()
    max_age = settings.jwt_refresh_token_expire_days * 86400
    is_secure = settings.frontend_origin.startswith("https")

    response.set_cookie(
        key=COOKIE_NAME,
        value=raw_token,
        max_age=max_age,
        expires=max_age,
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=is_secure,
    )


def _delete_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    is_secure = settings.frontend_origin.startswith("https")
    response.delete_cookie(
        key=COOKIE_NAME,
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=is_secure,
    )


def _delete_oauth_state_cookie(response: Response) -> None:
    settings = get_settings()
    is_secure = settings.frontend_origin.startswith("https")
    response.delete_cookie(
        key=OAUTH_STATE_COOKIE,
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=is_secure,
    )


def _error_redirect(settings: Settings, error: str, detail: str | None = None) -> RedirectResponse:
    frontend_callback = f"{settings.frontend_origin.rstrip('/')}/auth/callback"
    params: dict[str, str] = {"error": error}
    if detail:
        params["detail"] = detail
    resp = RedirectResponse(
        url=f"{frontend_callback}?{urlencode(params)}",
        status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    )
    _delete_oauth_state_cookie(resp)
    return resp


def _link_redirect(
    settings: Settings,
    *,
    provider: SupportedProvider,
    link_status: str,
    reason: str | None = None,
) -> RedirectResponse:
    base = settings.frontend_origin.rstrip("/")
    url = f"{base}/?section=settings&link_status={quote(link_status)}&provider={quote(provider)}"
    if reason:
        url = f"{url}&reason={quote(reason)}"
    return RedirectResponse(url=url, status_code=status.HTTP_302_FOUND)


async def _handle_oauth_link_callback(
    *,
    provider: SupportedProvider,
    request: Request,
    session: SessionDep,
    settings: Settings,
    state_payload: dict[str, Any],
    code: str | None,
    state: str | None,
    error: str | None,
    refresh_cookie: str | None,
    user_agent: str | None,
) -> RedirectResponse:
    """
    Handle intent=link_identity OAuth callback using the shared registered redirect URI.
    Never falls back to login or registration on any failure.
    """

    def _fail(reason: str) -> RedirectResponse:
        resp = _link_redirect(settings, provider=provider, link_status="error", reason=reason)
        _delete_oauth_state_cookie(resp)
        return resp

    if error:
        return _fail(f"provider_{error}")

    if not code or not state:
        return _fail("missing_callback_parameters")

    if state_payload.get("provider") != provider or state_payload.get("target") != provider:
        return _fail("provider_mismatch")

    if state_payload.get("state") != state:
        return _fail("state_mismatch")

    jti = str(state_payload.get("jti") or "")
    exp = int(state_payload.get("exp") or 0)
    code_verifier = str(state_payload.get("code_verifier") or "")
    nonce = str(state_payload.get("nonce") or "")
    assurance = str(state_payload.get("assurance") or "")
    auth_deadline = int(state_payload.get("auth_deadline") or 0)

    try:
        user_id = UUID(str(state_payload.get("sub")))
        session_family = UUID(str(state_payload.get("sid")))
        sv_raw = state_payload.get("sv")
        if sv_raw is None or isinstance(sv_raw, bool):
            return _fail("invalid_state_claims")
        expected_sv = int(sv_raw)
    except (ValueError, TypeError):
        return _fail("invalid_state_claims")

    if not jti or not code_verifier or not auth_deadline:
        return _fail("invalid_state_claims")

    if assurance not in REAUTH_OPERATION_ASSURANCE_POLICY.get("link_identity", frozenset()):
        return _fail("insufficient_assurance")

    now_ts = int(datetime.now(UTC).timestamp())
    if now_ts > auth_deadline:
        return _fail("expired_linking_transaction")

    if not refresh_cookie:
        return _fail("missing_refresh_session")

    # Stage A: Validate active initiating session & user before state consumption
    stored_refresh = await get_refresh_token_by_hash(session, hash_token(refresh_cookie))
    if stored_refresh is None or stored_refresh.is_revoked:
        return _fail("session_or_identity_invalid")

    refresh_exp = stored_refresh.expires_at
    if refresh_exp.tzinfo is None:
        refresh_exp = refresh_exp.replace(tzinfo=UTC)
    if (
        refresh_exp <= datetime.now(UTC)
        or stored_refresh.user_id != user_id
        or stored_refresh.token_family != session_family
    ):
        return _fail("session_switched")

    pre_user = await get_user_by_id(session, user_id)
    if pre_user is None or not pre_user.is_active:
        return _fail("session_or_identity_invalid")
    if pre_user.security_version != expected_sv:
        return _fail("security_version_changed")

    # Stage B: Atomically consume linking OAuth state before external HTTP calls
    try:
        consumed = await consume_security_token(
            session,
            purpose="oauth_link",
            jti=jti,
            expires_at=datetime.fromtimestamp(exp, tz=UTC),
        )
        if consumed:
            await session.commit()
    except Exception:
        logger.exception("Durable OAuth link replay check failed for jti=%s", jti)
        return _fail("server_error")

    if not consumed:
        return _fail("replayed_state")

    # Stage C: Exchange code and validate provider identity (no DB locks held)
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
                        "redirect_uri": settings.google_redirect_uri,
                    },
                )
            if token_resp.status_code != 200:
                return _fail("token_exchange_failed")
            id_token = token_resp.json().get("id_token")
            if not id_token:
                return _fail("missing_id_token")

            id_claims = validate_google_id_token(id_token, expected_nonce=nonce, settings=settings)
            if id_claims.get("email_verified") is not True:
                return _fail("invalid_provider_identity")
            provider_user_id = str(id_claims.get("sub") or "").strip()
            if not provider_user_id:
                return _fail("invalid_provider_identity")
            provider_email = str(id_claims.get("email") or "").strip().lower() or None
            is_email_verified = True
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
                        "redirect_uri": settings.github_redirect_uri,
                    },
                    headers={"Accept": "application/json"},
                )
                if token_resp.status_code != 200:
                    return _fail("token_exchange_failed")
                gh_access_token = token_resp.json().get("access_token")
                if not gh_access_token:
                    return _fail("missing_provider_token")
                gh_headers = {
                    "Authorization": f"Bearer {gh_access_token}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                }
                user_resp = await client.get(GITHUB_USER_ENDPOINT, headers=gh_headers)
                if user_resp.status_code != 200:
                    return _fail("provider_userinfo_failed")
                gh_user = user_resp.json()
                github_id = gh_user.get("id")
                if not github_id:
                    return _fail("invalid_provider_identity")
                provider_user_id = str(github_id).strip()

                emails_resp = await client.get(GITHUB_EMAILS_ENDPOINT, headers=gh_headers)
                if emails_resp.status_code != 200:
                    return _fail("provider_userinfo_failed")
                provider_email = extract_verified_github_email(
                    emails_data=emails_resp.json(),
                    fallback_email=gh_user.get("email"),
                )
                is_email_verified = True
    except HTTPException:
        return _fail("invalid_provider_identity")
    except Exception:
        logger.exception("OAuth identity linking provider verification failed.")
        return _fail("provider_communication_failed")

    # Stage D: Transactional identity association & security-version/session policy
    try:
        outcome, new_raw_refresh = await complete_oauth_identity_linking(
            session=session,
            user_id=user_id,
            session_family=session_family,
            raw_refresh_cookie=refresh_cookie,
            expected_sv=expected_sv,
            auth_deadline=auth_deadline,
            provider=provider,
            provider_user_id=provider_user_id,
            provider_email=provider_email,
            is_email_verified=is_email_verified,
            user_agent=user_agent,
            ip_address=request.client.host if request.client else None,
        )
    except IdentityLinkCallbackError as exc:
        return _fail(exc.reason)
    except Exception:
        logger.exception("Unexpected database error during identity linking.")
        return _fail("server_error")

    resp = _link_redirect(settings, provider=provider, link_status=outcome)
    _delete_oauth_state_cookie(resp)
    if new_raw_refresh is not None:
        _set_refresh_cookie(resp, new_raw_refresh)
    return resp


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register(
    request_data: UserRegisterRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    user_agent: Annotated[str | None, Header()] = None,
) -> TokenResponse:
    """Register a new user account, return an access token, and set an HttpOnly refresh cookie."""
    client_ip = request.client.host if request.client else None
    if type(session) is AsyncSession:
        await reserve_registration_quotas(session, client_ip=client_ip)
    user, access_token, raw_refresh_token, expires_in = await register_user(
        session=session,
        request=request_data,
        user_agent=user_agent,
        ip_address=client_ip,
    )

    _set_refresh_cookie(response, raw_refresh_token)

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
)
async def login(
    request_data: UserLoginRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    user_agent: Annotated[str | None, Header()] = None,
) -> TokenResponse:
    """Authenticate email & password, return an access token, and set an HttpOnly refresh cookie."""
    client_ip = request.client.host if request.client else None
    user, access_token, raw_refresh_token, expires_in = await authenticate_user(
        session=session,
        request=request_data,
        user_agent=user_agent,
        ip_address=client_ip,
    )

    _set_refresh_cookie(response, raw_refresh_token)

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


@router.post(
    "/refresh",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
)
async def refresh(
    request: Request,
    response: Response,
    session: SessionDep,
    body: RefreshRequest | None = None,
    cookie_token: Annotated[str | None, Cookie(alias=COOKIE_NAME)] = None,
    user_agent: Annotated[str | None, Header()] = None,
) -> TokenResponse:
    """Rotate refresh token and issue a new access token."""
    raw_token = cookie_token or (body.refresh_token if body else None)
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    client_ip = request.client.host if request.client else None
    user, access_token, new_raw_refresh, expires_in = await refresh_user_session(
        session=session,
        raw_refresh_token=raw_token,
        user_agent=user_agent,
        ip_address=client_ip,
    )

    _set_refresh_cookie(response, new_raw_refresh)

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


@router.post(
    "/logout",
    status_code=status.HTTP_200_OK,
)
async def logout(
    response: Response,
    session: SessionDep,
    body: RefreshRequest | None = None,
    cookie_token: Annotated[str | None, Cookie(alias=COOKIE_NAME)] = None,
) -> dict[str, str]:
    """Revoke refresh session and clear the refresh cookie."""
    raw_token = cookie_token or (body.refresh_token if body else None)
    await logout_user_session(session, raw_token)
    _delete_refresh_cookie(response)
    return {"message": "Logged out successfully."}


@router.get(
    "/me",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
)
async def get_current_user_profile(
    current_user: CurrentUserDep,
) -> UserResponse:
    """Return the profile of the currently authenticated user."""
    return UserResponse.model_validate(current_user)


@router.get(
    "/google/start",
    status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    response_class=RedirectResponse,
)
async def google_auth_start() -> Response:
    """
    Initiate Google OAuth 2.0 / OpenID Connect Authorization Code Flow with PKCE.

    Generates PKCE verifier + S256 challenge, random state and nonce,
    stores them in a signed HttpOnly temporary state cookie, and redirects
    the browser to Google's authorization endpoint.
    """
    settings = get_settings()
    if not settings.google_client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google OAuth is not configured on the server (missing client ID).",
        )

    code_verifier, code_challenge = generate_pkce_pair()
    state = generate_secure_random_token(32)
    nonce = generate_secure_random_token(32)

    state_token = create_oauth_state_token(
        state=state,
        code_verifier=code_verifier,
        nonce=nonce,
        settings=settings,
    )

    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "nonce": nonce,
        "prompt": "select_account",
    }
    google_auth_url = f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"

    is_secure = settings.frontend_origin.startswith("https")
    response = RedirectResponse(
        url=google_auth_url,
        status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    )
    response.set_cookie(
        key=OAUTH_STATE_COOKIE,
        value=state_token,
        max_age=600,
        expires=600,
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=is_secure,
    )
    return response


@router.get(
    "/google/callback",
    status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    response_class=RedirectResponse,
)
async def google_auth_callback(
    request: Request,
    session: SessionDep,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
    oauth_state_cookie: Annotated[str | None, Cookie(alias=OAUTH_STATE_COOKIE)] = None,
    refresh_cookie: Annotated[str | None, Cookie(alias=COOKIE_NAME)] = None,
    user_agent: Annotated[str | None, Header()] = None,
) -> Response:
    """
    Process Google OAuth callback (shared dispatcher for login and explicit link_identity).
    """
    settings = get_settings()

    if oauth_state_cookie:
        try:
            pre_payload = decode_oauth_state_token(
                oauth_state_cookie,
                settings=settings,
                allowed_intents=frozenset({"login", "link_identity"}),
            )
        except HTTPException as exc:
            if not error:
                resp = _error_redirect(settings, "invalid_state_intent", str(exc.detail))
                _delete_oauth_state_cookie(resp)
                return resp
            pre_payload = None
        if pre_payload and pre_payload.get("intent") == "link_identity":
            return await _handle_oauth_link_callback(
                provider="google",
                request=request,
                session=session,
                settings=settings,
                state_payload=pre_payload,
                code=code,
                state=state,
                error=error,
                refresh_cookie=refresh_cookie,
                user_agent=user_agent,
            )

    if error:
        logger.warning("Google OAuth error callback: error=%s desc=%s", error, error_description)
        return _error_redirect(settings, "oauth_provider_error", error_description or error)

    if not code or not state:
        return _error_redirect(
            settings,
            "missing_parameter",
            "Authorization code or state parameter missing from provider callback.",
        )

    if not oauth_state_cookie:
        return _error_redirect(
            settings,
            "missing_state_cookie",
            "OAuth session state cookie not found or expired. Please retry.",
        )

    state_payload = decode_oauth_state_token(oauth_state_cookie, settings=settings)
    if not state_payload:
        return _error_redirect(
            settings,
            "invalid_state",
            "OAuth state is invalid or has expired. Please retry.",
        )

    if state_payload.get("intent", "login") != "login":
        resp = _error_redirect(
            settings,
            "invalid_state_intent",
            "OAuth state is not valid for sign-in.",
        )
        _delete_oauth_state_cookie(resp)
        return resp

    expected_state = state_payload.get("state")
    code_verifier = state_payload.get("code_verifier")
    nonce = state_payload.get("nonce")
    jti = str(state_payload.get("jti") or "")
    exp = int(state_payload.get("exp") or 0)

    if not expected_state or expected_state != state:
        logger.warning("OAuth state mismatch: received=%s expected=%s", state, expected_state)
        return _error_redirect(settings, "state_mismatch", "OAuth state parameter mismatch.")

    if not code_verifier or not nonce or not jti:
        return _error_redirect(
            settings,
            "invalid_state_data",
            "Missing PKCE verifier, nonce, or identifier in state payload.",
        )

    # Strictly enforce durable single-use state token to prevent replay across workers/restarts
    try:
        consumed = await consume_security_token(
            session,
            purpose="oauth_login",
            jti=jti,
            expires_at=datetime.fromtimestamp(exp, tz=UTC),
        )
        if consumed:
            await session.commit()
    except Exception:
        logger.exception("Durable OAuth replay-protection check failed for jti=%s", jti)
        return _error_redirect(
            settings,
            "server_error",
            "Security state verification is temporarily unavailable.",
        )

    if not consumed:
        logger.warning("OAuth state replay detected: jti=%s", jti)
        return _error_redirect(
            settings,
            "state_already_consumed",
            "This authorization session has already been used. Please sign in again.",
        )

    # Exchange code for tokens at Google
    token_url = "https://oauth2.googleapis.com/token"
    token_payload = {
        "client_id": settings.google_client_id,
        "client_secret": settings.google_client_secret,
        "code": code,
        "code_verifier": str(code_verifier),
        "grant_type": "authorization_code",
        "redirect_uri": settings.google_redirect_uri,
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as http_client:
            token_res = await http_client.post(token_url, data=token_payload)
            if token_res.status_code != 200:
                logger.error(
                    "Google token exchange returned %s: %s",
                    token_res.status_code,
                    token_res.text,
                )
                return _error_redirect(
                    settings,
                    "token_exchange_failed",
                    "Failed to exchange authorization code with Google.",
                )
            token_json = token_res.json()
    except Exception as exc:
        logger.exception("HTTP error during Google token exchange: %s", exc)
        return _error_redirect(
            settings,
            "network_error",
            "Could not connect to Google authentication service.",
        )

    id_token = token_json.get("id_token")
    if not id_token:
        return _error_redirect(
            settings,
            "missing_id_token",
            "Google did not return an OpenID Connect ID token.",
        )

    client_ip = request.client.host if request.client else None
    try:
        user, access_token, raw_refresh_token, expires_in = await handle_google_oauth_callback(
            session=session,
            id_token=id_token,
            expected_nonce=str(nonce),
            user_agent=user_agent,
            ip_address=client_ip,
            settings=settings,
        )
    except HTTPException as exc:
        if exc.status_code == status.HTTP_409_CONFLICT:
            return _error_redirect(settings, "account_collision", str(exc.detail))
        return _error_redirect(settings, "auth_failed", str(exc.detail))
    except Exception as exc:
        logger.exception("Unexpected error processing Google OAuth callback: %s", exc)
        return _error_redirect(
            settings,
            "server_error",
            "An internal error occurred during authentication.",
        )

    # Success: set HttpOnly refresh token cookie, clear state cookie, and redirect to frontend
    frontend_callback = f"{settings.frontend_origin.rstrip('/')}/auth/callback"
    resp = RedirectResponse(
        url=frontend_callback,
        status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    )
    _set_refresh_cookie(resp, raw_refresh_token)
    _delete_oauth_state_cookie(resp)
    return resp


@router.get(
    "/github/start",
    status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    response_class=RedirectResponse,
)
async def github_auth_start() -> Response:
    """
    Initiate GitHub OAuth 2.0 Web Application Flow.

    Generates random state and binds it in a signed HttpOnly temporary state cookie.
    Redirects the browser to GitHub's OAuth authorization endpoint requesting minimal scopes:
    'read:user user:email' (strictly read-only identity, zero repository permissions).
    """
    settings = get_settings()
    if not settings.github_client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GitHub OAuth is not configured on the server (missing client ID).",
        )

    code_verifier, code_challenge = generate_pkce_pair()
    state = generate_secure_random_token(32)
    nonce = generate_secure_random_token(32)

    state_token = create_oauth_state_token(
        state=state,
        code_verifier=code_verifier,
        nonce=nonce,
        settings=settings,
    )

    params = {
        "client_id": settings.github_client_id,
        "redirect_uri": settings.github_redirect_uri,
        "scope": "read:user user:email",
        "state": state,
        "allow_signup": "true",
    }
    github_auth_url = f"https://github.com/login/oauth/authorize?{urlencode(params)}"

    is_secure = settings.frontend_origin.startswith("https")
    response = RedirectResponse(
        url=github_auth_url,
        status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    )
    response.set_cookie(
        key=OAUTH_STATE_COOKIE,
        value=state_token,
        max_age=600,
        expires=600,
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=is_secure,
    )
    return response


@router.get(
    "/github/callback",
    status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    response_class=RedirectResponse,
)
async def github_auth_callback(
    request: Request,
    session: SessionDep,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
    oauth_state_cookie: Annotated[str | None, Cookie(alias=OAUTH_STATE_COOKIE)] = None,
    refresh_cookie: Annotated[str | None, Cookie(alias=COOKIE_NAME)] = None,
    user_agent: Annotated[str | None, Header(alias="user-agent")] = None,
) -> Response:
    """
    Process GitHub OAuth 2.0 authorization code callback (login or explicit link_identity).
    """
    settings = get_settings()

    if oauth_state_cookie:
        try:
            pre_payload = decode_oauth_state_token(
                oauth_state_cookie,
                settings=settings,
                allowed_intents=frozenset({"login", "link_identity"}),
            )
        except HTTPException as exc:
            if not error:
                resp = _error_redirect(settings, "invalid_state", str(exc.detail))
                _delete_oauth_state_cookie(resp)
                return resp
            pre_payload = None
        if pre_payload and pre_payload.get("intent") == "link_identity":
            return await _handle_oauth_link_callback(
                provider="github",
                request=request,
                session=session,
                settings=settings,
                state_payload=pre_payload,
                code=code,
                state=state,
                error=error,
                refresh_cookie=refresh_cookie,
                user_agent=user_agent,
            )

    # 1. Handle user cancellation or GitHub OAuth errors
    if error:
        logger.warning(
            "GitHub OAuth authorization returned error: %s (%s)",
            error,
            error_description,
        )
        if error == "access_denied":
            resp = _error_redirect(
                settings,
                "github_access_denied",
                "GitHub authorization was cancelled or denied.",
            )
        else:
            resp = _error_redirect(
                settings,
                "github_auth_failed",
                error_description or f"GitHub returned error: {error}",
            )
        _delete_oauth_state_cookie(resp)
        return resp

    # 2. Validate essential parameters
    if not code or not state:
        resp = _error_redirect(
            settings,
            "missing_parameters",
            "Missing authorization code or state parameter from GitHub.",
        )
        _delete_oauth_state_cookie(resp)
        return resp

    if not oauth_state_cookie:
        resp = _error_redirect(
            settings,
            "missing_state_cookie",
            "OAuth session state cookie is missing or expired. Please try signing in again.",
        )
        _delete_oauth_state_cookie(resp)
        return resp

    # 3. Decode and validate state token
    try:
        state_payload = decode_oauth_state_token(
            oauth_state_cookie, settings, expected_intent="login"
        )
    except HTTPException as exc:
        resp = _error_redirect(settings, "invalid_state", str(exc.detail))
        _delete_oauth_state_cookie(resp)
        return resp

    # 4. Verify state parameter match
    if state != state_payload.get("state"):
        logger.warning(
            "GitHub OAuth state mismatch. Query: %s, Cookie: %s",
            state,
            state_payload.get("state"),
        )
        resp = _error_redirect(
            settings,
            "state_mismatch",
            "OAuth state parameter does not match the initiating session.",
        )
        _delete_oauth_state_cookie(resp)
        return resp

    # 5. Enforce durable single-use replay defense across workers and restarts
    jti = str(state_payload.get("jti", ""))
    exp = int(state_payload.get("exp", 0))
    try:
        consumed = await consume_security_token(
            session,
            purpose="oauth_login",
            jti=jti,
            expires_at=datetime.fromtimestamp(exp, tz=UTC),
        )
        if consumed:
            await session.commit()
    except Exception:
        logger.exception("Durable GitHub OAuth replay-protection check failed for jti=%s", jti)
        resp = _error_redirect(
            settings,
            "server_error",
            "Security state verification is temporarily unavailable.",
        )
        _delete_oauth_state_cookie(resp)
        return resp

    if not consumed:
        logger.warning("GitHub OAuth state token replay attempted: jti=%s", jti)
        resp = _error_redirect(
            settings,
            "state_already_consumed",
            (
                "This authorization request has already been processed or expired. "
                "Please sign in again."
            ),
        )
        _delete_oauth_state_cookie(resp)
        return resp

    # 6. Exchange code for access token with GitHub
    token_url = "https://github.com/login/oauth/access_token"
    token_payload = {
        "client_id": settings.github_client_id,
        "client_secret": settings.github_client_secret,
        "code": code,
        "redirect_uri": settings.github_redirect_uri,
    }
    headers = {"Accept": "application/json"}

    try:
        async with httpx.AsyncClient(timeout=15.0) as http_client:
            token_res = await http_client.post(token_url, data=token_payload, headers=headers)
            if token_res.status_code != 200:
                logger.error(
                    "GitHub token exchange returned HTTP %s: %s",
                    token_res.status_code,
                    token_res.text,
                )
                resp = _error_redirect(
                    settings,
                    "github_token_exchange_failed",
                    "Failed to exchange authorization code with GitHub.",
                )
                _delete_oauth_state_cookie(resp)
                return resp
            token_json = token_res.json()
    except Exception as exc:
        logger.exception("Network error during GitHub token exchange: %s", exc)
        resp = _error_redirect(
            settings,
            "network_error",
            "Could not connect to GitHub authentication service.",
        )
        _delete_oauth_state_cookie(resp)
        return resp

    if "error" in token_json:
        gh_error = token_json.get("error_description") or token_json.get("error")
        logger.error("GitHub token endpoint returned error: %s", gh_error)
        resp = _error_redirect(
            settings,
            "github_token_exchange_failed",
            str(gh_error),
        )
        _delete_oauth_state_cookie(resp)
        return resp

    github_access_token = token_json.get("access_token")
    if not github_access_token:
        resp = _error_redirect(
            settings,
            "missing_access_token",
            "GitHub did not return an access token.",
        )
        _delete_oauth_state_cookie(resp)
        return resp

    # 7. Process identity and issue CodeAtlas session
    client_ip = request.client.host if request.client else None
    try:
        user, access_token, raw_refresh_token, expires_in = await handle_github_oauth_callback(
            session=session,
            github_access_token=github_access_token,
            user_agent=user_agent,
            ip_address=client_ip,
            settings=settings,
        )
    except HTTPException as exc:
        resp = _error_redirect(
            settings,
            "account_collision"
            if exc.status_code == status.HTTP_409_CONFLICT
            else "github_identity_unavailable",
            str(exc.detail),
        )
        _delete_oauth_state_cookie(resp)
        return resp
    except Exception as exc:
        logger.exception("Unexpected error processing GitHub OAuth callback: %s", exc)
        resp = _error_redirect(
            settings,
            "server_error",
            "An internal error occurred during authentication.",
        )
        _delete_oauth_state_cookie(resp)
        return resp

    # 8. Success: set refresh cookie, clear state cookie, redirect to frontend callback
    frontend_callback = f"{settings.frontend_origin.rstrip('/')}/auth/callback"
    resp = RedirectResponse(
        url=frontend_callback,
        status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    )
    _set_refresh_cookie(resp, raw_refresh_token)
    _delete_oauth_state_cookie(resp)
    return resp
