import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.database.repositories import consume_security_token, purge_expired_security_tokens
from tests.conftest import get_test_database_url


@pytest.mark.asyncio
async def test_consume_security_token_first_and_replay(db_session: AsyncSession) -> None:
    """First consumption succeeds; replay with same (purpose, jti) returns False."""
    jti = str(uuid4())
    exp = datetime.now(UTC) + timedelta(minutes=10)

    first = await consume_security_token(
        db_session,
        purpose="oauth_login",
        jti=jti,
        expires_at=exp,
    )
    assert first is True

    replay = await consume_security_token(
        db_session,
        purpose="oauth_login",
        jti=jti,
        expires_at=exp,
    )
    assert replay is False

    # Different purpose namespace with same jti is independent
    other_purpose = await consume_security_token(
        db_session,
        purpose="oauth_link",
        jti=jti,
        expires_at=exp,
    )
    assert other_purpose is True


@pytest.mark.asyncio
async def test_consume_security_token_persists_across_sessions_and_concurrent_race() -> None:
    """
    Verify durable PostgreSQL atomicity across independent engines/sessions (simulating
    multiple workers or process restarts) under concurrent consumption.
    """
    test_url = get_test_database_url()
    engine_a = create_async_engine(test_url, poolclass=NullPool)
    engine_b = create_async_engine(test_url, poolclass=NullPool)
    maker_a = async_sessionmaker(engine_a, expire_on_commit=False)
    maker_b = async_sessionmaker(engine_b, expire_on_commit=False)

    jti = f"concurrent-{uuid4()}"
    exp = datetime.now(UTC) + timedelta(minutes=10)

    async def _try_consume(maker: async_sessionmaker[AsyncSession]) -> bool:
        async with maker() as sess:
            ok = await consume_security_token(
                sess,
                purpose="oauth_login",
                jti=jti,
                expires_at=exp,
            )
            await sess.commit()
            return ok

    try:
        res_a, res_b = await asyncio.gather(_try_consume(maker_a), _try_consume(maker_b))
        assert sorted([res_a, res_b]) == [False, True]

        # Fresh engine simulating process restart still sees jti as consumed
        engine_c = create_async_engine(test_url, poolclass=NullPool)
        maker_c = async_sessionmaker(engine_c, expire_on_commit=False)
        try:
            res_c = await _try_consume(maker_c)
            assert res_c is False
        finally:
            await engine_c.dispose()
    finally:
        await engine_a.dispose()
        await engine_b.dispose()


@pytest.mark.asyncio
async def test_purge_expired_security_tokens_preserves_unexpired(db_session: AsyncSession) -> None:
    """Cleanup deletes only tokens expired beyond the clock-skew grace window."""
    now = datetime.now(UTC)
    expired_jti = f"exp-{uuid4()}"
    skew_jti = f"skew-{uuid4()}"
    valid_jti = f"valid-{uuid4()}"

    assert await consume_security_token(
        db_session,
        purpose="oauth_login",
        jti=expired_jti,
        expires_at=now - timedelta(minutes=5),
    )
    assert await consume_security_token(
        db_session,
        purpose="oauth_login",
        jti=skew_jti,
        expires_at=now - timedelta(seconds=10),
    )
    assert await consume_security_token(
        db_session,
        purpose="oauth_login",
        jti=valid_jti,
        expires_at=now + timedelta(minutes=10),
    )
    await db_session.flush()

    deleted = await purge_expired_security_tokens(db_session, before=now, clock_skew_seconds=60)
    assert deleted >= 1

    # Unexpired and within-skew tokens remain consumed (cannot be replayed)
    assert (
        await consume_security_token(
            db_session,
            purpose="oauth_login",
            jti=valid_jti,
            expires_at=now + timedelta(minutes=10),
        )
        is False
    )
    assert (
        await consume_security_token(
            db_session,
            purpose="oauth_login",
            jti=skew_jti,
            expires_at=now - timedelta(seconds=10),
        )
        is False
    )
