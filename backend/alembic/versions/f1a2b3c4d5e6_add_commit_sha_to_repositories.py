"""add commit_sha to repositories

Revision ID: f1a2b3c4d5e6
Revises: e5a7b8c9d012
Create Date: 2026-11-18 21:55:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f1a2b3c4d5e6"
down_revision: str | Sequence[str] | None = "e5a7b8c9d012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "repositories",
        sa.Column("commit_sha", sa.String(length=40), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("repositories", "commit_sha")
