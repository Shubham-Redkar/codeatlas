import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import CodeChunkRecord, Repository, RepositoryFile
from app.database.repositories import (
    get_file_code_chunks,
    replace_code_chunks,
    update_code_chunk_embeddings,
)
from app.retrieval import CodeChunk


async def create_repository_file(
    session: AsyncSession,
    path: str,
) -> RepositoryFile:
    repository = Repository(
        name=f"Repository {path}",
        url=f"https://github.com/example/{path}.git",
        branch="main",
    )
    session.add(repository)
    await session.flush()

    repository_file = RepositoryFile(
        repository_id=repository.id,
        path=path,
        content_hash="test-hash",
        size_bytes=100,
        language="python",
    )
    session.add(repository_file)
    await session.flush()

    return repository_file


def make_chunk(
    name: str,
    content: str,
    start_byte: int,
    end_byte: int,
) -> CodeChunk:
    return CodeChunk(
        file_path="src/main.py",
        language="python",
        content=content,
        start_byte=start_byte,
        end_byte=end_byte,
        start_line=1,
        end_line=3,
        symbol_name=name,
        symbol_kind="function",
    )


@pytest.mark.asyncio
async def test_replace_code_chunks_persists_chunks(
    db_session: AsyncSession,
) -> None:
    repository_file = await create_repository_file(
        db_session,
        "src/main.py",
    )

    chunks = [
        make_chunk("greet", "def greet(): pass", 0, 17),
        make_chunk("farewell", "def farewell(): pass", 18, 38),
    ]

    records = await replace_code_chunks(
        session=db_session,
        repository_file_id=repository_file.id,
        chunks=chunks,
    )

    assert len(records) == 2
    assert [record.symbol_name for record in records] == [
        "greet",
        "farewell",
    ]

    result = await db_session.execute(
        select(CodeChunkRecord).where(
            CodeChunkRecord.repository_file_id == repository_file.id,
        )
    )
    persisted = list(result.scalars())

    assert len(persisted) == 2


@pytest.mark.asyncio
async def test_replace_code_chunks_removes_old_chunks(
    db_session: AsyncSession,
) -> None:
    repository_file = await create_repository_file(
        db_session,
        "src/main.py",
    )

    await replace_code_chunks(
        session=db_session,
        repository_file_id=repository_file.id,
        chunks=[
            make_chunk("old_function", "def old_function(): pass", 0, 24),
        ],
    )

    await replace_code_chunks(
        session=db_session,
        repository_file_id=repository_file.id,
        chunks=[
            make_chunk("new_function", "def new_function(): pass", 0, 24),
        ],
    )

    records = await get_file_code_chunks(
        session=db_session,
        repository_file_id=repository_file.id,
    )

    assert len(records) == 1
    assert records[0].symbol_name == "new_function"


@pytest.mark.asyncio
async def test_replace_code_chunks_with_empty_list_clears_chunks(
    db_session: AsyncSession,
) -> None:
    repository_file = await create_repository_file(
        db_session,
        "src/main.py",
    )

    await replace_code_chunks(
        session=db_session,
        repository_file_id=repository_file.id,
        chunks=[
            make_chunk("greet", "def greet(): pass", 0, 17),
        ],
    )

    await replace_code_chunks(
        session=db_session,
        repository_file_id=repository_file.id,
        chunks=[],
    )

    records = await get_file_code_chunks(
        session=db_session,
        repository_file_id=repository_file.id,
    )

    assert records == []


@pytest.mark.asyncio
async def test_code_chunks_are_isolated_by_repository_file(
    db_session: AsyncSession,
) -> None:
    first_file = await create_repository_file(
        db_session,
        "src/first.py",
    )
    second_file = await create_repository_file(
        db_session,
        "src/second.py",
    )

    await replace_code_chunks(
        session=db_session,
        repository_file_id=first_file.id,
        chunks=[
            make_chunk("first_function", "def first_function(): pass", 0, 27),
        ],
    )

    await replace_code_chunks(
        session=db_session,
        repository_file_id=second_file.id,
        chunks=[
            make_chunk("second_function", "def second_function(): pass", 0, 29),
        ],
    )

    first_records = await get_file_code_chunks(
        session=db_session,
        repository_file_id=first_file.id,
    )
    second_records = await get_file_code_chunks(
        session=db_session,
        repository_file_id=second_file.id,
    )

    assert [record.symbol_name for record in first_records] == [
        "first_function",
    ]
    assert [record.symbol_name for record in second_records] == [
        "second_function",
    ]


@pytest.mark.asyncio
async def test_persist_and_retrieve_vector(
    db_session: AsyncSession,
) -> None:
    repository_file = await create_repository_file(
        db_session,
        "src/vector_test.py",
    )

    vector = [float(i) / 1024.0 for i in range(1024)]
    record = CodeChunkRecord(
        repository_file_id=repository_file.id,
        file_path="src/vector_test.py",
        language="python",
        content="def fn(): pass",
        start_byte=0,
        end_byte=14,
        start_line=1,
        end_line=1,
        symbol_name="fn",
        symbol_kind="function",
        embedding=vector,
    )
    db_session.add(record)
    await db_session.flush()

    result = await db_session.execute(
        select(CodeChunkRecord).where(CodeChunkRecord.id == record.id)
    )
    persisted = result.scalar_one()

    assert persisted.embedding is not None
    assert len(persisted.embedding) == 1024
    assert persisted.embedding == pytest.approx(vector, abs=1e-5)


@pytest.mark.asyncio
async def test_persist_and_retrieve_chunk_with_none_embedding(
    db_session: AsyncSession,
) -> None:
    repository_file = await create_repository_file(
        db_session,
        "src/none_test.py",
    )

    record = CodeChunkRecord(
        repository_file_id=repository_file.id,
        file_path="src/none_test.py",
        language="python",
        content="def fn(): pass",
        start_byte=0,
        end_byte=14,
        start_line=1,
        end_line=1,
        symbol_name="fn",
        symbol_kind="function",
        embedding=None,
    )
    db_session.add(record)
    await db_session.flush()

    result = await db_session.execute(
        select(CodeChunkRecord).where(CodeChunkRecord.id == record.id)
    )
    persisted = result.scalar_one()

    assert persisted.embedding is None


@pytest.mark.asyncio
async def test_update_code_chunk_embeddings(
    db_session: AsyncSession,
) -> None:
    repository_file = await create_repository_file(
        db_session,
        "src/update_test.py",
    )

    records = await replace_code_chunks(
        session=db_session,
        repository_file_id=repository_file.id,
        chunks=[
            make_chunk("first", "def first(): pass", 0, 17),
            make_chunk("second", "def second(): pass", 18, 37),
        ],
    )

    vec1 = [0.1] * 1024
    vec2 = [0.2] * 1024

    await update_code_chunk_embeddings(
        session=db_session,
        chunk_records=records,
        embeddings=[vec1, vec2],
    )

    updated_records = await get_file_code_chunks(
        session=db_session,
        repository_file_id=repository_file.id,
    )

    assert len(updated_records) == 2
    assert updated_records[0].embedding is not None
    assert updated_records[0].embedding == pytest.approx(vec1, abs=1e-5)
    assert updated_records[1].embedding is not None
    assert updated_records[1].embedding == pytest.approx(vec2, abs=1e-5)


@pytest.mark.asyncio
async def test_update_code_chunk_embeddings_isolation_by_file(
    db_session: AsyncSession,
) -> None:
    first_file = await create_repository_file(
        db_session,
        "src/file1.py",
    )
    second_file = await create_repository_file(
        db_session,
        "src/file2.py",
    )

    first_records = await replace_code_chunks(
        session=db_session,
        repository_file_id=first_file.id,
        chunks=[
            make_chunk("first_fn", "def first_fn(): pass", 0, 20),
        ],
    )
    await replace_code_chunks(
        session=db_session,
        repository_file_id=second_file.id,
        chunks=[
            make_chunk("second_fn", "def second_fn(): pass", 0, 21),
        ],
    )

    vec = [0.5] * 1024
    await update_code_chunk_embeddings(
        session=db_session,
        chunk_records=first_records,
        embeddings=[vec],
    )

    refreshed_first = await get_file_code_chunks(
        session=db_session,
        repository_file_id=first_file.id,
    )
    refreshed_second = await get_file_code_chunks(
        session=db_session,
        repository_file_id=second_file.id,
    )

    assert refreshed_first[0].embedding is not None
    assert refreshed_first[0].embedding == pytest.approx(vec, abs=1e-5)
    assert refreshed_second[0].embedding is None


@pytest.mark.asyncio
async def test_update_code_chunk_embeddings_mismatched_counts_raises_value_error(
    db_session: AsyncSession,
) -> None:
    repository_file = await create_repository_file(
        db_session,
        "src/mismatch_test.py",
    )

    records = await replace_code_chunks(
        session=db_session,
        repository_file_id=repository_file.id,
        chunks=[
            make_chunk("first", "def first(): pass", 0, 17),
            make_chunk("second", "def second(): pass", 18, 37),
        ],
    )

    with pytest.raises(ValueError, match="Mismatched count"):
        await update_code_chunk_embeddings(
            session=db_session,
            chunk_records=records,
            embeddings=[[0.1] * 1024],
        )

    refreshed_records = await get_file_code_chunks(
        session=db_session,
        repository_file_id=repository_file.id,
    )
    assert all(record.embedding is None for record in refreshed_records)


@pytest.mark.asyncio
async def test_update_code_chunk_embeddings_mismatched_count_raises_without_db() -> None:
    from typing import cast
    from unittest.mock import AsyncMock, MagicMock

    session = AsyncMock(spec=AsyncSession)
    records = [
        cast(CodeChunkRecord, MagicMock(spec=CodeChunkRecord)),
        cast(CodeChunkRecord, MagicMock(spec=CodeChunkRecord)),
    ]
    embeddings = [[0.1] * 1024]

    with pytest.raises(ValueError, match="Mismatched count"):
        await update_code_chunk_embeddings(
            session=session,
            chunk_records=records,
            embeddings=embeddings,
        )

    session.flush.assert_not_called()
