from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import EmbeddingError
from app.database.models import CodeChunkRecord, Repository, RepositoryFile
from app.services.graph_search import GraphSearchResult
from app.services.hybrid_search import (
    compute_rrf_scores,
    hybrid_search,
)


@pytest.fixture(autouse=True)
def _mock_get_repository(
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
) -> None:
    if request.node.name == "test_hybrid_search_postgres_integration":
        return
    import sys

    monkeypatch.setattr(
        sys.modules["app.services.hybrid_search"],
        "get_repository",
        AsyncMock(return_value=None),
    )


def make_chunk_record(
    chunk_id: UUID,
    file_id: UUID,
    file_path: str = "src/main.py",
    symbol_name: str = "func",
    symbol_kind: str = "function",
    start_byte: int = 0,
    end_byte: int = 100,
    start_line: int = 1,
    end_line: int = 10,
    parent_name: str | None = None,
) -> CodeChunkRecord:
    return CodeChunkRecord(
        id=chunk_id,
        repository_file_id=file_id,
        file_path=file_path,
        language="python",
        content="def func(): pass",
        start_byte=start_byte,
        end_byte=end_byte,
        start_line=start_line,
        end_line=end_line,
        symbol_name=symbol_name,
        symbol_kind=symbol_kind,
        parent_name=parent_name,
    )


# ============================================================================
# 1. RRF and Ranking Tests
# ============================================================================


def test_rrf_scoring_vector_only() -> None:
    file_id = uuid4()
    chunk_a = make_chunk_record(uuid4(), file_id, file_path="src/a.py")
    chunk_b = make_chunk_record(uuid4(), file_id, file_path="src/b.py")

    vector_results = [(chunk_a, 0.1), (chunk_b, 0.4)]
    graph_results: list[GraphSearchResult] = []

    fused = compute_rrf_scores(vector_results, graph_results, rrf_k=60)

    assert len(fused) == 2
    # Rank 1: 1 / (60 + 1) = 1 / 61
    # Rank 2: 1 / (60 + 2) = 1 / 62
    assert fused[0].chunk.id == chunk_a.id
    assert pytest.approx(fused[0].score) == 1.0 / 61.0
    assert fused[0].vector_rank == 1
    assert fused[0].vector_distance == 0.1
    assert fused[0].graph_rank is None
    assert fused[0].graph_depth is None
    assert fused[0].graph_direction is None

    assert fused[1].chunk.id == chunk_b.id
    assert pytest.approx(fused[1].score) == 1.0 / 62.0
    assert fused[1].vector_rank == 2
    assert fused[1].vector_distance == 0.4
    assert fused[1].graph_rank is None


def test_rrf_scoring_graph_only() -> None:
    file_id = uuid4()
    chunk_g = make_chunk_record(uuid4(), file_id, file_path="src/g.py")
    sym_id = uuid4()
    seed_id = uuid4()

    vector_results: list[tuple[CodeChunkRecord, float]] = []
    graph_results = [
        GraphSearchResult(
            chunk=chunk_g,
            symbol_id=sym_id,
            seed_symbol_id=seed_id,
            depth=1,
            relationship_kind="calls",
            direction="outgoing",
        )
    ]

    fused = compute_rrf_scores(vector_results, graph_results, rrf_k=60)

    assert len(fused) == 1
    assert fused[0].chunk.id == chunk_g.id
    assert pytest.approx(fused[0].score) == 1.0 / 61.0
    assert fused[0].vector_rank is None
    assert fused[0].vector_distance is None
    assert fused[0].graph_rank == 1
    assert fused[0].graph_depth == 1
    assert fused[0].graph_direction == "outgoing"


def test_rrf_scoring_chunk_appearing_in_both() -> None:
    file_id = uuid4()
    chunk_both = make_chunk_record(uuid4(), file_id, file_path="src/both.py")
    chunk_vec_only = make_chunk_record(uuid4(), file_id, file_path="src/vec.py")

    vector_results = [(chunk_vec_only, 0.1), (chunk_both, 0.2)]  # ranks 1 and 2
    graph_results = [
        GraphSearchResult(
            chunk=chunk_both,
            symbol_id=uuid4(),
            seed_symbol_id=uuid4(),
            depth=1,
            relationship_kind="calls",
            direction="outgoing",
        )
    ]  # rank 1 in graph

    fused = compute_rrf_scores(vector_results, graph_results, rrf_k=60)

    # chunk_both: 1 / (60 + 2) + 1 / (60 + 1) = 1/62 + 1/61 ~= 0.016129 + 0.016393 ~= 0.032522
    # chunk_vec_only: 1 / (60 + 1) = 1/61 ~= 0.016393
    # chunk_both must be ranked first because its score is higher
    assert len(fused) == 2
    assert fused[0].chunk.id == chunk_both.id
    assert pytest.approx(fused[0].score) == (1.0 / 62.0) + (1.0 / 61.0)
    assert fused[0].vector_rank == 2
    assert fused[0].graph_rank == 1
    assert fused[0].vector_distance == 0.2
    assert fused[0].graph_depth == 1

    assert fused[1].chunk.id == chunk_vec_only.id
    assert pytest.approx(fused[1].score) == 1.0 / 61.0
    assert fused[1].vector_rank == 1
    assert fused[1].graph_rank is None


def test_rrf_tie_breaking_deterministic() -> None:
    file_id = uuid4()
    # Chunks with identical scores: one appearing in both modalities, one vector-only
    chunk_both = make_chunk_record(uuid4(), file_id, file_path="src/z.py", start_line=10)
    chunk_vec = make_chunk_record(uuid4(), file_id, file_path="src/a.py", start_line=1)

    # Let chunk_both be rank 30 in vector and rank 30 in graph, vs chunk_vec
    # Or simpler: both have equal RRF score by construct
    # E.g., chunk_a rank 1 in vec only (score 1/61), chunk_b rank 1 in graph only (score 1/61)
    # But chunk_a has vector_distance=0.1, chunk_b has vector_distance=None
    vector_results = [(chunk_vec, 0.1)]
    graph_results = [
        GraphSearchResult(
            chunk=chunk_both,
            symbol_id=uuid4(),
            seed_symbol_id=uuid4(),
            depth=1,
            relationship_kind="calls",
            direction="outgoing",
        )
    ]

    fused = compute_rrf_scores(vector_results, graph_results, rrf_k=60)
    assert len(fused) == 2
    assert fused[0].score == fused[1].score
    # Tie-breaking rule 3: lower vector distance when available (0.1 vs inf)
    assert fused[0].chunk.id == chunk_vec.id
    assert fused[1].chunk.id == chunk_both.id


# ============================================================================
# 2. Validation Tests
# ============================================================================


@pytest.mark.asyncio
async def test_hybrid_search_empty_query_raises() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    with pytest.raises(ValueError, match="query cannot be empty or whitespace-only"):
        await hybrid_search(session, repo_id, "")

    with pytest.raises(ValueError, match="query cannot be empty or whitespace-only"):
        await hybrid_search(session, repo_id, "   \n\t  ")

    session.execute.assert_not_called()


@pytest.mark.asyncio
async def test_hybrid_search_invalid_limit_raises() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    with pytest.raises(ValueError, match="limit must be an integer between 1 and 100"):
        await hybrid_search(session, repo_id, "query", limit=0)

    with pytest.raises(ValueError, match="limit must be an integer between 1 and 100"):
        await hybrid_search(session, repo_id, "query", limit=101)


@pytest.mark.asyncio
async def test_hybrid_search_invalid_vector_limit_raises() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    with pytest.raises(ValueError, match="vector_limit must be an integer between 1 and 100"):
        await hybrid_search(session, repo_id, "query", vector_limit=0)

    with pytest.raises(ValueError, match="vector_limit must be an integer between 1 and 100"):
        await hybrid_search(session, repo_id, "query", vector_limit=101)


@pytest.mark.asyncio
async def test_hybrid_search_invalid_graph_limit_raises() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    with pytest.raises(ValueError, match="graph_limit must be an integer between 1 and 100"):
        await hybrid_search(session, repo_id, "query", graph_limit=0)

    with pytest.raises(ValueError, match="graph_limit must be an integer between 1 and 100"):
        await hybrid_search(session, repo_id, "query", graph_limit=101)


@pytest.mark.asyncio
async def test_hybrid_search_invalid_graph_depth_raises() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    with pytest.raises(ValueError, match="graph_depth must be an integer between 1 and 3"):
        await hybrid_search(session, repo_id, "query", graph_depth=0)

    with pytest.raises(ValueError, match="graph_depth must be an integer between 1 and 3"):
        await hybrid_search(session, repo_id, "query", graph_depth=4)


@pytest.mark.asyncio
async def test_hybrid_search_invalid_rrf_k_raises() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    with pytest.raises(ValueError, match="rrf_k must be an integer between 1 and 1000"):
        await hybrid_search(session, repo_id, "query", rrf_k=0)

    with pytest.raises(ValueError, match="rrf_k must be an integer between 1 and 1000"):
        await hybrid_search(session, repo_id, "query", rrf_k=1001)


# ============================================================================
# 3. Orchestration Tests
# ============================================================================


@pytest.mark.asyncio
async def test_hybrid_search_orchestration_flow() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    file_id = uuid4()

    chunk_a = make_chunk_record(uuid4(), file_id, file_path="src/a.py")
    chunk_b = make_chunk_record(uuid4(), file_id, file_path="src/b.py")
    query_vec = [0.1] * 1024

    mock_embed = AsyncMock(return_value=[query_vec])
    mock_vector_search = AsyncMock(return_value=[(chunk_a, 0.15)])
    mock_graph_search = AsyncMock(
        return_value=[
            GraphSearchResult(
                chunk=chunk_b,
                symbol_id=uuid4(),
                seed_symbol_id=uuid4(),
                depth=1,
                relationship_kind="calls",
                direction="outgoing",
            )
        ]
    )

    with (
        patch("app.services.hybrid_search.embed_chunks", mock_embed),
        patch("app.services.hybrid_search.search_similar_code_chunks", mock_vector_search),
        patch("app.services.hybrid_search.search_related_code_chunks", mock_graph_search),
    ):
        results = await hybrid_search(
            session=session,
            repository_id=repo_id,
            query="find user",
            limit=5,
            vector_limit=15,
            graph_limit=12,
            graph_depth=2,
            rrf_k=60,
        )

        # 1. embed_chunks called with stripped query
        mock_embed.assert_awaited_once()
        assert mock_embed.call_args[0][0] == ["find user"]

        # 2. search_similar_code_chunks called with vector_limit
        mock_vector_search.assert_awaited_once_with(
            session=session,
            repository_id=repo_id,
            query_embedding=query_vec,
            limit=15,
        )

        # 3. search_related_code_chunks called with vector result chunk IDs
        mock_graph_search.assert_awaited_once_with(
            session=session,
            repository_id=repo_id,
            seed_chunk_ids=[chunk_a.id],
            max_depth=2,
            direction="both",
            limit=12,
        )

        assert len(results) == 2
        chunk_ids = {r.chunk.id for r in results}
        assert chunk_ids == {chunk_a.id, chunk_b.id}


@pytest.mark.asyncio
async def test_hybrid_search_empty_vector_results_skips_graph_search() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    query_vec = [0.1] * 1024

    mock_embed = AsyncMock(return_value=[query_vec])
    mock_vector_search = AsyncMock(return_value=[])
    mock_graph_search = AsyncMock()

    with (
        patch("app.services.hybrid_search.embed_chunks", mock_embed),
        patch("app.services.hybrid_search.search_similar_code_chunks", mock_vector_search),
        patch("app.services.hybrid_search.search_related_code_chunks", mock_graph_search),
    ):
        results = await hybrid_search(session, repo_id, "some query")

        assert results == []
        mock_embed.assert_awaited_once()
        mock_vector_search.assert_awaited_once()
        mock_graph_search.assert_not_called()


@pytest.mark.asyncio
async def test_hybrid_search_empty_graph_results_returns_vector_only() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    file_id = uuid4()
    chunk = make_chunk_record(uuid4(), file_id)

    mock_embed = AsyncMock(return_value=[[0.1] * 1024])
    mock_vector_search = AsyncMock(return_value=[(chunk, 0.2)])
    mock_graph_search = AsyncMock(return_value=[])

    with (
        patch("app.services.hybrid_search.embed_chunks", mock_embed),
        patch("app.services.hybrid_search.search_similar_code_chunks", mock_vector_search),
        patch("app.services.hybrid_search.search_related_code_chunks", mock_graph_search),
    ):
        results = await hybrid_search(session, repo_id, "query")

        assert len(results) == 1
        assert results[0].chunk.id == chunk.id
        assert results[0].vector_rank == 1
        assert results[0].graph_rank is None
        assert pytest.approx(results[0].score) == 1.0 / 61.0


@pytest.mark.asyncio
async def test_hybrid_search_propagates_embedding_error() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    mock_embed = AsyncMock(side_effect=EmbeddingError("Ollama failed"))

    with (
        patch("app.services.hybrid_search.embed_chunks", mock_embed),
        patch("app.services.hybrid_search.search_similar_code_chunks") as mock_vec,
    ):
        with pytest.raises(EmbeddingError, match="Ollama failed"):
            await hybrid_search(session, repo_id, "query")

        mock_vec.assert_not_called()


@pytest.mark.asyncio
async def test_hybrid_search_propagates_graph_search_error() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    file_id = uuid4()
    chunk = make_chunk_record(uuid4(), file_id)

    mock_embed = AsyncMock(return_value=[[0.1] * 1024])
    mock_vector_search = AsyncMock(return_value=[(chunk, 0.2)])
    mock_graph_search = AsyncMock(side_effect=RuntimeError("Graph engine crashed"))

    with (
        patch("app.services.hybrid_search.embed_chunks", mock_embed),
        patch("app.services.hybrid_search.search_similar_code_chunks", mock_vector_search),
        patch("app.services.hybrid_search.search_related_code_chunks", mock_graph_search),
        pytest.raises(RuntimeError, match="Graph engine crashed"),
    ):
        await hybrid_search(session, repo_id, "query")


@pytest.mark.asyncio
async def test_hybrid_search_custom_settings_used() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    custom_settings = Settings(
        app_name="CustomCodeAtlas",
        environment="testing",
        log_level="DEBUG",
        database_url="postgresql+asyncpg://localhost/codeatlas",
        ollama_base_url="http://custom:11434",
        ollama_embedding_model="custom-model",
        ollama_llm_model="custom-llm-model",
    )

    mock_embed = AsyncMock(return_value=[[0.1] * 1024])
    mock_vector_search = AsyncMock(return_value=[])

    with (
        patch("app.services.hybrid_search.embed_chunks", mock_embed),
        patch("app.services.hybrid_search.search_similar_code_chunks", mock_vector_search),
    ):
        await hybrid_search(session, repo_id, "query", settings=custom_settings)

        assert mock_embed.call_args[0][1] == custom_settings


# ============================================================================
# 4. PostgreSQL Integration Test
# ============================================================================


@pytest.mark.asyncio
async def test_hybrid_search_postgres_integration(
    db_session: AsyncSession,
) -> None:
    repository = Repository(
        name="HybridRepo",
        url="https://github.com/example/hybrid.git",
        branch="main",
        embedding_model="qwen3-embedding:0.6b",
    )
    db_session.add(repository)
    await db_session.flush()

    repo_file = RepositoryFile(
        repository_id=repository.id,
        path="src/math.py",
        content_hash="math-hash",
        size_bytes=200,
        language="python",
    )
    db_session.add(repo_file)
    await db_session.flush()

    # Create chunk with 1024-d embedding
    embedding_vec = [0.0] * 1024
    embedding_vec[0] = 1.0  # Unit vector along dimension 0

    chunk = CodeChunkRecord(
        repository_file_id=repo_file.id,
        file_path="src/math.py",
        language="python",
        content="def calculate(): pass",
        start_byte=0,
        end_byte=30,
        start_line=1,
        end_line=3,
        symbol_name="calculate",
        symbol_kind="function",
        embedding=embedding_vec,
    )
    db_session.add(chunk)
    await db_session.flush()

    # Mock embed_chunks so integration test doesn't depend on external Ollama service
    with patch(
        "app.services.hybrid_search.embed_chunks",
        new_callable=AsyncMock,
        return_value=[embedding_vec],
    ):
        results = await hybrid_search(
            session=db_session,
            repository_id=repository.id,
            query="calculate math",
            limit=5,
        )

        assert len(results) == 1
        assert results[0].chunk.id == chunk.id
        assert results[0].vector_rank == 1
        assert results[0].vector_distance is not None
        assert pytest.approx(results[0].vector_distance, abs=1e-5) == 0.0


@pytest.mark.asyncio
async def test_hybrid_search_rerank_toggle() -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    file_id = uuid4()

    # chunk_a has higher vector similarity (rank 1 in RRF) but generic name
    # chunk_b has lower vector similarity (rank 2 in RRF) but exact symbol name match "find_user"
    chunk_a = make_chunk_record(uuid4(), file_id, file_path="src/a.py", symbol_name="generic_fn")
    chunk_b = make_chunk_record(uuid4(), file_id, file_path="src/b.py", symbol_name="find_user")

    mock_embed = AsyncMock(return_value=[[0.1] * 1024])
    mock_vector_search = AsyncMock(return_value=[(chunk_a, 0.1), (chunk_b, 0.2)])
    mock_graph_search = AsyncMock(return_value=[])

    with (
        patch("app.services.hybrid_search.embed_chunks", mock_embed),
        patch("app.services.hybrid_search.search_similar_code_chunks", mock_vector_search),
        patch("app.services.hybrid_search.search_related_code_chunks", mock_graph_search),
    ):
        # 1. With rerank=False: chunk_a is first because RRF score is higher (rank 1 vs rank 2)
        results_no_rerank = await hybrid_search(
            session=session,
            repository_id=repo_id,
            query="find_user",
            rerank=False,
        )
        assert results_no_rerank[0].chunk.id == chunk_a.id
        assert results_no_rerank[1].chunk.id == chunk_b.id

        # 2. With rerank=True: chunk_b gets boosted above chunk_a because of exact symbol match
        results_reranked = await hybrid_search(
            session=session,
            repository_id=repo_id,
            query="find_user",
            rerank=True,
        )
        assert results_reranked[0].chunk.id == chunk_b.id
        assert results_reranked[1].chunk.id == chunk_a.id
