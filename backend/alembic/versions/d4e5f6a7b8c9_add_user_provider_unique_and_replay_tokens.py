"""add user_provider unique constraint and consumed_security_tokens

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-14 13:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4e5f6a7b8c9"
down_revision: str | Sequence[str] | None = "c3d4e5f6a7b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_user_identities_user_provider",
        "user_identities",
        ["user_id", "provider"],
    )

    op.create_table(
        "consumed_security_tokens",
        sa.Column("purpose", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column("jti", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "consumed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_consumed_security_tokens_expires_at",
        "consumed_security_tokens",
        ["expires_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_consumed_security_tokens_expires_at", table_name="consumed_security_tokens")
    op.drop_table("consumed_security_tokens")
    op.drop_constraint("uq_user_identities_user_provider", "user_identities", type_="unique")
