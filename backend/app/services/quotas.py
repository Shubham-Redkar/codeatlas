from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from math import ceil
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import Settings, get_settings
from ..database.repositories.usage_quota import (
    QuotaExceededError,
    QuotaReservationSpec,
    floor_day_utc,
    floor_subminute_utc,
    reserve_quotas_atomic,
)
from ..retrieval.embedding import DEFAULT_BATCH_SIZE

_IMPORT_SEMAPHORE: asyncio.Semaphore | None = None
_IMPORT_SEMAPHORE_LIMIT: int | None = None
_REASONING_SEMAPHORE: asyncio.Semaphore | None = None
_REASONING_SEMAPHORE_LIMIT: int | None = None


def _get_import_semaphore(limit: int) -> asyncio.Semaphore:
    global _IMPORT_SEMAPHORE, _IMPORT_SEMAPHORE_LIMIT
    if _IMPORT_SEMAPHORE is None or limit != _IMPORT_SEMAPHORE_LIMIT:
        _IMPORT_SEMAPHORE = asyncio.Semaphore(limit)
        _IMPORT_SEMAPHORE_LIMIT = limit
    return _IMPORT_SEMAPHORE


def _get_reasoning_semaphore(limit: int) -> asyncio.Semaphore:
    global _REASONING_SEMAPHORE, _REASONING_SEMAPHORE_LIMIT
    if _REASONING_SEMAPHORE is None or limit != _REASONING_SEMAPHORE_LIMIT:
        _REASONING_SEMAPHORE = asyncio.Semaphore(limit)
        _REASONING_SEMAPHORE_LIMIT = limit
    return _REASONING_SEMAPHORE


@asynccontextmanager
async def import_concurrency_guard(settings: Settings | None = None) -> AsyncIterator[None]:
    """Enforce single-worker concurrent import bound."""
    app_settings = settings or get_settings()
    sem = _get_import_semaphore(app_settings.max_concurrent_imports)
    if sem.locked():
        raise QuotaExceededError(
            "Another repository import is currently in progress. Please retry shortly.",
            metric="concurrent_imports",
            retry_after_seconds=10,
            code="CONCURRENCY_LIMIT_EXCEEDED",
        )
    await sem.acquire()
    try:
        yield
    finally:
        sem.release()


@asynccontextmanager
async def reasoning_concurrency_guard(settings: Settings | None = None) -> AsyncIterator[None]:
    """Enforce single-worker concurrent reasoning request bound."""
    app_settings = settings or get_settings()
    sem = _get_reasoning_semaphore(app_settings.max_concurrent_reasoning)
    if sem.locked():
        raise QuotaExceededError(
            "Too many concurrent reasoning requests are in progress. Please retry shortly.",
            metric="concurrent_reasoning",
            retry_after_seconds=5,
            code="CONCURRENCY_LIMIT_EXCEEDED",
        )
    await sem.acquire()
    try:
        yield
    finally:
        sem.release()


async def reserve_import_quotas(
    session: AsyncSession,
    *,
    user_id: UUID | None,
    chunk_count: int,
    estimated_tokens: int,
    settings: Settings | None = None,
) -> None:
    """Atomically reserve daily import and hosted embedding quotas before external calls."""
    app_settings = settings or get_settings()
    day_start, day_retry = floor_day_utc()
    submin_curr, submin_prev, submin_retry = floor_subminute_utc()

    specs: list[QuotaReservationSpec] = [
        QuotaReservationSpec(
            scope_type="global",
            scope_key="global",
            metric="daily_imports",
            window_start=day_start,
            delta=1,
            limit=app_settings.daily_imports_global,
            retry_after_seconds=day_retry,
        )
    ]
    if user_id is not None:
        specs.append(
            QuotaReservationSpec(
                scope_type="user",
                scope_key=str(user_id),
                metric="daily_imports",
                window_start=day_start,
                delta=1,
                limit=app_settings.daily_imports_per_user,
                retry_after_seconds=day_retry,
            )
        )

    if app_settings.ai_embedding_provider == "gemini" and chunk_count > 0:
        batch_size = max(1, DEFAULT_BATCH_SIZE)
        batch_requests = max(1, ceil(chunk_count / batch_size))
        token_budget = max(1, estimated_tokens)
        specs.extend(
            [
                QuotaReservationSpec(
                    scope_type="provider",
                    scope_key="gemini",
                    metric="rpm_requests",
                    window_start=submin_curr,
                    delta=batch_requests,
                    limit=app_settings.gemini_rpm_limit,
                    retry_after_seconds=submin_retry,
                    sliding_prev_window=submin_prev,
                ),
                QuotaReservationSpec(
                    scope_type="provider",
                    scope_key="gemini",
                    metric="rpd_requests",
                    window_start=day_start,
                    delta=batch_requests,
                    limit=app_settings.gemini_rpd_limit,
                    retry_after_seconds=day_retry,
                ),
                QuotaReservationSpec(
                    scope_type="provider",
                    scope_key="gemini",
                    metric="tpm_tokens",
                    window_start=submin_curr,
                    delta=token_budget,
                    limit=app_settings.gemini_tpm_limit,
                    retry_after_seconds=submin_retry,
                    sliding_prev_window=submin_prev,
                ),
            ]
        )

    await reserve_quotas_atomic(session, specs)


async def reserve_reasoning_quotas(
    session: AsyncSession,
    *,
    user_id: UUID | None,
    query_text: str,
    settings: Settings | None = None,
) -> None:
    """Atomically reserve daily reasoning and hosted AI provider quotas before external calls."""
    app_settings = settings or get_settings()
    day_start, day_retry = floor_day_utc()
    submin_curr, submin_prev, submin_retry = floor_subminute_utc()

    specs: list[QuotaReservationSpec] = [
        QuotaReservationSpec(
            scope_type="global",
            scope_key="global",
            metric="daily_reasoning",
            window_start=day_start,
            delta=1,
            limit=app_settings.daily_reasoning_global,
            retry_after_seconds=day_retry,
        )
    ]
    if user_id is not None:
        specs.append(
            QuotaReservationSpec(
                scope_type="user",
                scope_key=str(user_id),
                metric="daily_reasoning",
                window_start=day_start,
                delta=1,
                limit=app_settings.daily_reasoning_per_user,
                retry_after_seconds=day_retry,
            )
        )

    query_tokens = max(1, len(query_text) // 4)
    if app_settings.ai_embedding_provider == "gemini":
        specs.extend(
            [
                QuotaReservationSpec(
                    scope_type="provider",
                    scope_key="gemini",
                    metric="rpm_requests",
                    window_start=submin_curr,
                    delta=1,
                    limit=app_settings.gemini_rpm_limit,
                    retry_after_seconds=submin_retry,
                    sliding_prev_window=submin_prev,
                ),
                QuotaReservationSpec(
                    scope_type="provider",
                    scope_key="gemini",
                    metric="rpd_requests",
                    window_start=day_start,
                    delta=1,
                    limit=app_settings.gemini_rpd_limit,
                    retry_after_seconds=day_retry,
                ),
                QuotaReservationSpec(
                    scope_type="provider",
                    scope_key="gemini",
                    metric="tpm_tokens",
                    window_start=submin_curr,
                    delta=query_tokens,
                    limit=app_settings.gemini_tpm_limit,
                    retry_after_seconds=submin_retry,
                    sliding_prev_window=submin_prev,
                ),
            ]
        )

    if app_settings.ai_llm_provider == "groq":
        # Conservative estimate covering system prompt + bounded context + output
        estimated_groq_tokens = max(
            500,
            min(
                app_settings.groq_tpm_limit,
                (app_settings.groq_max_context_chars // 4) + query_tokens + 600,
            ),
        )
        specs.extend(
            [
                QuotaReservationSpec(
                    scope_type="provider",
                    scope_key="groq",
                    metric="rpm_requests",
                    window_start=submin_curr,
                    delta=1,
                    limit=app_settings.groq_rpm_limit,
                    retry_after_seconds=submin_retry,
                    sliding_prev_window=submin_prev,
                ),
                QuotaReservationSpec(
                    scope_type="provider",
                    scope_key="groq",
                    metric="rpd_requests",
                    window_start=day_start,
                    delta=1,
                    limit=app_settings.groq_rpd_limit,
                    retry_after_seconds=day_retry,
                ),
                QuotaReservationSpec(
                    scope_type="provider",
                    scope_key="groq",
                    metric="tpm_tokens",
                    window_start=submin_curr,
                    delta=estimated_groq_tokens,
                    limit=app_settings.groq_tpm_limit,
                    retry_after_seconds=submin_retry,
                    sliding_prev_window=submin_prev,
                ),
            ]
        )

    await reserve_quotas_atomic(session, specs)


async def reserve_registration_quotas(
    session: AsyncSession,
    *,
    client_ip: str | None,
    settings: Settings | None = None,
) -> None:
    """Enforce per-IP and global daily registration abuse limits."""
    app_settings = settings or get_settings()
    day_start, day_retry = floor_day_utc()
    ip_key = f"ip:{(client_ip or 'unknown').strip()[:56]}"
    specs = [
        QuotaReservationSpec(
            scope_type="user",
            scope_key=ip_key,
            metric="daily_registrations",
            window_start=day_start,
            delta=1,
            limit=app_settings.daily_registrations_per_ip,
            retry_after_seconds=day_retry,
        ),
        QuotaReservationSpec(
            scope_type="global",
            scope_key="global",
            metric="daily_registrations",
            window_start=day_start,
            delta=1,
            limit=app_settings.daily_registrations_global,
            retry_after_seconds=day_retry,
        ),
    ]
    await reserve_quotas_atomic(session, specs)
