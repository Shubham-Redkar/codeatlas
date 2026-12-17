"""add usage_quota_counters table

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-17 20:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f6a7b8c9d0e1"
down_revision: str | Sequence[str] | None = "e5f6a7b8c9d0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "usage_quota_counters",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scope_type", sa.String(length=16), nullable=False),
        sa.Column("scope_key", sa.String(length=64), nullable=False),
        sa.Column("metric", sa.String(length=48), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("count >= 0", name="ck_usage_quota_counters_count_non_negative"),
        sa.CheckConstraint(
            "scope_type IN ('user', 'global', 'provider')",
            name="ck_usage_quota_counters_scope_type",
        ),
        sa.CheckConstraint(
            "length(trim(scope_key)) > 0",
            name="ck_usage_quota_counters_scope_key_non_empty",
        ),
        sa.CheckConstraint(
            "length(trim(metric)) > 0",
            name="ck_usage_quota_counters_metric_non_empty",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "scope_type",
            "scope_key",
            "metric",
            "window_start",
            name="uq_usage_quota_counter_bucket",
        ),
    )
    op.create_index(
        "ix_usage_quota_counters_window_start",
        "usage_quota_counters",
        ["window_start"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_usage_quota_counters_window_start", table_name="usage_quota_counters")
    op.drop_table("usage_quota_counters")
