from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.user import User


async def create_user(
    session: AsyncSession,
    email: str,
    hashed_password: str | None = None,
    display_name: str = "",
    is_verified: bool = False,
) -> User:
    """Create and persist a new user record. Supports passwordless OAuth accounts."""
    user = User(
        email=email.strip().lower(),
        hashed_password=hashed_password,
        display_name=display_name.strip() if display_name else email.split("@")[0],
        is_active=True,
        is_verified=is_verified,
    )
    session.add(user)
    await session.flush()
    return user


async def get_user_by_id(
    session: AsyncSession,
    user_id: UUID,
) -> User | None:
    """Look up a user by primary key UUID."""
    result = await session.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


async def get_user_by_id_for_update(
    session: AsyncSession,
    user_id: UUID,
) -> User | None:
    """Look up a user by primary key UUID with a PostgreSQL FOR UPDATE row lock."""
    stmt = (
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def get_user_by_email(
    session: AsyncSession,
    email: str,
) -> User | None:
    """Look up a user by normalized email address."""
    clean_email = email.strip().lower()
    result = await session.execute(select(User).where(User.email == clean_email))
    return result.scalar_one_or_none()


async def update_user_display_name(
    session: AsyncSession,
    user: User,
    display_name: str,
) -> User:
    """Update and persist a user's display name."""
    user.display_name = display_name.strip()
    await session.flush()
    await session.refresh(user)
    return user
