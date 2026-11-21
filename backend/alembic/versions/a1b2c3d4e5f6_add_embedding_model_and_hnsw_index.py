"""add embedding_model and hnsw index

Revision ID: a1b2c3d4e5f6
Revises: f1a2b3c4d5e6
Create Date: 2026-11-20 12:40:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a1b2c3d4e5f6"
down_revision: str | Sequence[str] | None = "f1a2b3c4d5e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Add embedding_model tracking column to repositories
    op.add_column(
        "repositories",
        sa.Column("embedding_model", sa.String(length=128), nullable=True),
    )

    # 2. Create HNSW index for cosine similarity on code_chunks.embedding
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_code_chunks_embedding_hnsw
        ON code_chunks
        USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64);
        """
    )


def downgrade() -> None:
    # 1. Drop HNSW index
    op.execute("DROP INDEX IF EXISTS idx_code_chunks_embedding_hnsw;")

    # 2. Drop embedding_model column
    op.drop_column("repositories", "embedding_model")
