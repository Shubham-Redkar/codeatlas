"""add content and encoding to repository files

Revision ID: e5a7b8c9d012
Revises: c8273bd2a07f
Create Date: 2026-11-18 21:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e5a7b8c9d012"
down_revision: str | Sequence[str] | None = "c8273bd2a07f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "repository_files",
        sa.Column("content", sa.Text(), nullable=True),
    )
    op.add_column(
        "repository_files",
        sa.Column("encoding", sa.String(length=32), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("repository_files", "encoding")
    op.drop_column("repository_files", "content")
