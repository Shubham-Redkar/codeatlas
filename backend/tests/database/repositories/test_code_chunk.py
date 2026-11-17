import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import CodeChunkRecord, Repository, RepositoryFile
from app.database.repositories import (
    get_file_code_chunks,
    replace_code_chunks,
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
