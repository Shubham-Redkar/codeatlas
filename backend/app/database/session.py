from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ..core.config import get_settings

settings = get_settings()

_engine_kwargs: dict[str, object] = {
    "echo": settings.environment == "development",
    "pool_pre_ping": True,
}
if not settings.database_url.startswith("sqlite"):
    _engine_kwargs.update(
        {
            "pool_size": settings.db_pool_size,
            "max_overflow": settings.db_max_overflow,
            "pool_timeout": settings.db_pool_timeout_seconds,
            "pool_recycle": settings.db_pool_recycle_seconds,
            "connect_args": {"timeout": settings.db_connect_timeout_seconds},
        }
    )

engine: AsyncEngine = create_async_engine(
    settings.database_url,
    **_engine_kwargs,
)

async_session_maker: async_sessionmaker[AsyncSession] = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession]:
    """
    Provide a database session for a request.
    Automatically commits on successful completion, or rolls back on exception.
    """
    async with async_session_maker() as session:
        try:
            yield session
            if session.is_active:
                await session.commit()
        except Exception:
            if session.is_active:
                await session.rollback()
            raise


async def check_database() -> None:
    """
    Check whether PostgreSQL is reachable.
    """
    async with async_session_maker() as session:
        await session.execute(text("SELECT 1"))
