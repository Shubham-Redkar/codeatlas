from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.consumed_security_token import ConsumedSecurityToken


async def consume_security_token(
    session: AsyncSession,
    *,
    purpose: str,
    jti: str,
    expires_at: datetime,
) -> bool:
    """
    Atomically record a single-use security token consumption in PostgreSQL.

    Returns True if consumed for the first time, or False if already consumed.
    Raises SQLAlchemyError if the database operation fails (caller must fail closed).
    """
    stmt = (
        pg_insert(ConsumedSecurityToken)
        .values(
            purpose=purpose.strip(),
            jti=jti.strip(),
            expires_at=expires_at,
        )
        .on_conflict_do_nothing(index_elements=["purpose", "jti"])
        .returning(ConsumedSecurityToken.jti)
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none() is not None


async def purge_expired_security_tokens(
    session: AsyncSession,
    *,
    before: datetime | None = None,
    clock_skew_seconds: int = 60,
    batch_limit: int = 1000,
) -> int:
    """
    Bounded cleanup of expired replay-protection records, preserving unexpired tokens
    plus a configurable clock-skew grace window.
    """
    cutoff = (before or datetime.now(UTC)) - timedelta(seconds=clock_skew_seconds)
    subq = (
        select(ConsumedSecurityToken.purpose, ConsumedSecurityToken.jti)
        .where(ConsumedSecurityToken.expires_at < cutoff)
        .limit(batch_limit)
    )
    # Delete matching (purpose, jti) pairs in bounded batches
    pairs = (await session.execute(subq)).all()
    if not pairs:
        return 0

    deleted = 0
    for purpose, jti in pairs:
        res = await session.execute(
            delete(ConsumedSecurityToken).where(
                ConsumedSecurityToken.purpose == purpose,
                ConsumedSecurityToken.jti == jti,
            )
        )
        deleted += res.rowcount or 0  # type: ignore[attr-defined]
    await session.flush()
    return deleted
