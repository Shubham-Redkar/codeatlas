from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from ..api.dependencies import SensitiveSessionContext
from ..core.config import get_settings
from ..core.security import (
    REAUTH_ALLOWED_ASSURANCES,
    create_reauth_proof,
    decode_reauth_proof,
    verify_password,
)
from ..database.models import User
from ..database.repositories import (
    consume_security_token,
    get_user_identities_by_user_id,
    update_user_display_name,
)
from ..schemas.account import (
    AccountIdentitiesResponse,
    AccountProfileUpdateRequest,
    LinkedIdentitySummary,
    ReauthenticatePasswordRequest,
    ReauthenticateResponse,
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
