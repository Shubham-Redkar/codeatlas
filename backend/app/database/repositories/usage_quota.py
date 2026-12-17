from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.usage_quota_counter import UsageQuotaCounter


class QuotaExceededError(Exception):
    """Raised when an atomic quota reservation exceeds a configured limit."""

    def __init__(
        self,
        message: str,
        *,
        metric: str,
        retry_after_seconds: int,
        code: str = "QUOTA_EXCEEDED",
    ) -> None:
        super().__init__(message)
        self.metric = metric
        self.retry_after_seconds = max(1, retry_after_seconds)
        self.code = code


class QuotaAccountingUnavailableError(Exception):
    """Raised when durable quota accounting fails (fail-closed)."""


@dataclass(frozen=True, slots=True)
class QuotaReservationSpec:
    """Single quota bucket reservation specification."""

    scope_type: str
    scope_key: str
    metric: str
    window_start: datetime
    delta: int
    limit: int
    retry_after_seconds: int
    sliding_prev_window: datetime | None = None


def floor_day_utc(now: datetime | None = None) -> tuple[datetime, int]:
    """Return UTC start of day and seconds remaining until next UTC day."""
    ts = (now or datetime.now(UTC)).astimezone(UTC)
    start = ts.replace(hour=0, minute=0, second=0, microsecond=0)
    next_day = start + timedelta(days=1)
    retry_after = max(1, int((next_day - ts).total_seconds()))
    return start, retry_after


def floor_subminute_utc(
    now: datetime | None = None,
    *,
    bucket_seconds: int = 30,
) -> tuple[datetime, datetime, int]:
    """Return (current_bucket_start, prev_bucket_start, retry_after_seconds).

    Using 30-second buckets and checking ``prev + current <= limit`` prevents
    2x boundary bursts across adjacent minute windows.
    """
    ts = (now or datetime.now(UTC)).astimezone(UTC)
    floored_second = (ts.second // bucket_seconds) * bucket_seconds
    current = ts.replace(second=floored_second, microsecond=0)
    prev = current - timedelta(seconds=bucket_seconds)
    next_bucket = current + timedelta(seconds=bucket_seconds)
    retry_after = max(1, int((next_bucket - ts).total_seconds()) + 1)
    return current, prev, retry_after


async def _reserve_single_counter(
    session: AsyncSession,
    spec: QuotaReservationSpec,
) -> int:
    """Atomically reserve ``spec.delta`` in a single counter bucket.

    Enforces ``limit`` on both initial INSERT (checked before insert) and
    conflict UPDATE (``WHERE count + delta <= limit``).
    """
    if spec.delta <= 0:
        raise ValueError(f"Quota reservation delta must be positive, got {spec.delta}.")
    if spec.limit <= 0:
        raise ValueError(f"Quota limit must be positive, got {spec.limit}.")
    if spec.delta > spec.limit:
        raise QuotaExceededError(
            f"Requested quota ({spec.delta}) exceeds limit ({spec.limit}) for {spec.metric}.",
            metric=spec.metric,
            retry_after_seconds=spec.retry_after_seconds,
        )

    clean_scope_type = spec.scope_type.strip()
    clean_scope_key = spec.scope_key.strip()
    clean_metric = spec.metric.strip()

    # If adjacent-window sliding check is requested, lock/read previous bucket first
    # in deterministic order before mutating current bucket.
    prev_count = 0
    if spec.sliding_prev_window is not None:
        prev_stmt = (
            select(UsageQuotaCounter.count)
            .where(
                UsageQuotaCounter.scope_type == clean_scope_type,
                UsageQuotaCounter.scope_key == clean_scope_key,
                UsageQuotaCounter.metric == clean_metric,
                UsageQuotaCounter.window_start == spec.sliding_prev_window,
            )
            .with_for_update()
        )
        prev_val = (await session.execute(prev_stmt)).scalar_one_or_none()
        prev_count = int(prev_val) if prev_val is not None else 0
        if prev_count + spec.delta > spec.limit:
            raise QuotaExceededError(
                f"Rate limit exceeded for {clean_metric}. Please retry shortly.",
                metric=clean_metric,
                retry_after_seconds=spec.retry_after_seconds,
            )

    effective_limit = spec.limit - prev_count
    if spec.delta > effective_limit:
        raise QuotaExceededError(
            f"Rate limit exceeded for {clean_metric}. Please retry shortly.",
            metric=clean_metric,
            retry_after_seconds=spec.retry_after_seconds,
        )

    stmt = (
        pg_insert(UsageQuotaCounter)
        .values(
            scope_type=clean_scope_type,
            scope_key=clean_scope_key,
            metric=clean_metric,
            window_start=spec.window_start,
            count=spec.delta,
        )
        .on_conflict_do_update(
            index_elements=["scope_type", "scope_key", "metric", "window_start"],
            set_={
                "count": UsageQuotaCounter.count + spec.delta,
                "updated_at": func.now(),
            },
            where=(UsageQuotaCounter.count + spec.delta <= effective_limit),
        )
        .returning(UsageQuotaCounter.count)
    )
    result = await session.execute(stmt)
    new_count = result.scalar_one_or_none()
    if new_count is None:
        raise QuotaExceededError(
            f"Quota limit reached for {clean_metric}. Please retry later.",
            metric=clean_metric,
            retry_after_seconds=spec.retry_after_seconds,
        )
    return int(new_count)


async def reserve_quotas_atomic(
    session: AsyncSession,
    specs: Sequence[QuotaReservationSpec],
) -> dict[tuple[str, str, str, datetime], int]:
    """Atomically reserve multiple quota counters in deterministic key order.

    Commits the reservation before any external provider call so database row locks
    are never held across network I/O. Rolls back all reservations if any limit is
    exceeded. Fails closed on database errors.
    """
    if not specs:
        return {}

    for spec in specs:
        if spec.delta <= 0:
            raise ValueError(f"Quota reservation delta must be positive, got {spec.delta}.")
        if spec.limit <= 0:
            raise ValueError(f"Quota limit must be positive, got {spec.limit}.")

    ordered = sorted(
        specs,
        key=lambda s: (s.scope_type, s.scope_key, s.metric, s.window_start),
    )

    try:
        # Close any implicit read transaction opened by earlier auth dependencies.
        if session.in_transaction():
            await session.commit()

        results: dict[tuple[str, str, str, datetime], int] = {}
        async with session.begin():
            for spec in ordered:
                new_count = await _reserve_single_counter(session, spec)
                results[(spec.scope_type, spec.scope_key, spec.metric, spec.window_start)] = (
                    new_count
                )
        return results
    except QuotaExceededError:
        raise
    except SQLAlchemyError as exc:
        raise QuotaAccountingUnavailableError(
            "Quota accounting service is temporarily unavailable."
        ) from exc


async def purge_expired_quota_counters(
    session: AsyncSession,
    *,
    retention_days: int = 7,
    before: datetime | None = None,
    batch_limit: int = 1000,
) -> int:
    """Bounded cleanup of expired quota counter buckets older than ``retention_days``."""
    cutoff = (before or datetime.now(UTC)) - timedelta(days=retention_days)
    subq = (
        select(UsageQuotaCounter.id)
        .where(UsageQuotaCounter.window_start < cutoff)
        .limit(batch_limit)
    )
    ids = list((await session.execute(subq)).scalars().all())
    if not ids:
        return 0

    result = await session.execute(delete(UsageQuotaCounter).where(UsageQuotaCounter.id.in_(ids)))
    return int(result.rowcount or 0)  # pyright: ignore[reportAttributeAccessIssue]
