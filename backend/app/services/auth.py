import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from fastapi import HTTPException, status
from jwt import PyJWKClient
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import Settings, get_settings
from ..core.security import (
    create_access_token,
    generate_secure_random_token,
    hash_password,
    hash_token,
    validate_password_strength,
    verify_password,
)
from ..database.models import User
from ..database.repositories import (
    create_refresh_token,
    create_user,
    create_user_identity,
    get_refresh_token_by_hash,
    get_user_by_email,
    get_user_by_id,
    get_user_identity_by_provider,
    revoke_refresh_token,
    revoke_token_family,
)
from ..schemas.auth import UserLoginRequest, UserRegisterRequest

logger = logging.getLogger(__name__)

GOOGLE_ISSUERS = frozenset({"https://accounts.google.com", "accounts.google.com"})
GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"


async def register_user(
    session: AsyncSession,
    request: UserRegisterRequest,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[User, str, str, int]:
    """
    Register a new user, create their first session, and issue tokens.

    Returns:
        (user, access_token, raw_refresh_token, expires_in_seconds)
    """
    settings = get_settings()
    email_clean = request.email.strip().lower()

    # Password complexity check
    validate_password_strength(request.password)

    # Check for duplicate email
    existing_user = await get_user_by_email(session, email_clean)
    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        )

    # Hash password with Argon2id
    hashed_pwd = hash_password(request.password)

    # Persist user
    user = await create_user(
        session=session,
        email=email_clean,
        hashed_password=hashed_pwd,
        display_name=request.display_name.strip(),
    )

    # Generate refresh token session
    raw_refresh_token = generate_secure_random_token()
    token_hash = hash_token(raw_refresh_token)
    expires_at = datetime.now(UTC) + timedelta(days=settings.jwt_refresh_token_expire_days)

    await create_refresh_token(
        session=session,
        user_id=user.id,
        token_hash=token_hash,
        expires_at=expires_at,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    await session.commit()

    # Generate short-lived JWT access token
    access_token = create_access_token(
        user_id=user.id,
        email=user.email,
        settings=settings,
    )
    expires_in = settings.jwt_access_token_expire_minutes * 60

    return user, access_token, raw_refresh_token, expires_in


async def authenticate_user(
    session: AsyncSession,
    request: UserLoginRequest,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[User, str, str, int]:
    """
    Authenticate user credentials, create a new refresh session, and issue tokens.

    Returns:
        (user, access_token, raw_refresh_token, expires_in_seconds)
    """
    settings = get_settings()
    email_clean = request.email.strip().lower()

    user = await get_user_by_email(session, email_clean)
    if user is None or not verify_password(request.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This user account is inactive.",
        )

    # Create new refresh session
    raw_refresh_token = generate_secure_random_token()
    token_hash = hash_token(raw_refresh_token)
    expires_at = datetime.now(UTC) + timedelta(days=settings.jwt_refresh_token_expire_days)

    await create_refresh_token(
        session=session,
        user_id=user.id,
        token_hash=token_hash,
        expires_at=expires_at,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    await session.commit()

    access_token = create_access_token(
        user_id=user.id,
        email=user.email,
        settings=settings,
    )
    expires_in = settings.jwt_access_token_expire_minutes * 60

    return user, access_token, raw_refresh_token, expires_in


async def refresh_user_session(
    session: AsyncSession,
    raw_refresh_token: str,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[User, str, str, int]:
    """
    Validate refresh token, rotate it within its token family, and issue new access token.
    Implements reuse detection: if a revoked token is presented, the entire family is revoked.

    Returns:
        (user, access_token, new_raw_refresh_token, expires_in_seconds)
    """
    settings = get_settings()
    token_hash = hash_token(raw_refresh_token)
    stored_token = await get_refresh_token_by_hash(session, token_hash)

    if stored_token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Reuse detection: an already revoked token is being presented
    if stored_token.is_revoked:
        logger.warning(
            "Refresh token reuse detected for user_id=%s, token_family=%s. "
            "Invalidating session family.",
            stored_token.user_id,
            stored_token.token_family,
        )
        await revoke_token_family(session, stored_token.token_family)
        await session.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been revoked due to detected token reuse.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Expiration check
    now = datetime.now(UTC)
    # Ensure timezone awareness for comparison
    expires_at = stored_token.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)

    if expires_at <= now:
        await revoke_refresh_token(session, stored_token.id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has expired. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = await get_user_by_id(session, stored_token.user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or not found.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Rotate token: revoke current token
    await revoke_refresh_token(session, stored_token.id)

    # Issue new token in the SAME token_family
    new_raw_token = generate_secure_random_token()
    new_token_hash = hash_token(new_raw_token)
    new_expires_at = now + timedelta(days=settings.jwt_refresh_token_expire_days)

    await create_refresh_token(
        session=session,
        user_id=user.id,
        token_hash=new_token_hash,
        expires_at=new_expires_at,
        token_family=stored_token.token_family,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    await session.commit()

    new_access_token = create_access_token(
        user_id=user.id,
        email=user.email,
        settings=settings,
    )
    expires_in = settings.jwt_access_token_expire_minutes * 60

    return user, new_access_token, new_raw_token, expires_in


async def logout_user_session(
    session: AsyncSession,
    raw_refresh_token: str | None,
) -> None:
    """
    Revoke the refresh token session associated with the provided raw refresh token.
    """
    if not raw_refresh_token:
        return

    token_hash = hash_token(raw_refresh_token)
    stored_token = await get_refresh_token_by_hash(session, token_hash)
    if stored_token is not None and not stored_token.is_revoked:
        await revoke_refresh_token(session, stored_token.id)
        await session.commit()


def validate_google_id_token(
    id_token: str,
    expected_nonce: str,
    settings: Settings | None = None,
    jwks_client: Any | None = None,
) -> dict[str, Any]:
    """
    Validate and decode a Google OpenID Connect ID token.

    Verifies RS256 signature against Google JWKS (or provided mock JWKS client),
    checks issuer, audience, expiration, nonce, and presence of verified email.
    """
    cfg = settings or get_settings()
    if not cfg.google_client_id:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Google OAuth is not configured on the server (missing client ID).",
        )

    try:
        if jwks_client is not None:
            signing_key = jwks_client.get_signing_key_from_jwt(id_token)
            key = signing_key.key
        else:
            client = PyJWKClient(GOOGLE_JWKS_URL)
            signing_key = client.get_signing_key_from_jwt(id_token)
            key = signing_key.key

        payload = jwt.decode(
            id_token,
            key,
            algorithms=["RS256"],
            audience=cfg.google_client_id,
            options={"verify_exp": True, "verify_aud": True},
        )
    except jwt.PyJWTError as exc:
        logger.warning("Google ID token verification failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google ID token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    issuer = payload.get("iss")
    if issuer not in GOOGLE_ISSUERS:
        logger.warning("Invalid Google ID token issuer: %s", issuer)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google ID token issuer.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    nonce = payload.get("nonce")
    if not nonce or nonce != expected_nonce:
        logger.warning("Google ID token nonce mismatch or missing.")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or mismatched OAuth nonce.",
        )

    sub = payload.get("sub")
    email = payload.get("email")
    if not sub or not email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google ID token missing required subject or email claims.",
        )

    email_verified = payload.get("email_verified")
    if email_verified is not True and email_verified != "true":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google email address is not verified.",
        )

    return payload


async def handle_google_oauth_callback(
    session: AsyncSession,
    id_token: str,
    expected_nonce: str,
    user_agent: str | None = None,
    ip_address: str | None = None,
    settings: Settings | None = None,
    jwks_client: Any | None = None,
) -> tuple[User, str, str, int]:
    """
    Process Google OAuth callback:
    1. Validate Google ID token.
    2. Look up existing identity.
    3. If found, issue session tokens.
    4. If not found, check email collision:
       - If email exists in users table under different auth -> 409 Conflict.
       - Otherwise, create new passwordless user and identity -> issue session tokens.
    """
    cfg = settings or get_settings()
    payload = validate_google_id_token(
        id_token=id_token,
        expected_nonce=expected_nonce,
        settings=cfg,
        jwks_client=jwks_client,
    )

    provider_user_id = str(payload["sub"]).strip()
    email_clean = str(payload["email"]).strip().lower()
    name = payload.get("name") or payload.get("given_name") or email_clean.split("@")[0]

    identity = await get_user_identity_by_provider(
        session=session,
        provider="google",
        provider_user_id=provider_user_id,
    )

    if identity is not None:
        user = await get_user_by_id(session, identity.user_id)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Associated user account not found.",
            )
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This user account is inactive.",
            )
        identity.provider_email = email_clean
        identity.is_email_verified = True
        await session.flush()
    else:
        # Check for email collision with an existing user account
        existing_user = await get_user_by_email(session, email_clean)
        if existing_user is not None:
            logger.warning(
                "OAuth collision: email %s already registered under different identity.",
                email_clean,
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "An account with this email address already exists. "
                    "Please sign in using your existing email and password."
                ),
            )

        # Create new user without password
        user = await create_user(
            session=session,
            email=email_clean,
            hashed_password=None,
            display_name=str(name).strip(),
            is_verified=True,
        )

        # Create Google identity
        await create_user_identity(
            session=session,
            user_id=user.id,
            provider="google",
            provider_user_id=provider_user_id,
            provider_email=email_clean,
            is_email_verified=True,
        )

    # Issue refresh token session
    raw_refresh_token = generate_secure_random_token()
    token_hash = hash_token(raw_refresh_token)
    expires_at = datetime.now(UTC) + timedelta(days=cfg.jwt_refresh_token_expire_days)

    await create_refresh_token(
        session=session,
        user_id=user.id,
        token_hash=token_hash,
        expires_at=expires_at,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    await session.commit()

    # Issue access token
    access_token = create_access_token(
        user_id=user.id,
        email=user.email,
        settings=cfg,
    )
    expires_in = cfg.jwt_access_token_expire_minutes * 60

    return user, access_token, raw_refresh_token, expires_in
