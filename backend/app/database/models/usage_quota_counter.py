from datetime import datetime
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy import CheckConstraint, DateTime, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class UsageQuotaCounter(Base):
    """
    Durable PostgreSQL quota counter for single-worker and multi-worker rate/usage accounting.
    """

    __tablename__ = "usage_quota_counters"
    __table_args__ = (
        UniqueConstraint(
            "scope_type",
            "scope_key",
            "metric",
            "window_start",
            name="uq_usage_quota_counter_bucket",
        ),
        CheckConstraint("count >= 0", name="ck_usage_quota_counters_count_non_negative"),
        CheckConstraint(
            "scope_type IN ('user', 'global', 'provider')",
            name="ck_usage_quota_counters_scope_type",
        ),
        CheckConstraint(
            "length(trim(scope_key)) > 0",
            name="ck_usage_quota_counters_scope_key_non_empty",
        ),
        CheckConstraint(
            "length(trim(metric)) > 0",
            name="ck_usage_quota_counters_metric_non_empty",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
        nullable=False,
    )

    scope_type: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
    )

    scope_key: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    metric: Mapped[str] = mapped_column(
        String(48),
        nullable=False,
    )

    window_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )

    count: Mapped[int] = mapped_column(
        Integer,
        server_default=sa.text("0"),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
