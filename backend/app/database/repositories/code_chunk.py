import math
from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ...retrieval import CodeChunk as ParsedCodeChunk
from ..models import CodeChunkRecord, RepositoryFile

EMBEDDING_DIMENSIONS = 1024


async def replace_code_chunks(
    session: AsyncSession,
    repository_file_id: UUID,
    chunks: list[ParsedCodeChunk],
) -> list[CodeChunkRecord]:
    """Replace all persisted code chunks for a file."""

    await session.execute(
        delete(CodeChunkRecord).where(
            CodeChunkRecord.repository_file_id == repository_file_id,
        )
    )

    chunk_records = [
        CodeChunkRecord(
            repository_file_id=repository_file_id,
            file_path=chunk.file_path,
            language=chunk.language,
            content=chunk.content,
            start_byte=chunk.start_byte,
            end_byte=chunk.end_byte,
            start_line=chunk.start_line,
            end_line=chunk.end_line,
            symbol_name=chunk.symbol_name,
            symbol_kind=chunk.symbol_kind,
            parent_name=chunk.parent_name,
        )
        for chunk in chunks
    ]

    session.add_all(chunk_records)
    await session.flush()

    return chunk_records


async def get_file_code_chunks(
    session: AsyncSession,
    repository_file_id: UUID,
) -> list[CodeChunkRecord]:
    """Return all persisted code chunks for a file."""
    result = await session.execute(
        select(CodeChunkRecord)
        .where(CodeChunkRecord.repository_file_id == repository_file_id)
        .order_by(CodeChunkRecord.start_byte)
    )

    return list(result.scalars().all())


async def update_code_chunk_embeddings(
    session: AsyncSession,
    chunk_records: list[CodeChunkRecord],
    embeddings: list[list[float]],
) -> None:
    """Update embedding vectors for persisted code chunk records."""
    if len(chunk_records) != len(embeddings):
        raise ValueError(
            f"Mismatched count: {len(chunk_records)} chunk records "
            f"and {len(embeddings)} embeddings."
        )

    for record, embedding in zip(chunk_records, embeddings, strict=True):
        record.embedding = embedding

    await session.flush()


async def search_similar_code_chunks(
    session: AsyncSession,
    repository_id: UUID,
    query_embedding: list[float],
    limit: int = 10,
) -> list[tuple[CodeChunkRecord, float]]:
    """Search code chunks ordered by cosine similarity distance to the query embedding."""
    if len(query_embedding) != EMBEDDING_DIMENSIONS:
        raise ValueError(
            f"Query embedding must contain exactly {EMBEDDING_DIMENSIONS} dimensions, "
            f"got {len(query_embedding)}."
        )

    if not all(isinstance(val, (int, float)) and math.isfinite(val) for val in query_embedding):
        raise ValueError("Query embedding must contain only finite numeric values.")

    if limit <= 0:
        raise ValueError(f"Limit must be greater than zero, got {limit}.")

    distance_col = CodeChunkRecord.embedding.cosine_distance(query_embedding).label("distance")

    statement = (
        select(CodeChunkRecord, distance_col)
        .join(CodeChunkRecord.repository_file)
        .where(
            RepositoryFile.repository_id == repository_id,
            CodeChunkRecord.embedding.is_not(None),
        )
        .order_by(distance_col.asc())
        .limit(limit)
    )

    result = await session.execute(statement)

    return [(record, float(distance)) for record, distance in result.all()]


async def get_repository_code_chunks(
    session: AsyncSession,
    repository_id: UUID,
) -> list[CodeChunkRecord]:
    """Return all persisted code chunks for a repository."""
    result = await session.execute(
        select(CodeChunkRecord)
        .join(CodeChunkRecord.repository_file)
        .where(RepositoryFile.repository_id == repository_id)
        .order_by(CodeChunkRecord.file_path, CodeChunkRecord.start_byte)
    )

    return list(result.scalars().all())


async def get_repository_code_chunks_by_ids(
    session: AsyncSession,
    repository_id: UUID,
    chunk_ids: Iterable[UUID],
) -> list[CodeChunkRecord]:
    """Return code chunks belonging to a repository matching the specified IDs."""
    ids = list(chunk_ids)
    if not ids:
        return []

    result = await session.execute(
        select(CodeChunkRecord)
        .join(CodeChunkRecord.repository_file)
        .where(
            RepositoryFile.repository_id == repository_id,
            CodeChunkRecord.id.in_(ids),
        )
        .order_by(CodeChunkRecord.file_path, CodeChunkRecord.start_byte)
    )

    return list(result.scalars().all())


async def get_unembedded_code_chunks(
    session: AsyncSession,
    repository_id: UUID,
) -> list[CodeChunkRecord]:
    """Return all code chunks for a repository where embedding IS NULL, in deterministic order."""
    result = await session.execute(
        select(CodeChunkRecord)
        .join(CodeChunkRecord.repository_file)
        .where(
            RepositoryFile.repository_id == repository_id,
            CodeChunkRecord.embedding.is_(None),
        )
        .order_by(CodeChunkRecord.file_path, CodeChunkRecord.start_byte, CodeChunkRecord.id)
    )
    return list(result.scalars().all())


async def get_unembedded_code_chunks_page(
    session: AsyncSession,
    repository_id: UUID,
    page_size: int = 32,
    after_cursor: tuple[str, int, UUID] | None = None,
) -> list[CodeChunkRecord]:
    """
    Return a bounded page of un-embedded code chunks using keyset pagination.

    Ordering is deterministic by (file_path, start_byte, id).  Pass the last
    record's (file_path, start_byte, id) as *after_cursor* to fetch the next page.

    Keyset pagination is safe here because:
    - Already-embedded records are excluded by the ``embedding IS NULL`` filter.
    - The cursor advances past processed chunk IDs so no row is visited twice.
    - Rows updated during iteration (embedding filled in) fall out of subsequent
      pages automatically due to the IS NULL predicate.
    """
    from sqlalchemy import tuple_

    q = (
        select(CodeChunkRecord)
        .join(CodeChunkRecord.repository_file)
        .where(
            RepositoryFile.repository_id == repository_id,
            CodeChunkRecord.embedding.is_(None),
        )
        .order_by(CodeChunkRecord.file_path, CodeChunkRecord.start_byte, CodeChunkRecord.id)
        .limit(page_size)
    )

    if after_cursor is not None:
        after_path, after_byte, after_id = after_cursor
        # Keyset: skip all rows at or before the cursor position
        q = q.where(
            tuple_(CodeChunkRecord.file_path, CodeChunkRecord.start_byte, CodeChunkRecord.id)
            > (after_path, after_byte, after_id)
        )

    result = await session.execute(q)
    return list(result.scalars().all())


async def reset_repository_embeddings(
    session: AsyncSession,
    repository_id: UUID,
) -> int:
    """Reset all embeddings for a repository to NULL when model changes."""
    file_ids_subquery = (
        select(RepositoryFile.id)
        .where(RepositoryFile.repository_id == repository_id)
        .scalar_subquery()
    )
    result = await session.execute(
        update(CodeChunkRecord)
        .where(CodeChunkRecord.repository_file_id.in_(file_ids_subquery))
        .values(embedding=None)
    )
    return result.rowcount  # type: ignore[return-value]


async def get_repositories_embedding_stats(
    session: AsyncSession | None,
    repository_ids: Iterable[UUID],
) -> dict[UUID, tuple[int, int]]:
    """Return {repository_id: (total_chunks, embedded_chunks)} for the given repositories."""
    repo_ids = list(repository_ids)
    if session is None or not repo_ids:
        return {}

    stmt = (
        select(
            RepositoryFile.repository_id,
            func.count(CodeChunkRecord.id),
            func.count(CodeChunkRecord.embedding),
        )
        .join(CodeChunkRecord, CodeChunkRecord.repository_file_id == RepositoryFile.id)
        .where(RepositoryFile.repository_id.in_(repo_ids))
        .group_by(RepositoryFile.repository_id)
    )
    result = await session.execute(stmt)
    return {
        repo_id: (int(total_count), int(embedded_count))
        for repo_id, total_count, embedded_count in result.all()
    }
