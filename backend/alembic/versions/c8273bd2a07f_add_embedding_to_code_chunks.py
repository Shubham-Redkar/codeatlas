"""add embedding to code chunks

Revision ID: c8273bd2a07f
Revises: d59ce16e85cf
Create Date: 2026-11-17 18:20:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c8273bd2a07f"
down_revision: str | Sequence[str] | None = "d59ce16e85cf"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column(
        "code_chunks",
        sa.Column("embedding", Vector(1024), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("code_chunks", "embedding")
