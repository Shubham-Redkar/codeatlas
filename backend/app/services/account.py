import json
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, cast
from urllib.parse import urlencode
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..api.dependencies import SensitiveSessionContext
from ..core.config import get_settings
from ..core.security import (
    REAUTH_ALLOWED_ASSURANCES,
    REAUTH_OPERATION_ASSURANCE_POLICY,
    REAUTH_PROOF_EXPIRE_SECONDS,
    create_access_token,
    create_oauth_state_token,
    create_reauth_proof,
    decode_reauth_handoff_token,
    decode_reauth_proof,
    generate_pkce_pair,
    generate_secure_random_token,
    hash_password,
    hash_token,
    validate_password_strength,
    verify_password,
)
from ..database.models import RefreshTokenSession, User
from ..database.repositories import (
    consume_security_token,
    create_refresh_token,
    create_user_identity,
    get_refresh_token_by_hash,
    get_refresh_token_by_id_for_update,
    get_user_by_id,
    get_user_by_id_for_update,
    get_user_identities_by_user_id,
    get_user_identities_by_user_id_for_update,
    get_user_identity_by_provider,
    revoke_all_user_sessions,
    revoke_other_user_sessions,
    revoke_refresh_token,
    update_user_display_name,
)
from ..schemas.account import (
    AccountIdentitiesResponse,
    AccountProfileUpdateRequest,
    ChangePasswordRequest,
    LinkedIdentitySummary,
    OAuthReauthStartRequest,
    ReauthAssuranceLevel,
    ReauthenticatePasswordRequest,
    ReauthenticateResponse,
    ReauthPurpose,
    SetPasswordRequest,
    SupportedProvider,
)
from ..schemas.auth import TokenResponse, UserResponse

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
    allowed_for_purpose = REAUTH_OPERATION_ASSURANCE_POLICY.get(expected_purpose, frozenset())
    effective_assurances = required_assurances & allowed_for_purpose
    if str(payload.get("assurance")) not in effective_assurances:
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

    if provider == "github":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "GitHub OAuth does not provide fresh credential authentication (auth_time) "
                "required for sensitive account operations."
            ),
        )

    if request.purpose == "unlink_identity" and request.target == provider:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Cannot use the identity being removed to authorize its own unlinking. "
                "Please reauthenticate using a remaining authentication method."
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
        security_version=ctx.user.security_version,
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
            "prompt": "select_account",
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
    expected_security_version: int | None = None,
) -> User | None:
    """
    Verify user is active, session family is unrevoked/unexpired, security_version matches,
    and identity still matches.
    """
    user = await get_user_by_id(session, user_id)
    if user is None or not user.is_active:
        return None
    if expected_security_version is not None and user.security_version != expected_security_version:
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

    purpose = str(payload["purpose"])
    target = payload.get("target")
    assurance = str(payload["assurance"])

    if assurance not in REAUTH_OPERATION_ASSURANCE_POLICY.get(purpose, frozenset()):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient authentication assurance for this operation.",
        )

    if (
        purpose == "unlink_identity"
        and target == "google"
        and assurance in {"google_fresh_reauth", "google_session_reauth"}
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot use Google reauthentication to remove the Google identity.",
        )

    auth_verified_at = int(payload.get("auth_verified_at") or 0)
    remaining_seconds = (auth_verified_at + REAUTH_PROOF_EXPIRE_SECONDS) - int(
        datetime.now(UTC).timestamp()
    )
    if remaining_seconds <= 0:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Recent authentication window has expired. Please reauthenticate.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    reauth_token, expires_in = create_reauth_proof(
        user_id=ctx.user.id,
        session_family=ctx.session_family,
        purpose=purpose,
        target=target,
        assurance_level=assurance,
        security_version=ctx.user.security_version,
        settings=get_settings(),
        expires_delta=timedelta(seconds=remaining_seconds),
    )
    return ReauthenticateResponse(
        reauth_token=reauth_token,
        expires_in=expires_in,
        purpose=cast(ReauthPurpose, purpose),
        target=target,
        assurance_level=cast(ReauthAssuranceLevel, assurance),
    )


async def _recheck_locked_user_and_session(
    session: AsyncSession,
    ctx: SensitiveSessionContext,
) -> tuple[User, RefreshTokenSession]:
    """Lock the user row and verify the current refresh session is still active and unrevoked."""
    locked_user = await get_user_by_id_for_update(session, ctx.user.id)
    if locked_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not locked_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive.",
        )

    stmt = (
        select(RefreshTokenSession)
        .where(RefreshTokenSession.id == ctx.refresh_session.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    locked_refresh = (await session.execute(stmt)).scalar_one_or_none()
    if locked_refresh is None or locked_refresh.is_revoked:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh session is no longer active.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    expires_at = locked_refresh.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= datetime.now(UTC):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh session has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if (
        locked_refresh.user_id != locked_user.id
        or locked_refresh.token_family != ctx.session_family
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session binding mismatch.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return locked_user, locked_refresh


async def _rotate_current_session_and_issue_tokens(
    session: AsyncSession,
    *,
    locked_user: User,
    locked_refresh: RefreshTokenSession,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[TokenResponse, str]:
    """Revoke other sessions, rotate current refresh session, and issue session-bound JWT."""
    settings = get_settings()
    await revoke_other_user_sessions(
        session,
        locked_user.id,
        keep_token_family=locked_refresh.token_family,
    )
    await revoke_refresh_token(session, locked_refresh.id)

    new_raw_refresh = generate_secure_random_token()
    new_expires_at = datetime.now(UTC) + timedelta(days=settings.jwt_refresh_token_expire_days)
    await create_refresh_token(
        session=session,
        user_id=locked_user.id,
        token_hash=hash_token(new_raw_refresh),
        expires_at=new_expires_at,
        token_family=locked_refresh.token_family,
        user_agent=user_agent,
        ip_address=ip_address,
        auth_method=locked_refresh.auth_method,
    )

    access_token = create_access_token(
        user_id=locked_user.id,
        email=locked_user.email,
        settings=settings,
        session_family=locked_refresh.token_family,
        security_version=locked_user.security_version,
    )
    token_response = TokenResponse(
        access_token=access_token,
        expires_in=settings.jwt_access_token_expire_minutes * 60,
        user=UserResponse.model_validate(locked_user),
    )
    return token_response, new_raw_refresh


async def set_initial_password(
    *,
    session: AsyncSession,
    ctx: SensitiveSessionContext,
    reauth_token: str | None,
    request: SetPasswordRequest,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[TokenResponse, str]:
    """
    Set an initial password for an OAuth-only account using a single-use reauthentication proof.
    Revokes all other sessions, increments security_version, and rotates the current session.
    """
    if not reauth_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Reauthentication proof header (X-Reauth-Token) is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    locked_user, locked_refresh = await _recheck_locked_user_and_session(session, ctx)

    if locked_user.hashed_password is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Account already has a password configured. Use password change instead.",
        )

    validate_password_strength(request.new_password)

    await validate_and_consume_reauth_proof(
        session,
        reauth_token,
        expected_user=locked_user,
        expected_session_family=ctx.session_family,
        expected_purpose="set_password",
        expected_target=None,
        required_assurances=frozenset(
            {"password_verified", "google_fresh_reauth", "google_session_reauth"}
        ),
    )

    locked_user.hashed_password = hash_password(request.new_password)
    locked_user.security_version += 1

    token_response, new_raw_refresh = await _rotate_current_session_and_issue_tokens(
        session,
        locked_user=locked_user,
        locked_refresh=locked_refresh,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    await session.commit()
    return token_response, new_raw_refresh


async def change_existing_password(
    *,
    session: AsyncSession,
    ctx: SensitiveSessionContext,
    request: ChangePasswordRequest,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[TokenResponse, str]:
    """
    Change an existing account password after verifying current_password.
    Revokes all other sessions, increments security_version, and rotates the current session.
    """
    locked_user, locked_refresh = await _recheck_locked_user_and_session(session, ctx)

    if locked_user.hashed_password is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Account does not have a password configured. Use initial password setup.",
        )

    if not verify_password(request.current_password, locked_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    validate_password_strength(request.new_password)

    if verify_password(request.new_password, locked_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from the current password.",
        )

    locked_user.hashed_password = hash_password(request.new_password)
    locked_user.security_version += 1

    token_response, new_raw_refresh = await _rotate_current_session_and_issue_tokens(
        session,
        locked_user=locked_user,
        locked_refresh=locked_refresh,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    await session.commit()
    return token_response, new_raw_refresh


class IdentityLinkCallbackError(Exception):
    """Safe error carrying a non-sensitive callback reason code for linking failures."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


async def start_identity_linking(
    *,
    session: AsyncSession,
    ctx: SensitiveSessionContext,
    provider: SupportedProvider,
    reauth_token: str | None,
) -> tuple[str, str, int]:
    """
    Validate linking eligibility, atomically consume the operation-bound reauth proof,
    and build a session-bound OAuth linking state & authorization URL.
    Returns (authorization_url, signed_state_token, max_age_seconds).
    """
    if not reauth_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Reauthentication proof header (X-Reauth-Token) is required.",
            headers={"WWW-Authenticate": "Bearer"},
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

    locked_user, _locked_refresh = await _recheck_locked_user_and_session(session, ctx)

    existing_identities = await get_user_identities_by_user_id(session, locked_user.id)
    if any(ident.provider == provider for ident in existing_identities):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{provider.title()} identity is already linked to this account.",
        )

    proof_payload = await validate_and_consume_reauth_proof(
        session,
        reauth_token,
        expected_user=locked_user,
        expected_session_family=ctx.session_family,
        expected_purpose="link_identity",
        expected_target=provider,
        required_assurances=REAUTH_OPERATION_ASSURANCE_POLICY["link_identity"],
    )
    await session.commit()

    now_ts = int(datetime.now(UTC).timestamp())
    auth_deadline = int(proof_payload["exp"])
    ttl_seconds = max(1, min(300, auth_deadline - now_ts))

    code_verifier, code_challenge = generate_pkce_pair()
    state = generate_secure_random_token(32)
    nonce = generate_secure_random_token(32)

    state_token = create_oauth_state_token(
        state=state,
        code_verifier=code_verifier,
        nonce=nonce,
        settings=settings,
        intent="link_identity",
        user_id=locked_user.id,
        session_family=ctx.session_family,
        provider=provider,
        purpose="link_identity",
        target=provider,
        security_version=locked_user.security_version,
        assurance=str(proof_payload["assurance"]),
        auth_deadline=auth_deadline,
        expires_delta=timedelta(seconds=ttl_seconds),
    )

    if provider == "google":
        google_params: dict[str, str] = {
            "client_id": str(settings.google_client_id),
            "redirect_uri": settings.google_redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "nonce": nonce,
            "prompt": "select_account",
        }
        auth_url = f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(google_params)}"
    else:
        github_params: dict[str, str] = {
            "client_id": str(settings.github_client_id),
            "redirect_uri": settings.github_redirect_uri,
            "scope": "read:user user:email",
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        auth_url = f"https://github.com/login/oauth/authorize?{urlencode(github_params)}"

    return auth_url, state_token, ttl_seconds


async def complete_oauth_identity_linking(
    *,
    session: AsyncSession,
    user_id: UUID,
    session_family: UUID,
    raw_refresh_cookie: str,
    expected_sv: int,
    auth_deadline: int,
    provider: SupportedProvider,
    provider_user_id: str,
    provider_email: str | None,
    is_email_verified: bool,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[Literal["success", "already_linked"], str | None]:
    """
    Transactionally associate a verified external OAuth identity with an authenticated user.
    Enforces canonical lock ordering (users -> refresh_tokens -> user_identities),
    increments security_version, revokes other session families, and rotates current refresh token.
    """
    locked_user = await get_user_by_id_for_update(session, user_id)
    if locked_user is None or not locked_user.is_active:
        raise IdentityLinkCallbackError("session_or_identity_invalid")

    token_row = await get_refresh_token_by_hash(session, hash_token(raw_refresh_cookie))
    if token_row is None:
        raise IdentityLinkCallbackError("session_or_identity_invalid")

    locked_refresh = await get_refresh_token_by_id_for_update(session, token_row.id)
    if locked_refresh is None or locked_refresh.is_revoked:
        raise IdentityLinkCallbackError("session_or_identity_invalid")

    now = datetime.now(UTC)
    expires_at = locked_refresh.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if (
        expires_at <= now
        or locked_refresh.user_id != locked_user.id
        or locked_refresh.token_family != session_family
    ):
        raise IdentityLinkCallbackError("session_or_identity_invalid")

    if locked_user.security_version != expected_sv:
        raise IdentityLinkCallbackError("security_version_changed")

    if int(now.timestamp()) > auth_deadline:
        raise IdentityLinkCallbackError("expired_linking_transaction")

    existing_by_sub = await get_user_identity_by_provider(session, provider, provider_user_id)
    if existing_by_sub is not None:
        if existing_by_sub.user_id == locked_user.id:
            return "already_linked", None
        raise IdentityLinkCallbackError("identity_already_in_use")

    user_identities = await get_user_identities_by_user_id(session, locked_user.id)
    if any(ident.provider == provider for ident in user_identities):
        raise IdentityLinkCallbackError("provider_already_linked")

    try:
        await create_user_identity(
            session,
            user_id=locked_user.id,
            provider=provider,
            provider_user_id=provider_user_id,
            provider_email=provider_email,
            is_email_verified=is_email_verified,
        )
    except IntegrityError as exc:
        await session.rollback()
        raise IdentityLinkCallbackError("identity_conflict") from exc

    settings = get_settings()
    locked_user.security_version += 1

    await revoke_other_user_sessions(
        session,
        locked_user.id,
        keep_token_family=session_family,
    )
    await revoke_refresh_token(session, locked_refresh.id)

    new_raw_refresh = generate_secure_random_token()
    await create_refresh_token(
        session=session,
        user_id=locked_user.id,
        token_hash=hash_token(new_raw_refresh),
        expires_at=now + timedelta(days=settings.jwt_refresh_token_expire_days),
        token_family=session_family,
        user_agent=user_agent,
        ip_address=ip_address,
        auth_method=locked_refresh.auth_method,
    )
    await session.commit()
    return "success", new_raw_refresh


async def unlink_user_identity(
    *,
    session: AsyncSession,
    ctx: SensitiveSessionContext,
    provider: SupportedProvider,
    reauth_token: str | None,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[TokenResponse, str]:
    """
    Atomically unlink an external OAuth identity from the authenticated user's account.
    Enforces remaining-method assurance, transactional last-login-method protection,
    canonical lock ordering (users -> refresh_tokens -> user_identities),
    security_version increment, other-session revocation, and safe initiating-session handling.
    """
    if not reauth_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Reauthentication proof header (X-Reauth-Token) is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    locked_user, locked_refresh = await _recheck_locked_user_and_session(session, ctx)
    identities = await get_user_identities_by_user_id_for_update(session, locked_user.id)

    target_identity = next((i for i in identities if i.provider == provider), None)
    if target_identity is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{provider.title()} identity is not connected to this account.",
        )

    supported_identities = [i for i in identities if i.provider in SUPPORTED_PROVIDERS]
    remaining_methods = (
        (1 if locked_user.hashed_password is not None else 0) + len(supported_identities) - 1
    )
    if remaining_methods <= 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot unlink the last configured authentication method.",
        )

    required_assurances = (
        frozenset({"password_verified"})
        if provider == "google"
        else frozenset({"password_verified", "google_fresh_reauth", "google_session_reauth"})
    )

    proof_payload = await validate_and_consume_reauth_proof(
        session,
        reauth_token,
        expected_user=locked_user,
        expected_session_family=ctx.session_family,
        expected_purpose="unlink_identity",
        expected_target=provider,
        required_assurances=required_assurances,
    )

    assurance = str(proof_payload["assurance"])
    if assurance in {"google_fresh_reauth", "google_session_reauth"} and not any(
        i.provider == "google" and i.provider != provider for i in supported_identities
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A remaining Google identity is required to authorize this operation.",
        )

    await session.delete(target_identity)
    await session.flush()

    locked_user.security_version += 1

    settings = get_settings()
    now = datetime.now(UTC)

    # Case A: initiating session used a remaining method -> preserve family & rotate
    if locked_refresh.auth_method is not None and locked_refresh.auth_method != provider:
        session_family = locked_refresh.token_family
        new_auth_method = locked_refresh.auth_method
        await revoke_other_user_sessions(
            session,
            locked_user.id,
            keep_token_family=session_family,
        )
        await revoke_refresh_token(session, locked_refresh.id)
    else:
        # Case B (session used removed provider) or Case C (legacy auth_method=NULL):
        # Revoke all existing session families and establish a new session authenticated
        # via the verified remaining method without fabricating historical metadata.
        session_family = uuid4()
        new_auth_method = "password" if assurance == "password_verified" else "google"
        await revoke_all_user_sessions(session, locked_user.id)

    new_raw_refresh = generate_secure_random_token()
    await create_refresh_token(
        session=session,
        user_id=locked_user.id,
        token_hash=hash_token(new_raw_refresh),
        expires_at=now + timedelta(days=settings.jwt_refresh_token_expire_days),
        token_family=session_family,
        user_agent=user_agent,
        ip_address=ip_address,
        auth_method=new_auth_method,
    )

    access_token = create_access_token(
        user_id=locked_user.id,
        email=locked_user.email,
        settings=settings,
        session_family=session_family,
        security_version=locked_user.security_version,
    )
    await session.commit()

    return (
        TokenResponse(
            access_token=access_token,
            expires_in=settings.jwt_access_token_expire_minutes * 60,
            user=UserResponse.model_validate(locked_user),
        ),
        new_raw_refresh,
    )
