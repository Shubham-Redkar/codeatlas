from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.refresh_token import RefreshTokenSession


async def create_refresh_token(
    session: AsyncSession,
    user_id: UUID,
    token_hash: str,
    expires_at: datetime,
    token_family: UUID | None = None,
    user_agent: str | None = None,
    ip_address: str | None = None,
    auth_method: str | None = None,
) -> RefreshTokenSession:
    """Create a new refresh token session record."""
    refresh_session = RefreshTokenSession(
        user_id=user_id,
        token_hash=token_hash,
        token_family=token_family or uuid4(),
        expires_at=expires_at,
        is_revoked=False,
        user_agent=user_agent[:500] if user_agent else None,
        ip_address=ip_address[:45] if ip_address else None,
        auth_method=auth_method[:32] if auth_method else None,
    )
    session.add(refresh_session)
    await session.flush()
    return refresh_session


async def get_refresh_token_by_hash(
    session: AsyncSession,
    token_hash: str,
) -> RefreshTokenSession | None:
    """Look up a refresh token record by its SHA-256 hash."""
    result = await session.execute(
        select(RefreshTokenSession).where(RefreshTokenSession.token_hash == token_hash)
    )
    return result.scalar_one_or_none()


async def get_refresh_token_by_id_for_update(
    session: AsyncSession,
    token_id: UUID,
) -> RefreshTokenSession | None:
    """Look up a refresh token session by ID with a PostgreSQL FOR UPDATE row lock."""
    stmt = (
        select(RefreshTokenSession)
        .where(RefreshTokenSession.id == token_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def revoke_refresh_token(
    session: AsyncSession,
    token_or_id: RefreshTokenSession | UUID,
) -> None:
    """Revoke a single refresh token record (e.g. upon rotation)."""
    if isinstance(token_or_id, UUID):
        await session.execute(
            update(RefreshTokenSession)
            .where(RefreshTokenSession.id == token_or_id)
            .values(is_revoked=True)
        )
    else:
        token_or_id.is_revoked = True
    await session.flush()


async def revoke_token_family(
    session: AsyncSession,
    token_family: UUID,
) -> None:
    """Revoke all tokens in a token family upon reuse detection."""
    await session.execute(
        update(RefreshTokenSession)
        .where(RefreshTokenSession.token_family == token_family)
        .values(is_revoked=True)
    )
    await session.flush()


async def revoke_all_user_sessions(
    session: AsyncSession,
    user_id: UUID,
) -> None:
    """Revoke all active refresh sessions for a user."""
    await session.execute(
        update(RefreshTokenSession)
        .where(RefreshTokenSession.user_id == user_id)
        .values(is_revoked=True)
    )
    await session.flush()


async def revoke_other_user_sessions(
    session: AsyncSession,
    user_id: UUID,
    keep_token_family: UUID,
) -> None:
    """Revoke all refresh sessions for a user except the specified token family."""
    await session.execute(
        update(RefreshTokenSession)
        .where(
            RefreshTokenSession.user_id == user_id,
            RefreshTokenSession.token_family != keep_token_family,
        )
        .values(is_revoked=True)
    )
    await session.flush()
