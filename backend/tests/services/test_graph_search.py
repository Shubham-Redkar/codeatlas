from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import CodeChunkRecord, Repository, RepositoryFile, Symbol
from app.graph import SymbolEdge, build_symbol_graph
from app.services.graph_search import GraphSearchResult, search_related_code_chunks


def make_symbol(
    symbol_id: UUID,
    file_id: UUID,
    name: str,
    kind: str = "function",
    start_byte: int = 0,
    end_byte: int = 100,
    parent_name: str | None = None,
) -> Symbol:
    sym = Symbol(
        id=symbol_id,
        repository_file_id=file_id,
        name=name,
        kind=kind,
        start_byte=start_byte,
        end_byte=end_byte,
        start_line=1,
        end_line=10,
        parent_name=parent_name,
    )
    return sym


def make_chunk_record(
    chunk_id: UUID,
    file_id: UUID,
    file_path: str = "src/main.py",
    symbol_name: str = "func",
    symbol_kind: str = "function",
    start_byte: int = 0,
    end_byte: int = 100,
    parent_name: str | None = None,
) -> CodeChunkRecord:
    chunk = CodeChunkRecord(
        id=chunk_id,
        repository_file_id=file_id,
        file_path=file_path,
        language="python",
        content="def func(): pass",
        start_byte=start_byte,
        end_byte=end_byte,
        start_line=1,
        end_line=10,
        symbol_name=symbol_name,
        symbol_kind=symbol_kind,
        parent_name=parent_name,
    )
    return chunk


# --------------------------------------------------------------------------
# Input Validation Unit Tests
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_related_code_chunks_requires_at_least_one_seed() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    with pytest.raises(ValueError, match="At least one of seed_chunk_ids or seed_symbol_ids"):
        await search_related_code_chunks(session, repo_id)

    with pytest.raises(ValueError, match="At least one of seed_chunk_ids or seed_symbol_ids"):
        await search_related_code_chunks(session, repo_id, seed_chunk_ids=[], seed_symbol_ids=[])


@pytest.mark.asyncio
async def test_search_related_code_chunks_invalid_depth_raises() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    seed_id = uuid4()

    with pytest.raises(ValueError, match="max_depth must be an integer between 1 and 3"):
        await search_related_code_chunks(session, repo_id, seed_symbol_ids=[seed_id], max_depth=0)

    with pytest.raises(ValueError, match="max_depth must be an integer between 1 and 3"):
        await search_related_code_chunks(session, repo_id, seed_symbol_ids=[seed_id], max_depth=4)


@pytest.mark.asyncio
async def test_search_related_code_chunks_invalid_limit_raises() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    seed_id = uuid4()

    with pytest.raises(ValueError, match="limit must be an integer between 1 and 100"):
        await search_related_code_chunks(session, repo_id, seed_symbol_ids=[seed_id], limit=0)

    with pytest.raises(ValueError, match="limit must be an integer between 1 and 100"):
        await search_related_code_chunks(session, repo_id, seed_symbol_ids=[seed_id], limit=101)


@pytest.mark.asyncio
async def test_search_related_code_chunks_invalid_direction_raises() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    seed_id = uuid4()

    with pytest.raises(ValueError, match="direction must be one of"):
        await search_related_code_chunks(
            session,
            repo_id,
            seed_symbol_ids=[seed_id],
            direction="invalid",  # type: ignore[arg-type]
        )


# --------------------------------------------------------------------------
# Scoping & Repository Isolation Unit Tests
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_unknown_or_cross_repo_seed_chunk_ids_raise_value_error() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    unknown_chunk_id = uuid4()

    with (
        patch("app.services.graph_search.get_repository_symbols", return_value=[]),
        patch("app.services.graph_search.get_repository_code_chunks", return_value=[]),
        pytest.raises(ValueError, match="Seed chunk IDs not found in repository"),
    ):
        await search_related_code_chunks(session, repo_id, seed_chunk_ids=[unknown_chunk_id])


@pytest.mark.asyncio
async def test_unknown_or_cross_repo_seed_symbol_ids_raise_value_error() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    unknown_symbol_id = uuid4()

    with (
        patch("app.services.graph_search.get_repository_symbols", return_value=[]),
        patch("app.services.graph_search.get_repository_code_chunks", return_value=[]),
        pytest.raises(ValueError, match="Seed symbol IDs not found in repository"),
    ):
        await search_related_code_chunks(session, repo_id, seed_symbol_ids=[unknown_symbol_id])


@pytest.mark.asyncio
async def test_empty_graph_returns_empty_result() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    file_id = uuid4()
    sym_id = uuid4()
    chunk_id = uuid4()

    sym = make_symbol(sym_id, file_id, "func_a", "function", 0, 50)
    chunk = make_chunk_record(chunk_id, file_id, symbol_name="func_a", start_byte=0, end_byte=50)

    empty_graph = build_symbol_graph([])

    with (
        patch("app.services.graph_search.get_repository_symbols", return_value=[sym]),
        patch("app.services.graph_search.get_repository_code_chunks", return_value=[chunk]),
        patch("app.services.graph_search.get_repository_symbol_graph", return_value=empty_graph),
    ):
        results = await search_related_code_chunks(session, repo_id, seed_chunk_ids=[chunk_id])
        assert results == []


# --------------------------------------------------------------------------
# Retrieval, Mapping & Deduplication Unit Tests
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_seed_chunk_resolves_to_symbol_and_returns_related_chunk() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    file_id = uuid4()

    sym_a_id = uuid4()
    sym_b_id = uuid4()
    chunk_a_id = uuid4()
    chunk_b_id = uuid4()

    sym_a = make_symbol(sym_a_id, file_id, "caller_func", start_byte=0, end_byte=50)
    sym_b = make_symbol(sym_b_id, file_id, "callee_func", start_byte=60, end_byte=110)

    chunk_a = make_chunk_record(
        chunk_a_id, file_id, symbol_name="caller_func", start_byte=0, end_byte=50
    )
    chunk_b = make_chunk_record(
        chunk_b_id, file_id, symbol_name="callee_func", start_byte=60, end_byte=110
    )

    graph = build_symbol_graph([SymbolEdge(sym_a_id, sym_b_id, "calls")])

    with (
        patch("app.services.graph_search.get_repository_symbols", return_value=[sym_a, sym_b]),
        patch(
            "app.services.graph_search.get_repository_code_chunks", return_value=[chunk_a, chunk_b]
        ),
        patch("app.services.graph_search.get_repository_symbol_graph", return_value=graph),
    ):
        results = await search_related_code_chunks(
            session, repo_id, seed_chunk_ids=[chunk_a_id], direction="outgoing"
        )

        assert len(results) == 1
        res = results[0]
        assert isinstance(res, GraphSearchResult)
        assert res.chunk.id == chunk_b_id
        assert res.symbol_id == sym_b_id
        assert res.seed_symbol_id == sym_a_id
        assert res.depth == 1
        assert res.direction == "outgoing"
        assert res.relationship_kind == "calls"


@pytest.mark.asyncio
async def test_seed_symbol_works_without_seed_chunk() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    file_id = uuid4()

    sym_a_id = uuid4()
    sym_b_id = uuid4()
    chunk_b_id = uuid4()

    sym_a = make_symbol(sym_a_id, file_id, "caller_func", start_byte=0, end_byte=50)
    sym_b = make_symbol(sym_b_id, file_id, "callee_func", start_byte=60, end_byte=110)
    chunk_b = make_chunk_record(
        chunk_b_id, file_id, symbol_name="callee_func", start_byte=60, end_byte=110
    )

    graph = build_symbol_graph([SymbolEdge(sym_a_id, sym_b_id, "calls")])

    with (
        patch("app.services.graph_search.get_repository_symbols", return_value=[sym_a, sym_b]),
        patch("app.services.graph_search.get_repository_code_chunks", return_value=[chunk_b]),
        patch("app.services.graph_search.get_repository_symbol_graph", return_value=graph),
    ):
        results = await search_related_code_chunks(
            session, repo_id, seed_symbol_ids=[sym_a_id], direction="outgoing"
        )

        assert len(results) == 1
        assert results[0].chunk.id == chunk_b_id


@pytest.mark.asyncio
async def test_both_seed_types_combined_and_deduplicated() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    file_id = uuid4()

    sym_a_id = uuid4()
    sym_b_id = uuid4()
    chunk_a_id = uuid4()
    chunk_b_id = uuid4()

    sym_a = make_symbol(sym_a_id, file_id, "func_a", start_byte=0, end_byte=50)
    sym_b = make_symbol(sym_b_id, file_id, "func_b", start_byte=60, end_byte=110)

    chunk_a = make_chunk_record(
        chunk_a_id, file_id, symbol_name="func_a", start_byte=0, end_byte=50
    )
    chunk_b = make_chunk_record(
        chunk_b_id, file_id, symbol_name="func_b", start_byte=60, end_byte=110
    )

    graph = build_symbol_graph([SymbolEdge(sym_a_id, sym_b_id, "calls")])

    with (
        patch("app.services.graph_search.get_repository_symbols", return_value=[sym_a, sym_b]),
        patch(
            "app.services.graph_search.get_repository_code_chunks", return_value=[chunk_a, chunk_b]
        ),
        patch("app.services.graph_search.get_repository_symbol_graph", return_value=graph),
    ):
        # Passing chunk_a (maps to sym_a) AND sym_a directly
        results = await search_related_code_chunks(
            session, repo_id, seed_chunk_ids=[chunk_a_id], seed_symbol_ids=[sym_a_id]
        )

        assert len(results) == 1
        assert results[0].chunk.id == chunk_b_id


@pytest.mark.asyncio
async def test_class_to_method_fallback_mapping() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    file_id = uuid4()

    sym_caller_id = uuid4()
    sym_class_id = uuid4()
    chunk_caller_id = uuid4()
    chunk_method_id = uuid4()

    sym_caller = make_symbol(sym_caller_id, file_id, "run", start_byte=0, end_byte=50)
    # Class symbol (bytes 60 to 200) without its own chunk
    sym_class = make_symbol(
        sym_class_id, file_id, "Calculator", kind="class", start_byte=60, end_byte=200
    )

    chunk_caller = make_chunk_record(
        chunk_caller_id, file_id, symbol_name="run", start_byte=0, end_byte=50
    )
    # Method chunk inside Calculator
    chunk_method = make_chunk_record(
        chunk_method_id,
        file_id,
        symbol_name="add",
        symbol_kind="function",
        parent_name="Calculator",
        start_byte=100,
        end_byte=150,
    )

    graph = build_symbol_graph([SymbolEdge(sym_caller_id, sym_class_id, "calls")])

    with (
        patch(
            "app.services.graph_search.get_repository_symbols", return_value=[sym_caller, sym_class]
        ),
        patch(
            "app.services.graph_search.get_repository_code_chunks",
            return_value=[chunk_caller, chunk_method],
        ),
        patch("app.services.graph_search.get_repository_symbol_graph", return_value=graph),
    ):
        results = await search_related_code_chunks(
            session, repo_id, seed_chunk_ids=[chunk_caller_id]
        )

        assert len(results) == 1
        assert results[0].chunk.id == chunk_method_id
        assert results[0].symbol_id == sym_class_id


@pytest.mark.asyncio
async def test_nested_function_to_enclosing_chunk_fallback_mapping() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    file_id = uuid4()

    sym_caller_id = uuid4()
    sym_nested_id = uuid4()
    chunk_caller_id = uuid4()
    chunk_enclosing_id = uuid4()

    sym_caller = make_symbol(sym_caller_id, file_id, "trigger", start_byte=0, end_byte=50)
    # Nested function symbol inside bytes 100 to 200
    sym_nested = make_symbol(
        sym_nested_id, file_id, "inner_helper", kind="function", start_byte=120, end_byte=160
    )

    chunk_caller = make_chunk_record(
        chunk_caller_id, file_id, symbol_name="trigger", start_byte=0, end_byte=50
    )
    # Enclosing chunk spanning 100 to 200
    chunk_enclosing = make_chunk_record(
        chunk_enclosing_id,
        file_id,
        symbol_name="outer_func",
        symbol_kind="function",
        start_byte=100,
        end_byte=200,
    )

    graph = build_symbol_graph([SymbolEdge(sym_caller_id, sym_nested_id, "calls")])

    with (
        patch(
            "app.services.graph_search.get_repository_symbols",
            return_value=[sym_caller, sym_nested],
        ),
        patch(
            "app.services.graph_search.get_repository_code_chunks",
            return_value=[chunk_caller, chunk_enclosing],
        ),
        patch("app.services.graph_search.get_repository_symbol_graph", return_value=graph),
    ):
        results = await search_related_code_chunks(
            session, repo_id, seed_chunk_ids=[chunk_caller_id]
        )

        assert len(results) == 1
        assert results[0].chunk.id == chunk_enclosing_id
        assert results[0].symbol_id == sym_nested_id


@pytest.mark.asyncio
async def test_unmapped_symbols_handled_safely() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    file_id = uuid4()

    sym_a_id = uuid4()
    sym_unmapped_id = uuid4()
    chunk_a_id = uuid4()

    sym_a = make_symbol(sym_a_id, file_id, "func_a", start_byte=0, end_byte=50)
    # Reached symbol has no corresponding chunk
    sym_unmapped = make_symbol(
        sym_unmapped_id, file_id, "external_func", start_byte=200, end_byte=250
    )

    chunk_a = make_chunk_record(
        chunk_a_id, file_id, symbol_name="func_a", start_byte=0, end_byte=50
    )

    graph = build_symbol_graph([SymbolEdge(sym_a_id, sym_unmapped_id, "calls")])

    with (
        patch(
            "app.services.graph_search.get_repository_symbols", return_value=[sym_a, sym_unmapped]
        ),
        patch("app.services.graph_search.get_repository_code_chunks", return_value=[chunk_a]),
        patch("app.services.graph_search.get_repository_symbol_graph", return_value=graph),
    ):
        results = await search_related_code_chunks(session, repo_id, seed_chunk_ids=[chunk_a_id])
        assert results == []


@pytest.mark.asyncio
async def test_multiple_paths_to_same_chunk_deduplicated_retains_shortest_depth() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    file_id = uuid4()

    sym_seed_id = uuid4()
    sym_target_id = uuid4()
    sym_intermediate_id = uuid4()

    chunk_seed_id = uuid4()
    chunk_target_id = uuid4()
    chunk_intermediate_id = uuid4()

    sym_seed = make_symbol(sym_seed_id, file_id, "seed", start_byte=0, end_byte=50)
    sym_target = make_symbol(sym_target_id, file_id, "target", start_byte=60, end_byte=110)
    sym_intermediate = make_symbol(
        sym_intermediate_id, file_id, "intermediate", start_byte=120, end_byte=170
    )

    chunk_seed = make_chunk_record(
        chunk_seed_id, file_id, symbol_name="seed", start_byte=0, end_byte=50
    )
    chunk_target = make_chunk_record(
        chunk_target_id, file_id, symbol_name="target", start_byte=60, end_byte=110
    )
    chunk_intermediate = make_chunk_record(
        chunk_intermediate_id, file_id, symbol_name="intermediate", start_byte=120, end_byte=170
    )

    # Path 1: seed -> target (depth 1)
    # Path 2: seed -> intermediate -> target (depth 2)
    graph = build_symbol_graph(
        [
            SymbolEdge(sym_seed_id, sym_target_id, "calls"),
            SymbolEdge(sym_seed_id, sym_intermediate_id, "calls"),
            SymbolEdge(sym_intermediate_id, sym_target_id, "calls"),
        ]
    )

    with (
        patch(
            "app.services.graph_search.get_repository_symbols",
            return_value=[sym_seed, sym_target, sym_intermediate],
        ),
        patch(
            "app.services.graph_search.get_repository_code_chunks",
            return_value=[chunk_seed, chunk_target, chunk_intermediate],
        ),
        patch("app.services.graph_search.get_repository_symbol_graph", return_value=graph),
    ):
        results = await search_related_code_chunks(
            session, repo_id, seed_chunk_ids=[chunk_seed_id], max_depth=2
        )

        target_results = [r for r in results if r.chunk.id == chunk_target_id]
        assert len(target_results) == 1
        assert target_results[0].depth == 1


@pytest.mark.asyncio
async def test_seed_chunk_not_returned_as_own_result() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    file_id = uuid4()

    sym_a_id = uuid4()
    sym_b_id = uuid4()
    chunk_a_id = uuid4()
    chunk_b_id = uuid4()

    sym_a = make_symbol(sym_a_id, file_id, "func_a", start_byte=0, end_byte=50)
    sym_b = make_symbol(sym_b_id, file_id, "func_b", start_byte=60, end_byte=110)

    chunk_a = make_chunk_record(
        chunk_a_id, file_id, symbol_name="func_a", start_byte=0, end_byte=50
    )
    chunk_b = make_chunk_record(
        chunk_b_id, file_id, symbol_name="func_b", start_byte=60, end_byte=110
    )

    # Mutual calls: A calls B, B calls A
    graph = build_symbol_graph(
        [
            SymbolEdge(sym_a_id, sym_b_id, "calls"),
            SymbolEdge(sym_b_id, sym_a_id, "calls"),
        ]
    )

    with (
        patch("app.services.graph_search.get_repository_symbols", return_value=[sym_a, sym_b]),
        patch(
            "app.services.graph_search.get_repository_code_chunks", return_value=[chunk_a, chunk_b]
        ),
        patch("app.services.graph_search.get_repository_symbol_graph", return_value=graph),
    ):
        results = await search_related_code_chunks(
            session, repo_id, seed_chunk_ids=[chunk_a_id], max_depth=2, direction="both"
        )

        # chunk_a must never appear in results
        returned_chunk_ids = {r.chunk.id for r in results}
        assert chunk_a_id not in returned_chunk_ids
        assert returned_chunk_ids == {chunk_b_id}


# --------------------------------------------------------------------------
# PostgreSQL Integration Test (Skipped gracefully if DB is offline)
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_related_code_chunks_postgres_integration(
    db_session: AsyncSession,
) -> None:
    repository = Repository(
        name="IntegrationRepo",
        url="https://github.com/example/integration.git",
        branch="main",
    )
    db_session.add(repository)
    await db_session.flush()

    repo_file = RepositoryFile(
        repository_id=repository.id,
        path="src/service.py",
        content_hash="test-hash",
        size_bytes=200,
        language="python",
    )
    db_session.add(repo_file)
    await db_session.flush()

    sym_caller = Symbol(
        repository_file_id=repo_file.id,
        name="caller_service",
        kind="function",
        start_byte=0,
        end_byte=50,
        start_line=1,
        end_line=5,
    )
    sym_callee = Symbol(
        repository_file_id=repo_file.id,
        name="callee_service",
        kind="function",
        start_byte=60,
        end_byte=120,
        start_line=7,
        end_line=12,
    )
    db_session.add_all([sym_caller, sym_callee])
    await db_session.flush()

    chunk_caller = CodeChunkRecord(
        repository_file_id=repo_file.id,
        file_path="src/service.py",
        language="python",
        content="def caller_service(): callee_service()",
        start_byte=0,
        end_byte=50,
        start_line=1,
        end_line=5,
        symbol_name="caller_service",
        symbol_kind="function",
    )
    chunk_callee = CodeChunkRecord(
        repository_file_id=repo_file.id,
        file_path="src/service.py",
        language="python",
        content="def callee_service(): pass",
        start_byte=60,
        end_byte=120,
        start_line=7,
        end_line=12,
        symbol_name="callee_service",
        symbol_kind="function",
    )
    db_session.add_all([chunk_caller, chunk_callee])
    await db_session.flush()

    from app.database.models import SymbolRelationship

    rel = SymbolRelationship(
        source_symbol_id=sym_caller.id,
        target_symbol_id=sym_callee.id,
        kind="calls",
        line=2,
    )
    db_session.add(rel)
    await db_session.flush()

    results = await search_related_code_chunks(
        session=db_session,
        repository_id=repository.id,
        seed_chunk_ids=[chunk_caller.id],
        direction="outgoing",
    )

    assert len(results) == 1
    assert results[0].chunk.id == chunk_callee.id
    assert results[0].depth == 1
    assert results[0].direction == "outgoing"
