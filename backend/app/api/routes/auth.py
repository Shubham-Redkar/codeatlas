import logging
from typing import Annotated
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Cookie, Header, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from ...core.config import Settings, get_settings
from ...core.security import (
    consume_oauth_state,
    create_oauth_state_token,
    decode_oauth_state_token,
    generate_pkce_pair,
    generate_secure_random_token,
)
from ...schemas.auth import (
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from ...services.auth import (
    authenticate_user,
    handle_google_oauth_callback,
    logout_user_session,
    refresh_user_session,
    register_user,
)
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
    user_agent: Annotated[str | None, Header()] = None,
) -> Response:
    """
    Process Google OAuth callback:
    1. Verify state parameter against signed temporary HttpOnly state cookie.
    2. Exchange authorization code and PKCE code_verifier for tokens.
    3. Validate ID token RS256 signature, issuer, audience, and nonce.
    4. Authenticate or register unified user identity.
    5. Issue CodeAtlas refresh session cookie and redirect to frontend /auth/callback.
    """
    settings = get_settings()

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

    # Strictly enforce single-use state token to prevent replay
    if not consume_oauth_state(jti, exp):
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
