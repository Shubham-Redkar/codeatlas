import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import CodeChunkRecord, Repository, RepositoryFile
from app.database.repositories import (
    get_file_code_chunks,
    replace_code_chunks,
    search_similar_code_chunks,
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


@pytest.mark.asyncio
async def test_search_similar_code_chunks_invalid_dimensions_raises() -> None:
    from unittest.mock import AsyncMock
    from uuid import uuid4

    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    with pytest.raises(ValueError, match="1024 dimensions"):
        await search_similar_code_chunks(
            session=session,
            repository_id=repo_id,
            query_embedding=[0.1] * 512,
        )

    session.execute.assert_not_called()


@pytest.mark.asyncio
async def test_search_similar_code_chunks_empty_embedding_raises() -> None:
    from unittest.mock import AsyncMock
    from uuid import uuid4

    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    with pytest.raises(ValueError, match="1024 dimensions"):
        await search_similar_code_chunks(
            session=session,
            repository_id=repo_id,
            query_embedding=[],
        )

    session.execute.assert_not_called()


@pytest.mark.asyncio
async def test_search_similar_code_chunks_nan_or_inf_raises() -> None:
    from unittest.mock import AsyncMock
    from uuid import uuid4

    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    nan_vector = [0.1] * 1024
    nan_vector[10] = float("nan")

    with pytest.raises(ValueError, match="finite numeric values"):
        await search_similar_code_chunks(
            session=session,
            repository_id=repo_id,
            query_embedding=nan_vector,
        )

    inf_vector = [0.1] * 1024
    inf_vector[10] = float("inf")

    with pytest.raises(ValueError, match="finite numeric values"):
        await search_similar_code_chunks(
            session=session,
            repository_id=repo_id,
            query_embedding=inf_vector,
        )

    neg_inf_vector = [0.1] * 1024
    neg_inf_vector[10] = float("-inf")

    with pytest.raises(ValueError, match="finite numeric values"):
        await search_similar_code_chunks(
            session=session,
            repository_id=repo_id,
            query_embedding=neg_inf_vector,
        )

    session.execute.assert_not_called()


@pytest.mark.asyncio
async def test_search_similar_code_chunks_invalid_limit_raises() -> None:
    from unittest.mock import AsyncMock
    from uuid import uuid4

    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    valid_vector = [0.1] * 1024

    with pytest.raises(ValueError, match="greater than zero"):
        await search_similar_code_chunks(
            session=session,
            repository_id=repo_id,
            query_embedding=valid_vector,
            limit=0,
        )

    with pytest.raises(ValueError, match="greater than zero"):
        await search_similar_code_chunks(
            session=session,
            repository_id=repo_id,
            query_embedding=valid_vector,
            limit=-5,
        )

    session.execute.assert_not_called()


@pytest.mark.asyncio
async def test_search_similar_code_chunks_returns_nearest_in_order(
    db_session: AsyncSession,
) -> None:
    repository = Repository(
        name="Vector Repo",
        url="https://github.com/example/vector-repo.git",
        branch="main",
    )
    db_session.add(repository)
    await db_session.flush()

    repository_file = RepositoryFile(
        repository_id=repository.id,
        path="src/math.py",
        content_hash="hash-1",
        size_bytes=100,
        language="python",
    )
    db_session.add(repository_file)
    await db_session.flush()

    query_vector = [1.0] + [0.0] * 1023
    vec_closest = [0.9] + [0.1] * 1023
    vec_middle = [0.5] + [0.5] * 1023
    vec_furthest = [0.0] + [1.0] * 1023

    chunks = [
        CodeChunkRecord(
            repository_file_id=repository_file.id,
            file_path="src/math.py",
            language="python",
            content="def middle(): pass",
            start_byte=0,
            end_byte=18,
            start_line=1,
            end_line=1,
            symbol_name="middle",
            symbol_kind="function",
            embedding=vec_middle,
        ),
        CodeChunkRecord(
            repository_file_id=repository_file.id,
            file_path="src/math.py",
            language="python",
            content="def closest(): pass",
            start_byte=19,
            end_byte=38,
            start_line=2,
            end_line=2,
            symbol_name="closest",
            symbol_kind="function",
            embedding=vec_closest,
        ),
        CodeChunkRecord(
            repository_file_id=repository_file.id,
            file_path="src/math.py",
            language="python",
            content="def furthest(): pass",
            start_byte=39,
            end_byte=59,
            start_line=3,
            end_line=3,
            symbol_name="furthest",
            symbol_kind="function",
            embedding=vec_furthest,
        ),
    ]
    db_session.add_all(chunks)
    await db_session.flush()

    results = await search_similar_code_chunks(
        session=db_session,
        repository_id=repository.id,
        query_embedding=query_vector,
        limit=10,
    )

    assert len(results) == 3
    assert [record.symbol_name for record, _ in results] == [
        "closest",
        "middle",
        "furthest",
    ]
    distances = [dist for _, dist in results]
    assert distances[0] < distances[1] < distances[2]
    assert all(isinstance(dist, float) for dist in distances)


@pytest.mark.asyncio
async def test_search_similar_code_chunks_filters_by_repository(
    db_session: AsyncSession,
) -> None:
    repo_target = Repository(
        name="Target Repo",
        url="https://github.com/example/target.git",
        branch="main",
    )
    repo_other = Repository(
        name="Other Repo",
        url="https://github.com/example/other.git",
        branch="main",
    )
    db_session.add_all([repo_target, repo_other])
    await db_session.flush()

    file_target = RepositoryFile(
        repository_id=repo_target.id,
        path="src/target.py",
        content_hash="h1",
        size_bytes=100,
        language="python",
    )
    file_other = RepositoryFile(
        repository_id=repo_other.id,
        path="src/other.py",
        content_hash="h2",
        size_bytes=100,
        language="python",
    )
    db_session.add_all([file_target, file_other])
    await db_session.flush()

    shared_vec = [0.1] * 1024
    chunk_target = CodeChunkRecord(
        repository_file_id=file_target.id,
        file_path="src/target.py",
        language="python",
        content="def target(): pass",
        start_byte=0,
        end_byte=18,
        start_line=1,
        end_line=1,
        symbol_name="target",
        symbol_kind="function",
        embedding=shared_vec,
    )
    chunk_other = CodeChunkRecord(
        repository_file_id=file_other.id,
        file_path="src/other.py",
        language="python",
        content="def other(): pass",
        start_byte=0,
        end_byte=17,
        start_line=1,
        end_line=1,
        symbol_name="other",
        symbol_kind="function",
        embedding=shared_vec,
    )
    db_session.add_all([chunk_target, chunk_other])
    await db_session.flush()

    results = await search_similar_code_chunks(
        session=db_session,
        repository_id=repo_target.id,
        query_embedding=shared_vec,
        limit=10,
    )

    assert len(results) == 1
    assert results[0][0].symbol_name == "target"
    assert results[0][0].repository_file_id == file_target.id


@pytest.mark.asyncio
async def test_search_similar_code_chunks_excludes_null_embeddings(
    db_session: AsyncSession,
) -> None:
    repository = Repository(
        name="Null Test Repo",
        url="https://github.com/example/null-repo.git",
        branch="main",
    )
    db_session.add(repository)
    await db_session.flush()

    repository_file = RepositoryFile(
        repository_id=repository.id,
        path="src/service.py",
        content_hash="h3",
        size_bytes=100,
        language="python",
    )
    db_session.add(repository_file)
    await db_session.flush()

    vec = [0.2] * 1024
    chunk_with_emb = CodeChunkRecord(
        repository_file_id=repository_file.id,
        file_path="src/service.py",
        language="python",
        content="def embedded(): pass",
        start_byte=0,
        end_byte=20,
        start_line=1,
        end_line=1,
        symbol_name="embedded",
        symbol_kind="function",
        embedding=vec,
    )
    chunk_without_emb = CodeChunkRecord(
        repository_file_id=repository_file.id,
        file_path="src/service.py",
        language="python",
        content="def unembedded(): pass",
        start_byte=21,
        end_byte=43,
        start_line=2,
        end_line=2,
        symbol_name="unembedded",
        symbol_kind="function",
        embedding=None,
    )
    db_session.add_all([chunk_with_emb, chunk_without_emb])
    await db_session.flush()

    results = await search_similar_code_chunks(
        session=db_session,
        repository_id=repository.id,
        query_embedding=vec,
        limit=10,
    )

    assert len(results) == 1
    assert results[0][0].symbol_name == "embedded"


@pytest.mark.asyncio
async def test_search_similar_code_chunks_respects_limit(
    db_session: AsyncSession,
) -> None:
    repository = Repository(
        name="Limit Repo",
        url="https://github.com/example/limit-repo.git",
        branch="main",
    )
    db_session.add(repository)
    await db_session.flush()

    repository_file = RepositoryFile(
        repository_id=repository.id,
        path="src/items.py",
        content_hash="h4",
        size_bytes=100,
        language="python",
    )
    db_session.add(repository_file)
    await db_session.flush()

    chunks = [
        CodeChunkRecord(
            repository_file_id=repository_file.id,
            file_path="src/items.py",
            language="python",
            content=f"def item_{i}(): pass",
            start_byte=i * 20,
            end_byte=(i + 1) * 20,
            start_line=i + 1,
            end_line=i + 1,
            symbol_name=f"item_{i}",
            symbol_kind="function",
            embedding=[float(i) / 10.0] * 1024,
        )
        for i in range(5)
    ]
    db_session.add_all(chunks)
    await db_session.flush()

    results = await search_similar_code_chunks(
        session=db_session,
        repository_id=repository.id,
        query_embedding=[0.0] * 1024,
        limit=2,
    )

    assert len(results) == 2


@pytest.mark.asyncio
async def test_search_similar_code_chunks_searches_across_multiple_files(
    db_session: AsyncSession,
) -> None:
    repository = Repository(
        name="Multi File Repo",
        url="https://github.com/example/multifile.git",
        branch="main",
    )
    db_session.add(repository)
    await db_session.flush()

    file_a = RepositoryFile(
        repository_id=repository.id,
        path="src/file_a.py",
        content_hash="ha",
        size_bytes=100,
        language="python",
    )
    file_b = RepositoryFile(
        repository_id=repository.id,
        path="src/file_b.py",
        content_hash="hb",
        size_bytes=100,
        language="python",
    )
    db_session.add_all([file_a, file_b])
    await db_session.flush()

    vec = [0.3] * 1024
    chunk_a = CodeChunkRecord(
        repository_file_id=file_a.id,
        file_path="src/file_a.py",
        language="python",
        content="def fn_a(): pass",
        start_byte=0,
        end_byte=16,
        start_line=1,
        end_line=1,
        symbol_name="fn_a",
        symbol_kind="function",
        embedding=vec,
    )
    chunk_b = CodeChunkRecord(
        repository_file_id=file_b.id,
        file_path="src/file_b.py",
        language="python",
        content="def fn_b(): pass",
        start_byte=0,
        end_byte=16,
        start_line=1,
        end_line=1,
        symbol_name="fn_b",
        symbol_kind="function",
        embedding=vec,
    )
    db_session.add_all([chunk_a, chunk_b])
    await db_session.flush()

    results = await search_similar_code_chunks(
        session=db_session,
        repository_id=repository.id,
        query_embedding=vec,
        limit=10,
    )

    assert len(results) == 2
    paths = {record.file_path for record, _ in results}
    assert paths == {"src/file_a.py", "src/file_b.py"}


@pytest.mark.asyncio
async def test_search_similar_code_chunks_returns_empty_when_no_matches(
    db_session: AsyncSession,
) -> None:
    repository = Repository(
        name="Empty Repo",
        url="https://github.com/example/empty-repo.git",
        branch="main",
    )
    db_session.add(repository)
    await db_session.flush()

    results = await search_similar_code_chunks(
        session=db_session,
        repository_id=repository.id,
        query_embedding=[0.5] * 1024,
        limit=10,
    )

    assert results == []


@pytest.mark.asyncio
async def test_get_repository_code_chunks_by_ids_empty_returns_empty() -> None:
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from app.database.repositories import get_repository_code_chunks_by_ids

    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    result = await get_repository_code_chunks_by_ids(session, repo_id, [])
    assert result == []
    session.execute.assert_not_called()
