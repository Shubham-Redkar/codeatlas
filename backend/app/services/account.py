import json
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..api.dependencies import SensitiveSessionContext
from ..core.config import get_settings
from ..core.security import (
    REAUTH_ALLOWED_ASSURANCES,
    create_oauth_state_token,
    create_reauth_proof,
    decode_reauth_handoff_token,
    decode_reauth_proof,
    generate_pkce_pair,
    generate_secure_random_token,
    verify_password,
)
from ..database.models import RefreshTokenSession, User
from ..database.repositories import (
    consume_security_token,
    get_user_by_id,
    get_user_identities_by_user_id,
    get_user_identity_by_provider,
    update_user_display_name,
)
from ..schemas.account import (
    AccountIdentitiesResponse,
    AccountProfileUpdateRequest,
    LinkedIdentitySummary,
    OAuthReauthStartRequest,
    ReauthenticatePasswordRequest,
    ReauthenticateResponse,
    SupportedProvider,
)
from ..schemas.auth import UserResponse

SUPPORTED_PROVIDERS = frozenset({"google", "github"})


def get_account_profile(user: User) -> UserResponse:
    """Serialize safe account profile fields for the authenticated user."""
    return UserResponse.model_validate(user)


async def update_account_profile(
    session: AsyncSession,
    user: User,
    request: AccountProfileUpdateRequest,
) -> UserResponse:
    """Update supported non-sensitive profile fields for the authenticated user."""
    updated_user = await update_user_display_name(
        session=session,
        user=user,
        display_name=request.display_name,
    )
    await session.commit()
    return UserResponse.model_validate(updated_user)


async def get_connected_identities(
    session: AsyncSession,
    user: User,
) -> AccountIdentitiesResponse:
    """Retrieve connected authentication methods and locally configured method count."""
    identities = await get_user_identities_by_user_id(session, user.id)
    summaries = [
        LinkedIdentitySummary.model_validate(identity)
        for identity in identities
        if identity.provider in SUPPORTED_PROVIDERS
    ]
    has_password = user.hashed_password is not None
    usable_auth_methods_count = (1 if has_password else 0) + len(summaries)
    return AccountIdentitiesResponse(
        has_password=has_password,
        usable_auth_methods_count=usable_auth_methods_count,
        identities=summaries,
    )


def _validate_reauth_operation_eligibility(
    *,
    user: User,
    purpose: str,
    target: str | None,
) -> None:
    if purpose == "set_password":
        if target is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Target must be omitted for set_password.",
            )
        if user.hashed_password is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Account already has a password configured.",
            )
    elif purpose in {"link_identity", "unlink_identity"}:
        if target not in SUPPORTED_PROVIDERS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Target provider is required for identity operations.",
            )


async def reauthenticate_with_password(
    ctx: SensitiveSessionContext,
    request: ReauthenticatePasswordRequest,
) -> ReauthenticateResponse:
    """Verify current password and issue a single-use, session-bound reauthentication proof."""
    if ctx.user.hashed_password is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password reauthentication is unavailable for passwordless accounts.",
        )

    _validate_reauth_operation_eligibility(
        user=ctx.user,
        purpose=request.purpose,
        target=request.target,
    )

    if not verify_password(request.password, ctx.user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token, expires_in = create_reauth_proof(
        user_id=ctx.user.id,
        session_family=ctx.session_family,
        purpose=request.purpose,
        target=request.target,
        assurance_level="password_verified",
        security_version=ctx.user.security_version,
        settings=get_settings(),
    )
    return ReauthenticateResponse(
        reauth_token=token,
        expires_in=expires_in,
        purpose=request.purpose,
        target=request.target,
        assurance_level="password_verified",
    )


async def validate_and_consume_reauth_proof(
    session: AsyncSession,
    token: str,
    *,
    expected_user: User,
    expected_session_family: UUID,
    expected_purpose: str,
    expected_target: str | None = None,
    required_assurances: frozenset[str] = REAUTH_ALLOWED_ASSURANCES,
) -> dict[str, Any]:
    """
    Validate a reauthentication proof against user, session family, security_version,
    operation purpose, target, and assurance level, then atomically consume its jti.
    """
    payload = decode_reauth_proof(token, settings=get_settings())

    if str(payload.get("sub")) != str(expected_user.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Reauthentication proof does not belong to the authenticated user.",
        )
    if str(payload.get("sid")) != str(expected_session_family):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Reauthentication proof does not match the active session.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if int(payload.get("sv", -1)) != expected_user.security_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Reauthentication proof is no longer valid after credential changes.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if payload.get("purpose") != expected_purpose:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Reauthentication proof does not authorize this operation.",
        )
    if payload.get("target") != expected_target:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Reauthentication proof target mismatch.",
        )
    if str(payload.get("assurance")) not in required_assurances:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient authentication assurance for this operation.",
        )

    consumed = await consume_security_token(
        session,
        purpose="reauth_proof",
        jti=str(payload["jti"]),
        expires_at=datetime.fromtimestamp(int(payload["exp"]), tz=UTC),
    )
    if not consumed:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Reauthentication proof has already been used.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return payload


async def start_oauth_reauthentication(
    *,
    session: AsyncSession,
    ctx: SensitiveSessionContext,
    provider: SupportedProvider,
    request: OAuthReauthStartRequest,
    redirect_uri: str,
) -> tuple[str, str]:
    """
    Validate provider eligibility and initiate a session-bound OAuth re-verification flow.
    Returns (authorization_url, signed_state_token).
    """
    _validate_reauth_operation_eligibility(
        user=ctx.user,
        purpose=request.purpose,
        target=request.target,
    )

    if provider == "github" and request.purpose == "set_password":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "GitHub OAuth does not support fresh credential reauthentication "
                "required to set a password."
            ),
        )

    identities = await get_user_identities_by_user_id(session, ctx.user.id)
    matched = next((ident for ident in identities if ident.provider == provider), None)
    if matched is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"{provider.title()} identity is not connected to this account.",
        )

    settings = get_settings()
    if provider == "google" and not settings.google_client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google OAuth is not configured on the server.",
        )
    if provider == "github" and not settings.github_client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GitHub OAuth is not configured on the server.",
        )

    code_verifier, code_challenge = generate_pkce_pair()
    state = generate_secure_random_token(32)
    nonce = generate_secure_random_token(32)

    state_token = create_oauth_state_token(
        state=state,
        code_verifier=code_verifier,
        nonce=nonce,
        settings=settings,
        intent="reauthenticate",
        user_id=ctx.user.id,
        session_family=ctx.session_family,
        provider=provider,
        expected_subject=matched.provider_user_id,
        purpose=request.purpose,
        target=request.target,
    )

    if provider == "google":
        google_params: dict[str, str] = {
            "client_id": str(settings.google_client_id),
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "nonce": nonce,
            "prompt": "login",
            "max_age": "300",
            "claims": json.dumps({"id_token": {"auth_time": {"essential": True}}}),
        }
        if matched.provider_email:
            google_params["login_hint"] = matched.provider_email
        auth_url = f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(google_params)}"
    else:
        github_params: dict[str, str] = {
            "client_id": str(settings.github_client_id),
            "redirect_uri": redirect_uri,
            "scope": "read:user user:email",
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        if matched.provider_email:
            github_params["login"] = matched.provider_email
        auth_url = f"https://github.com/login/oauth/authorize?{urlencode(github_params)}"

    return auth_url, state_token


async def verify_active_reauth_session_and_identity(
    session: AsyncSession,
    *,
    user_id: UUID,
    session_family: UUID,
    provider: str,
    expected_subject: str,
) -> User | None:
    """
    Verify user is active, session family is unrevoked/unexpired, and identity still matches.
    """
    user = await get_user_by_id(session, user_id)
    if user is None or not user.is_active:
        return None

    now = datetime.now(UTC)
    stmt = (
        select(RefreshTokenSession.id)
        .where(
            RefreshTokenSession.user_id == user_id,
            RefreshTokenSession.token_family == session_family,
            RefreshTokenSession.is_revoked.is_(False),
            RefreshTokenSession.expires_at > now,
        )
        .limit(1)
    )
    active_session = (await session.execute(stmt)).scalar_one_or_none()
    if active_session is None:
        return None

    identity = await get_user_identity_by_provider(session, provider, expected_subject)
    if identity is None or identity.user_id != user_id:
        return None

    return user


async def exchange_oauth_reauth_handoff(
    *,
    session: AsyncSession,
    ctx: SensitiveSessionContext,
    handoff_token: str | None,
) -> ReauthenticateResponse:
    """Atomically exchange an HttpOnly OAuth reauth handoff cookie for a single-use reauth proof."""
    if not handoff_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Reauthentication handoff cookie is missing or expired.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_reauth_handoff_token(handoff_token, settings=get_settings())
    if str(payload.get("sub")) != str(ctx.user.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Reauthentication handoff does not belong to the authenticated user.",
        )
    if str(payload.get("sid")) != str(ctx.session_family):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Reauthentication handoff does not match the active session.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if int(payload.get("sv", -1)) != ctx.user.security_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Reauthentication handoff is no longer valid after credential changes.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    consumed = await consume_security_token(
        session,
        purpose="reauth_handoff",
        jti=str(payload["jti"]),
        expires_at=datetime.fromtimestamp(int(payload["exp"]), tz=UTC),
    )
    if not consumed:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Reauthentication handoff has already been used.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    await session.commit()

    purpose = payload["purpose"]
    target = payload.get("target")
    assurance = payload["assurance"]

    reauth_token, expires_in = create_reauth_proof(
        user_id=ctx.user.id,
        session_family=ctx.session_family,
        purpose=str(purpose),
        target=target,
        assurance_level=str(assurance),
        security_version=ctx.user.security_version,
        settings=get_settings(),
    )
    return ReauthenticateResponse(
        reauth_token=reauth_token,
        expires_in=expires_in,
        purpose=purpose,
        target=target,
        assurance_level=assurance,
    )
