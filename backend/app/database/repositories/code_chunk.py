import math
from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import delete, select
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
