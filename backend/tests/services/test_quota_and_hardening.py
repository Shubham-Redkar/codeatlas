from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.core.exceptions import RepositoryLimitError
from app.database.models.usage_quota_counter import UsageQuotaCounter
from app.database.repositories.usage_quota import (
    QuotaAccountingUnavailableError,
    QuotaExceededError,
    QuotaReservationSpec,
    floor_day_utc,
    floor_subminute_utc,
    purge_expired_quota_counters,
    reserve_quotas_atomic,
)
from app.ingestion.git import clone_repository
from app.main import app
from tests.conftest import get_test_database_url


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "ai_embedding_provider": "ollama",
        "ai_llm_provider": "ollama",
        "ollama_embedding_model": "qwen3-embedding:0.6b",
        "ollama_llm_model": "qwen2.5-coder:7b",
        "embedding_dimensions": 1024,
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_quota_rejects_zero_or_negative_delta_and_initial_insert_over_limit(
    db_session: AsyncSession,
) -> None:
    day_start, retry_after = floor_day_utc()

    with pytest.raises(ValueError, match="positive"):
        await reserve_quotas_atomic(
            db_session,
            [
                QuotaReservationSpec(
                    scope_type="global",
                    scope_key="global",
                    metric="daily_imports",
                    window_start=day_start,
                    delta=0,
                    limit=5,
                    retry_after_seconds=retry_after,
                )
            ],
        )

    with pytest.raises(ValueError, match="positive"):
        await reserve_quotas_atomic(
            db_session,
            [
                QuotaReservationSpec(
                    scope_type="global",
                    scope_key="global",
                    metric="daily_imports",
                    window_start=day_start,
                    delta=-2,
                    limit=5,
                    retry_after_seconds=retry_after,
                )
            ],
        )

    with pytest.raises(QuotaExceededError):
        await reserve_quotas_atomic(
            db_session,
            [
                QuotaReservationSpec(
                    scope_type="global",
                    scope_key="global_over_init",
                    metric="daily_imports",
                    window_start=day_start,
                    delta=5,
                    limit=3,
                    retry_after_seconds=retry_after,
                )
            ],
        )

    row = (
        await db_session.execute(
            select(UsageQuotaCounter).where(UsageQuotaCounter.scope_key == "global_over_init")
        )
    ).scalar_one_or_none()
    assert row is None


@pytest.mark.asyncio
async def test_quota_db_check_constraints_enforced(db_session: AsyncSession) -> None:
    day_start, _ = floor_day_utc()
    bad_count = UsageQuotaCounter(
        scope_type="global",
        scope_key="bad_count",
        metric="daily_imports",
        window_start=day_start,
        count=-1,
    )
    db_session.add(bad_count)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()

    bad_scope = UsageQuotaCounter(
        scope_type="invalid_scope",
        scope_key="bad_scope",
        metric="daily_imports",
        window_start=day_start,
        count=1,
    )
    db_session.add(bad_scope)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_quota_atomic_multi_metric_rollback(db_session: AsyncSession) -> None:
    day_start, day_retry = floor_day_utc()
    submin_curr, submin_prev, submin_retry = floor_subminute_utc()
    key = f"rollback-{uuid4()}"

    # Pre-fill rpm_requests to limit=1
    await reserve_quotas_atomic(
        db_session,
        [
            QuotaReservationSpec(
                scope_type="provider",
                scope_key=key,
                metric="rpm_requests",
                window_start=submin_curr,
                delta=1,
                limit=1,
                retry_after_seconds=submin_retry,
                sliding_prev_window=submin_prev,
            )
        ],
    )

    # Attempt atomic reservation of both daily_imports (has room) and rpm_requests (at limit)
    with pytest.raises(QuotaExceededError):
        await reserve_quotas_atomic(
            db_session,
            [
                QuotaReservationSpec(
                    scope_type="user",
                    scope_key=key,
                    metric="daily_imports",
                    window_start=day_start,
                    delta=1,
                    limit=5,
                    retry_after_seconds=day_retry,
                ),
                QuotaReservationSpec(
                    scope_type="provider",
                    scope_key=key,
                    metric="rpm_requests",
                    window_start=submin_curr,
                    delta=1,
                    limit=1,
                    retry_after_seconds=submin_retry,
                    sliding_prev_window=submin_prev,
                ),
            ],
        )

    # daily_imports must have been rolled back (never persisted)
    daily_row = (
        await db_session.execute(
            select(UsageQuotaCounter).where(
                UsageQuotaCounter.scope_key == key,
                UsageQuotaCounter.metric == "daily_imports",
            )
        )
    ).scalar_one_or_none()
    assert daily_row is None


@pytest.mark.asyncio
async def test_quota_adjacent_minute_burst_protection(db_session: AsyncSession) -> None:
    now = datetime(2026, 12, 17, 12, 1, 5, tzinfo=UTC)
    submin_curr, submin_prev, submin_retry = floor_subminute_utc(now)

    # Fill previous 30s bucket with 20,000 tokens
    await reserve_quotas_atomic(
        db_session,
        [
            QuotaReservationSpec(
                scope_type="provider",
                scope_key="gemini_burst",
                metric="tpm_tokens",
                window_start=submin_prev,
                delta=20_000,
                limit=24_000,
                retry_after_seconds=submin_retry,
            )
        ],
    )

    # Requesting 5,000 tokens in current 30s bucket exceeds 24,000 sliding limit (20k + 5k > 24k)
    with pytest.raises(QuotaExceededError):
        await reserve_quotas_atomic(
            db_session,
            [
                QuotaReservationSpec(
                    scope_type="provider",
                    scope_key="gemini_burst",
                    metric="tpm_tokens",
                    window_start=submin_curr,
                    delta=5_000,
                    limit=24_000,
                    retry_after_seconds=submin_retry,
                    sliding_prev_window=submin_prev,
                )
            ],
        )


@pytest.mark.asyncio
async def test_quota_postgres_concurrency_and_restart_persistence(
    db_session: AsyncSession,
) -> None:
    test_db_url = get_test_database_url()
    scope_key = f"conc-{uuid4()}"
    day_start, day_retry = floor_day_utc()

    engine1 = create_async_engine(test_db_url, poolclass=NullPool, query_cache_size=0)
    maker1 = async_sessionmaker(engine1, expire_on_commit=False)

    async def _try_reserve() -> bool:
        async with maker1() as session:
            try:
                await reserve_quotas_atomic(
                    session,
                    [
                        QuotaReservationSpec(
                            scope_type="user",
                            scope_key=scope_key,
                            metric="daily_imports",
                            window_start=day_start,
                            delta=1,
                            limit=2,
                            retry_after_seconds=day_retry,
                        )
                    ],
                )
                return True
            except QuotaExceededError:
                return False

    try:
        outcomes = await asyncio.gather(*[_try_reserve() for _ in range(8)])
        assert sum(1 for ok in outcomes if ok) == 2
    finally:
        await engine1.dispose()

    # Simulate application restart with a fresh engine and verify count persisted
    engine2 = create_async_engine(test_db_url, poolclass=NullPool, query_cache_size=0)
    maker2 = async_sessionmaker(engine2, expire_on_commit=False)
    try:
        async with maker2() as session2:
            with pytest.raises(QuotaExceededError):
                await reserve_quotas_atomic(
                    session2,
                    [
                        QuotaReservationSpec(
                            scope_type="user",
                            scope_key=scope_key,
                            metric="daily_imports",
                            window_start=day_start,
                            delta=1,
                            limit=2,
                            retry_after_seconds=day_retry,
                        )
                    ],
                )
            await session2.execute(
                delete(UsageQuotaCounter).where(UsageQuotaCounter.scope_key == scope_key)
            )
            await session2.commit()
    finally:
        await engine2.dispose()


@pytest.mark.asyncio
async def test_quota_fails_closed_on_database_error() -> None:
    session = AsyncMock(spec=AsyncSession)
    session.in_transaction.return_value = False
    session.begin.side_effect = OperationalError("stmt", {}, Exception("db down"))
    day_start, day_retry = floor_day_utc()

    with pytest.raises(QuotaAccountingUnavailableError):
        await reserve_quotas_atomic(
            session,
            [
                QuotaReservationSpec(
                    scope_type="global",
                    scope_key="global",
                    metric="daily_imports",
                    window_start=day_start,
                    delta=1,
                    limit=10,
                    retry_after_seconds=day_retry,
                )
            ],
        )


@pytest.mark.asyncio
async def test_purge_expired_quota_counters_bounded(db_session: AsyncSession) -> None:
    now = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    old_window = now - timedelta(days=10)
    recent_window = now - timedelta(days=1)

    for i in range(3):
        db_session.add(
            UsageQuotaCounter(
                scope_type="global",
                scope_key=f"old_{i}",
                metric="daily_imports",
                window_start=old_window,
                count=1,
            )
        )
    db_session.add(
        UsageQuotaCounter(
            scope_type="global",
            scope_key="recent_0",
            metric="daily_imports",
            window_start=recent_window,
            count=1,
        )
    )
    await db_session.flush()

    deleted_batch = await purge_expired_quota_counters(
        db_session, retention_days=7, before=now, batch_limit=2
    )
    assert deleted_batch == 2

    deleted_rest = await purge_expired_quota_counters(
        db_session, retention_days=7, before=now, batch_limit=10
    )
    assert deleted_rest == 1

    remaining = (
        await db_session.execute(
            select(UsageQuotaCounter).where(UsageQuotaCounter.scope_key == "recent_0")
        )
    ).scalar_one_or_none()
    assert remaining is not None


@pytest.mark.asyncio
async def test_chunked_request_without_content_length_rejected_with_413() -> None:
    async def _large_stream() -> AsyncIterator[bytes]:
        chunk = b"x" * (256 * 1024)
        for _ in range(5):  # 1.25 MiB > 1 MiB limit
            yield chunk

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/v1/auth/login",
            content=_large_stream(),
            headers={"Content-Type": "application/json"},
        )

    assert response.status_code == 413
    assert response.json()["code"] == "PAYLOAD_TOO_LARGE"


@pytest.mark.asyncio
async def test_clone_repository_kills_subprocess_on_disk_limit(tmp_path: Path) -> None:
    dest = tmp_path / "repo"

    class _FakeProc:
        def __init__(self) -> None:
            self.returncode: int | None = None
            self.killed = False

        async def communicate(self) -> tuple[bytes, bytes]:
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "big.bin").write_bytes(b"a" * (1024 * 1024 + 512))
            await asyncio.sleep(2.0)
            self.returncode = 0
            return b"", b""

        def kill(self) -> None:
            self.killed = True
            self.returncode = -9

        async def wait(self) -> int:
            return -9

    fake_proc = _FakeProc()

    with (
        patch("app.ingestion.git.asyncio.create_subprocess_exec", return_value=fake_proc),
        patch(
            "app.ingestion.git.get_settings",
            return_value=_make_settings(
                max_clone_disk_bytes=1024 * 1024, git_clone_timeout_seconds=10
            ),
        ),
        pytest.raises(RepositoryLimitError) as exc_info,
    ):
        await clone_repository("https://github.com/octocat/Hello-World", dest)

    assert exc_info.value.status_code == 413
    assert exc_info.value.code == "REPOSITORY_CLONE_TOO_LARGE"
    assert fake_proc.killed is True


@pytest.mark.asyncio
async def test_registration_abuse_protection_returns_429(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.services.quotas.get_settings",
        lambda: _make_settings(daily_registrations_per_ip=2, daily_registrations_global=50),
    )

    for idx in range(2):
        resp = await client.post(
            "/api/v1/auth/register",
            json={
                "email": f"abuse_{idx}_{uuid4()}@example.com",
                "password": "Password123!",
                "display_name": f"User {idx}",
            },
        )
        assert resp.status_code == 201

    blocked = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"abuse_blocked_{uuid4()}@example.com",
            "password": "Password123!",
            "display_name": "Blocked User",
        },
    )
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers
    assert blocked.json()["code"] == "QUOTA_EXCEEDED"
