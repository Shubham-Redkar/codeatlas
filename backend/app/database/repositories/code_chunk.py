from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...retrieval import CodeChunk as ParsedCodeChunk
from ..models import CodeChunkRecord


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
