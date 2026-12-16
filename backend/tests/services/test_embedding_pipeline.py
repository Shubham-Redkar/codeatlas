from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import (
    EmbeddingConnectionError,
    EmbeddingResponseError,
    EmbeddingTimeoutError,
)
from app.database.models import CodeChunkRecord, Repository, RepositoryFile
from app.retrieval.embedding import embed_chunks
from app.services.graph_search import GraphSearchResult
from app.services.hybrid_search import hybrid_search
from app.services.indexing import index_repository


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        app_name="CodeAtlas Pipeline Test",
        environment="testing",
        log_level="INFO",
        database_url="postgresql+asyncpg://user:pass@localhost:5432/test",
        ollama_base_url="http://localhost:11434",
        ollama_embedding_model="qwen3-embedding:0.6b",
        ollama_llm_model="qwen2.5-coder:7b",
    )


# ============================================================================
# 1. Embedding Service Tests: Batching, Dimensions, Retries & Validation
# ============================================================================


@pytest.mark.asyncio
async def test_embed_chunks_empty_returns_empty_without_http(test_settings: Settings) -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    result = await embed_chunks([], test_settings, http_client=client)
    assert result == []
    assert client.post.call_count == 0


@pytest.mark.asyncio
async def test_embed_chunks_batch_splitting_and_ordering(test_settings: Settings) -> None:
    # 70 total items with batch_size=32 should result in 3 requests (32, 32, 6)
    num_items = 70
    contents = [f"def func_{i}(): return {i}" for i in range(num_items)]

    client = AsyncMock(spec=httpx.AsyncClient)

    def side_effect(url, json=None):
        assert json is not None
        batch_input = json["input"]
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 200
        mock_resp.raise_for_status = MagicMock()
        # Generate distinctive vectors based on the input string to verify ordering
        mock_resp.json.return_value = {
            "embeddings": [[float(int(s.split("_")[1].split("()")[0]))] * 1024 for s in batch_input]
        }
        return mock_resp

    client.post = AsyncMock(side_effect=side_effect)

    vectors = await embed_chunks(
        contents=contents,
        settings=test_settings,
        http_client=client,
        batch_size=32,
    )

    assert len(vectors) == 70
    assert client.post.call_count == 3

    # Check batch sizes in calls
    call_1_input = client.post.call_args_list[0][1]["json"]["input"]
    call_2_input = client.post.call_args_list[1][1]["json"]["input"]
    call_3_input = client.post.call_args_list[2][1]["json"]["input"]

    assert len(call_1_input) == 32
    assert len(call_2_input) == 32
    assert len(call_3_input) == 6

    # Verify original ordering is strictly preserved
    for i in range(num_items):
        assert vectors[i][0] == float(i)
        assert len(vectors[i]) == 1024


@pytest.mark.asyncio
async def test_embed_chunks_incorrect_dimensions_raises(test_settings: Settings) -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = MagicMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.raise_for_status = MagicMock()
    # 768 dimensions instead of 1024
    mock_resp.json.return_value = {"embeddings": [[0.1] * 768]}
    client.post = AsyncMock(return_value=mock_resp)

    with pytest.raises(EmbeddingResponseError, match="Expected 1024 dimensions"):
        await embed_chunks(["def foo(): pass"], test_settings, http_client=client)


@pytest.mark.asyncio
async def test_embed_chunks_non_finite_values_raises(test_settings: Settings) -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = MagicMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.raise_for_status = MagicMock()
    invalid_vector = [0.1] * 1023 + [float("nan")]
    mock_resp.json.return_value = {"embeddings": [invalid_vector]}
    client.post = AsyncMock(return_value=mock_resp)

    with pytest.raises(EmbeddingResponseError, match="non-finite or non-numeric"):
        await embed_chunks(["def foo(): pass"], test_settings, http_client=client)


@pytest.mark.asyncio
async def test_embed_chunks_inf_values_raises(test_settings: Settings) -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = MagicMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.raise_for_status = MagicMock()
    invalid_vector = [0.1] * 1023 + [float("inf")]
    mock_resp.json.return_value = {"embeddings": [invalid_vector]}
    client.post = AsyncMock(return_value=mock_resp)

    with pytest.raises(EmbeddingResponseError, match="non-finite or non-numeric"):
        await embed_chunks(["def foo(): pass"], test_settings, http_client=client)


@pytest.mark.asyncio
async def test_embed_chunks_retry_on_transient_failure_succeeds(test_settings: Settings) -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    mock_ok = MagicMock(spec=httpx.Response)
    mock_ok.status_code = 200
    mock_ok.raise_for_status = MagicMock()
    mock_ok.json.return_value = {"embeddings": [[0.5] * 1024]}

    # Fail first with ConnectTimeout, then succeed
    client.post = AsyncMock(side_effect=[httpx.ConnectTimeout("Network blip"), mock_ok])

    with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        vectors = await embed_chunks(["content"], test_settings, http_client=client)
        assert len(vectors) == 1
        assert client.post.call_count == 2
        mock_sleep.assert_awaited_once()


@pytest.mark.asyncio
async def test_embed_chunks_timeout_exhausts_retries_raises(test_settings: Settings) -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    client.post = AsyncMock(side_effect=httpx.ReadTimeout("Timeout"))

    with patch("asyncio.sleep", new_callable=AsyncMock):
        with pytest.raises(EmbeddingTimeoutError):
            await embed_chunks(["content"], test_settings, http_client=client)
        assert client.post.call_count == 3  # Initial + 2 retries


@pytest.mark.asyncio
async def test_embed_chunks_404_model_not_found_does_not_retry(test_settings: Settings) -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    mock_404 = MagicMock(spec=httpx.Response)
    mock_404.status_code = 404
    mock_404.text = "model not found"
    mock_404.raise_for_status.side_effect = httpx.HTTPStatusError(
        message="404", request=MagicMock(), response=mock_404
    )
    client.post = AsyncMock(return_value=mock_404)

    with pytest.raises(EmbeddingResponseError, match="HTTP 404"):
        await embed_chunks(["content"], test_settings, http_client=client)
    assert client.post.call_count == 1  # 404 should never retry


# ============================================================================
# 2. Ingestion & Staged Pipeline Integration Tests
# ============================================================================


def make_mock_chunk(chunk_id: UUID, repo_id: UUID, path: str, content: str) -> CodeChunkRecord:
    file_id = uuid4()
    mock_file = MagicMock(spec=RepositoryFile)
    mock_file.id = file_id
    mock_file.repository_id = repo_id
    mock_file.path = path

    chunk = MagicMock(spec=CodeChunkRecord)
    chunk.id = chunk_id
    chunk.repository_file_id = file_id
    chunk.file_path = path
    chunk.start_byte = 0
    chunk.content = content
    chunk.embedding = None
    chunk.repository_file = mock_file
    return chunk


@contextmanager
def _phase_a_context():
    """Context manager setting up Phase A structural-indexing mocks."""
    with (
        patch("app.services.indexing.discover_files", return_value=[]),
        patch("app.services.indexing.filter_files", return_value=[]),
        patch("app.services.indexing.build_current_file_state", return_value={}),
        patch("app.services.indexing.get_indexed_files", return_value=[]),
        patch("app.services.indexing.compare_files", return_value=[]),
        patch("app.services.indexing.build_python_dependency_graph"),
        patch("app.services.indexing.get_repository_symbols", return_value=[]),
        patch("app.services.indexing.replace_file_dependencies"),
    ):
        yield


@pytest.mark.asyncio
async def test_staged_pipeline_embedding_generation_populates_vectors(
    test_settings: Settings,
) -> None:
    """Phase B fetches pages via keyset pagination and updates embeddings."""
    repo_id = uuid4()
    repo = Repository(
        id=repo_id,
        name="test-repo",
        url="https://github.com/owner/test-repo",
        branch="main",
        commit_sha="c9d286c72c5bbde1cf8f14f33956e5f676dc8bc2",
        embedding_model=None,
    )

    chunk_1 = make_mock_chunk(uuid4(), repo_id, "main.py", "def a(): pass")
    chunk_2 = make_mock_chunk(uuid4(), repo_id, "main.py", "def b(): pass")
    page_1 = [chunk_1, chunk_2]

    session = AsyncMock(spec=AsyncSession)

    # Simulate keyset pagination: first call returns two chunks, second call (next page) returns []
    page_responses = iter([page_1, []])

    with (
        _phase_a_context(),
        patch(
            "app.services.indexing.get_unembedded_code_chunks_page",
            side_effect=lambda **kw: next(page_responses),
        ),
        patch(
            "app.services.indexing.update_code_chunk_embeddings",
            new_callable=AsyncMock,
        ) as mock_update_emb,
        patch("app.services.indexing.embed_chunks", new_callable=AsyncMock) as mock_embed,
    ):
        mock_embed.return_value = [[0.1] * 1024, [0.2] * 1024]

        changes = await index_repository(
            session=session,
            repository=repo,
            repository_path=MagicMock(),
            settings=test_settings,
        )

        assert changes == []
        mock_embed.assert_awaited_once()
        mock_update_emb.assert_awaited_once_with(session, page_1, [[0.1] * 1024, [0.2] * 1024])
        assert repo.embedding_model == "qwen3-embedding:0.6b"


@pytest.mark.asyncio
async def test_staged_pipeline_multiple_pages_all_embedded(test_settings: Settings) -> None:
    """Phase B processes chunks across multiple pages and embeds all of them."""
    repo_id = uuid4()
    repo = Repository(
        id=repo_id,
        name="test-repo",
        url="https://github.com/owner/test-repo",
        branch="main",
        commit_sha="abc123" * 6 + "ab",
        embedding_model=None,
    )

    page_a = [make_mock_chunk(uuid4(), repo_id, "a.py", f"chunk_{i}") for i in range(32)]
    page_b = [make_mock_chunk(uuid4(), repo_id, "b.py", f"chunk_{i}") for i in range(10)]

    page_responses = iter([page_a, page_b, []])

    session = AsyncMock(spec=AsyncSession)
    update_calls: list[tuple] = []

    async def capture_update(session, records, vectors):  # noqa: ANN001
        update_calls.append((len(records), len(vectors)))

    with (
        _phase_a_context(),
        patch(
            "app.services.indexing.get_unembedded_code_chunks_page",
            side_effect=lambda **kw: next(page_responses),
        ),
        patch(
            "app.services.indexing.update_code_chunk_embeddings",
            side_effect=capture_update,
        ),
        patch(
            "app.services.indexing.embed_chunks",
            new_callable=AsyncMock,
            side_effect=[
                [[0.5] * 1024] * 32,  # page A
                [[0.6] * 1024] * 10,  # page B
            ],
        ),
    ):
        await index_repository(
            session=session,
            repository=repo,
            repository_path=MagicMock(),
            settings=test_settings,
        )

        # Exactly two write calls – one per page
        assert len(update_calls) == 2
        assert update_calls[0] == (32, 32)
        assert update_calls[1] == (10, 10)
        # Model recorded after all pages succeed
        assert repo.embedding_model == "qwen3-embedding:0.6b"


@pytest.mark.asyncio
async def test_staged_pipeline_no_open_transaction_during_ollama(
    test_settings: Settings,
) -> None:
    """
    Verify that no DB transaction is open while embed_chunks is awaited.

    Strategy: track how many times session.begin() is entered/exited before and
    after each embed_chunks call.  The write context must be opened AFTER the
    Ollama call returns, not while it is in flight.
    """
    repo_id = uuid4()
    repo = Repository(
        id=repo_id,
        name="tx-boundary-repo",
        url="https://github.com/owner/tx-repo",
        branch="main",
        commit_sha="a" * 40,
        embedding_model=None,
    )

    chunk = make_mock_chunk(uuid4(), repo_id, "tx.py", "def tx(): pass")
    page_responses = iter([[chunk], []])

    begin_entries = 0
    begin_exits = 0
    ollama_call_state: dict[str, int] = {}

    # Track entries/exits of session.begin() context
    class _ContextTracker:
        async def __aenter__(self):
            nonlocal begin_entries
            begin_entries += 1
            return self

        async def __aexit__(self, *_):
            nonlocal begin_exits
            begin_exits += 1

    session = AsyncMock(spec=AsyncSession)
    session.begin.return_value = _ContextTracker()

    async def fake_embed(contents, settings, http_client, batch_size):  # noqa: ANN001
        # At the moment embed_chunks runs, all prior begin() contexts must be exited
        ollama_call_state["begin_entries"] = begin_entries
        ollama_call_state["begin_exits"] = begin_exits
        return [[0.3] * 1024]

    with (
        _phase_a_context(),
        patch(
            "app.services.indexing.get_unembedded_code_chunks_page",
            side_effect=lambda **kw: next(page_responses),
        ),
        patch("app.services.indexing.update_code_chunk_embeddings", new_callable=AsyncMock),
        patch("app.services.indexing.embed_chunks", side_effect=fake_embed),
    ):
        await index_repository(
            session=session,
            repository=repo,
            repository_path=MagicMock(),
            settings=test_settings,
        )

    # The read context (Phase B page fetch) must have opened AND closed before embed
    assert ollama_call_state.get("begin_entries", 0) == ollama_call_state.get("begin_exits", 0), (
        "A session.begin() context was open during the Ollama embed call"
    )


@pytest.mark.asyncio
async def test_staged_pipeline_unchanged_files_skips_embedding(test_settings: Settings) -> None:
    repo_id = uuid4()
    repo = Repository(
        id=repo_id,
        name="test-repo",
        url="https://github.com/owner/test-repo",
        branch="main",
        commit_sha="c9d286c72c5bbde1cf8f14f33956e5f676dc8bc2",
        embedding_model="qwen3-embedding:0.6b",
    )

    session = AsyncMock(spec=AsyncSession)

    with (
        _phase_a_context(),
        # No un-embedded chunks because all were UNCHANGED and already embedded!
        patch("app.services.indexing.get_unembedded_code_chunks_page", return_value=[]),
        patch("app.services.indexing.embed_chunks", new_callable=AsyncMock) as mock_embed,
    ):
        await index_repository(
            session=session,
            repository=repo,
            repository_path=MagicMock(),
            settings=test_settings,
        )

        # embed_chunks should NEVER be called when all chunks already have embeddings
        mock_embed.assert_not_called()


@pytest.mark.asyncio
async def test_staged_pipeline_model_change_triggers_reset(test_settings: Settings) -> None:
    repo_id = uuid4()
    # Old model was 'old-model:1b'
    repo = Repository(
        id=repo_id,
        name="test-repo",
        url="https://github.com/owner/test-repo",
        branch="main",
        commit_sha="c9d286c72c5bbde1cf8f14f33956e5f676dc8bc2",
        embedding_model="old-model:1b",
    )

    session = AsyncMock(spec=AsyncSession)

    with (
        _phase_a_context(),
        patch(
            "app.services.indexing.reset_repository_embeddings",
            new_callable=AsyncMock,
        ) as mock_reset,
        patch("app.services.indexing.get_unembedded_code_chunks_page", return_value=[]),
    ):
        await index_repository(
            session=session,
            repository=repo,
            repository_path=MagicMock(),
            settings=test_settings,
        )

        mock_reset.assert_awaited_once_with(session, repo_id)
        assert repo.embedding_model == "qwen3-embedding:0.6b"


@pytest.mark.asyncio
async def test_staged_pipeline_model_change_then_partial_failure(
    test_settings: Settings,
) -> None:
    """
    Model change followed by partial embedding failure:
    - reset_repository_embeddings runs first (old vectors cleared)
    - Some pages succeed; then embed_chunks raises
    - repository.embedding_model must remain None so retry works correctly
    - No new-model vectors are mixed with old-model vectors (reset was done up-front)
    """
    repo_id = uuid4()
    repo = Repository(
        id=repo_id,
        name="test-repo",
        url="https://github.com/owner/test-repo",
        branch="main",
        commit_sha="c9d286c72c5bbde1cf8f14f33956e5f676dc8bc2",
        embedding_model="old-model:1b",
    )

    page_1 = [make_mock_chunk(uuid4(), repo_id, "ok.py", "def ok(): pass")]
    page_2 = [make_mock_chunk(uuid4(), repo_id, "fail.py", "def fail(): pass")]
    page_responses = iter([page_1, page_2])

    session = AsyncMock(spec=AsyncSession)
    embed_responses = iter(
        [
            [[0.9] * 1024],  # page_1 succeeds
            EmbeddingConnectionError("Ollama crash"),  # page_2 fails
        ]
    )

    async def side_effect_embed(contents, settings, http_client, batch_size):  # noqa: ANN001
        r = next(embed_responses)
        if isinstance(r, Exception):
            raise r
        return r

    with (
        _phase_a_context(),
        patch("app.services.indexing.reset_repository_embeddings", new_callable=AsyncMock),
        patch(
            "app.services.indexing.get_unembedded_code_chunks_page",
            side_effect=lambda **kw: next(page_responses),
        ),
        patch("app.services.indexing.update_code_chunk_embeddings", new_callable=AsyncMock),
        patch("app.services.indexing.embed_chunks", side_effect=side_effect_embed),
    ):
        await index_repository(
            session=session,
            repository=repo,
            repository_path=MagicMock(),
            settings=test_settings,
        )

    # embedding_model stays None — partial failure means model is not committed
    assert repo.embedding_model is None


@pytest.mark.asyncio
async def test_staged_pipeline_empty_repository_records_model(
    test_settings: Settings,
) -> None:
    """An empty repository (no chunks) should record the model without calling embed_chunks."""
    repo_id = uuid4()
    repo = Repository(
        id=repo_id,
        name="empty-repo",
        url="https://github.com/owner/empty",
        branch="main",
        commit_sha="d" * 40,
        embedding_model=None,
    )

    session = AsyncMock(spec=AsyncSession)

    with (
        _phase_a_context(),
        patch("app.services.indexing.get_unembedded_code_chunks_page", return_value=[]),
        patch("app.services.indexing.embed_chunks", new_callable=AsyncMock) as mock_embed,
    ):
        await index_repository(
            session=session,
            repository=repo,
            repository_path=MagicMock(),
            settings=test_settings,
        )

        mock_embed.assert_not_called()
        assert repo.embedding_model == "qwen3-embedding:0.6b"


@pytest.mark.asyncio
async def test_staged_pipeline_embedding_failure_preserves_structural_indexing(
    test_settings: Settings,
) -> None:
    repo_id = uuid4()
    repo = Repository(
        id=repo_id,
        name="test-repo",
        url="https://github.com/owner/test-repo",
        branch="main",
        commit_sha="c9d286c72c5bbde1cf8f14f33956e5f676dc8bc2",
        embedding_model=None,
    )

    chunk = make_mock_chunk(uuid4(), repo_id, "main.py", "def broken(): pass")
    page_responses = iter([[chunk]])

    session = AsyncMock(spec=AsyncSession)

    with (
        _phase_a_context(),
        patch(
            "app.services.indexing.get_unembedded_code_chunks_page",
            side_effect=lambda **kw: next(page_responses),
        ),
        patch(
            "app.services.indexing.embed_chunks",
            side_effect=EmbeddingConnectionError("Ollama down"),
        ),
    ):
        # Indexing must NOT crash; it catches EmbeddingConnectionError and preserves Phase A!
        changes = await index_repository(
            session=session,
            repository=repo,
            repository_path=MagicMock(),
            settings=test_settings,
        )

        assert changes == []
        # embedding_model remains None so it can be retried later
        assert repo.embedding_model is None


# ============================================================================
# 3. Hybrid Search Integration Tests
# ============================================================================


@pytest.mark.asyncio
async def test_hybrid_search_with_populated_embeddings(test_settings: Settings) -> None:
    repo_id = uuid4()
    session = AsyncMock(spec=AsyncSession)

    chunk_a = make_mock_chunk(uuid4(), repo_id, "src/auth.py", "def login(): pass")
    chunk_b = make_mock_chunk(uuid4(), repo_id, "src/token.py", "def make_token(): pass")

    query_vec = [0.1] * 1024
    vector_results = [(chunk_a, 0.05), (chunk_b, 0.12)]
    graph_results = [
        GraphSearchResult(
            chunk=chunk_b,
            symbol_id=uuid4(),
            seed_symbol_id=uuid4(),
            depth=1,
            relationship_kind="calls",
            direction="outgoing",
        )
    ]

    import sys

    with (
        patch.object(
            sys.modules["app.services.hybrid_search"], "get_repository", return_value=None
        ),
        patch("app.services.hybrid_search.embed_chunks", return_value=[query_vec]),
        patch("app.services.hybrid_search.search_similar_code_chunks", return_value=vector_results),
        patch("app.services.hybrid_search.search_related_code_chunks", return_value=graph_results),
    ):
        results = await hybrid_search(
            session=session,
            repository_id=repo_id,
            query="how does authentication work?",
            settings=test_settings,
            rerank=False,
        )

        assert len(results) == 2
        # chunk_b appears in both modalities, receives higher combined score
        assert results[0].chunk.id == chunk_b.id
        assert results[0].graph_rank == 1
        assert results[0].vector_rank == 2
        assert results[1].chunk.id == chunk_a.id
        assert results[1].vector_rank == 1
        assert results[1].graph_rank is None


@pytest.mark.asyncio
async def test_hybrid_search_empty_vectors_returns_empty_safely(test_settings: Settings) -> None:
    repo_id = uuid4()
    session = AsyncMock(spec=AsyncSession)

    import sys

    with (
        patch.object(
            sys.modules["app.services.hybrid_search"], "get_repository", return_value=None
        ),
        patch("app.services.hybrid_search.embed_chunks", return_value=[[0.0] * 1024]),
        patch("app.services.hybrid_search.search_similar_code_chunks", return_value=[]),
    ):
        results = await hybrid_search(
            session=session,
            repository_id=repo_id,
            query="test query",
            settings=test_settings,
        )
        assert results == []
