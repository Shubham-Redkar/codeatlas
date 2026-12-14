from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.user_identity import UserIdentity


async def create_user_identity(
    session: AsyncSession,
    user_id: UUID,
    provider: str,
    provider_user_id: str,
    provider_email: str | None = None,
    is_email_verified: bool = False,
) -> UserIdentity:
    """Create and persist a new external OAuth/OIDC identity for a user."""
    identity = UserIdentity(
        user_id=user_id,
        provider=provider.strip().lower(),
        provider_user_id=str(provider_user_id).strip(),
        provider_email=provider_email.strip().lower() if provider_email else None,
        is_email_verified=is_email_verified,
    )
    session.add(identity)
    await session.flush()
    return identity


async def get_user_identity_by_provider(
    session: AsyncSession,
    provider: str,
    provider_user_id: str,
) -> UserIdentity | None:
    """Look up an external user identity by provider and provider subject ID."""
    clean_provider = provider.strip().lower()
    clean_sub = str(provider_user_id).strip()
    result = await session.execute(
        select(UserIdentity).where(
            UserIdentity.provider == clean_provider,
            UserIdentity.provider_user_id == clean_sub,
        )
    )
    return result.scalar_one_or_none()


async def get_user_identities_by_user_id(
    session: AsyncSession,
    user_id: UUID,
) -> list[UserIdentity]:
    """Retrieve all linked external identities for a user in deterministic order."""
    result = await session.execute(
        select(UserIdentity)
        .where(UserIdentity.user_id == user_id)
        .order_by(UserIdentity.provider.asc(), UserIdentity.created_at.asc())
    )
    return list(result.scalars().all())


async def get_user_identities_by_user_id_for_update(
    session: AsyncSession,
    user_id: UUID,
) -> list[UserIdentity]:
    """Retrieve and row-lock all linked external identities for a user."""
    stmt = (
        select(UserIdentity)
        .where(UserIdentity.user_id == user_id)
        .order_by(UserIdentity.provider.asc(), UserIdentity.created_at.asc())
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())
