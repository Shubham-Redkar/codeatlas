from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import EmbeddingError, LLMError
from app.database.models import CodeChunkRecord
from app.services.citation_validation import CitationStatus
from app.services.hybrid_search import HybridSearchResult
from app.services.reasoning import (
    ReasoningResponse,
    RetrievedSource,
    answer_code_question,
)


def make_chunk_record(
    file_path: str = "src/auth/service.py",
    symbol_name: str = "login",
    symbol_kind: str = "method",
    parent_name: str | None = "AuthService",
    language: str = "python",
    start_line: int = 20,
    end_line: int = 35,
    content: str = "def login(user, password): pass",
) -> CodeChunkRecord:
    return CodeChunkRecord(
        id=uuid4(),
        repository_file_id=uuid4(),
        file_path=file_path,
        language=language,
        content=content,
        start_byte=0,
        end_byte=len(content.encode("utf-8")),
        start_line=start_line,
        end_line=end_line,
        symbol_name=symbol_name,
        symbol_kind=symbol_kind,
        parent_name=parent_name,
    )


def make_hybrid_result(
    chunk: CodeChunkRecord,
    score: float = 0.045,
    rrf_score: float = 0.035,
    rerank_score: float | None = 0.010,
    vector_rank: int | None = 1,
    graph_rank: int | None = 2,
    vector_distance: float | None = 0.12,
    graph_depth: int | None = 1,
    graph_direction: str | None = "both",
) -> HybridSearchResult:
    return HybridSearchResult(
        chunk=chunk,
        score=score,
        rrf_score=rrf_score,
        rerank_score=rerank_score,
        vector_rank=vector_rank,
        graph_rank=graph_rank,
        vector_distance=vector_distance,
        graph_depth=graph_depth,
        graph_direction=graph_direction,
    )


@pytest.fixture
def mock_settings() -> Settings:
    return Settings(
        app_name="Test App",
        environment="testing",
        log_level="INFO",
        database_url="postgresql+asyncpg://user:pass@localhost:5432/test",
        ollama_base_url="http://custom-ollama:11434",
        ollama_embedding_model="custom-embed:0.6b",
        ollama_llm_model="custom-coder:7b",
    )


# ============================================================================
# 1. Orchestration & Successful Flow
# ============================================================================


@pytest.mark.asyncio
async def test_answer_code_question_success(mock_settings: Settings) -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    query = "Where is login handled?"

    chunk = make_chunk_record()
    hybrid_res = make_hybrid_result(chunk)
    mock_hybrid_search = AsyncMock(return_value=[hybrid_res])
    mock_completion = AsyncMock(return_value="Login is handled in AuthService.login.")

    with (
        patch("app.services.reasoning.hybrid_search", mock_hybrid_search),
        patch("app.services.reasoning.generate_chat_completion", mock_completion),
    ):
        response = await answer_code_question(
            session=session,
            repository_id=repo_id,
            query=query,
            settings=mock_settings,
        )

    assert isinstance(response, ReasoningResponse)
    assert response.answer == "Login is handled in AuthService.login."
    assert len(response.sources) == 1

    source = response.sources[0]
    assert isinstance(source, RetrievedSource)
    assert source.file_path == "src/auth/service.py"
    assert source.start_line == 20
    assert source.end_line == 35
    assert source.language == "python"
    assert source.symbol_name == "login"
    assert source.symbol_kind == "method"
    assert source.parent_name == "AuthService"
    assert source.score == 0.045
    assert source.rrf_score == 0.035
    assert source.rerank_score == 0.010
    assert source.vector_rank == 1
    assert source.graph_rank == 2
    assert source.vector_distance == 0.12
    assert source.graph_depth == 1
    assert source.graph_direction == "both"


@pytest.mark.asyncio
async def test_answer_code_question_propagates_parameters_and_settings(
    mock_settings: Settings,
) -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    query = "How is token generation implemented?"

    mock_hybrid_search = AsyncMock(return_value=[])
    mock_completion = AsyncMock(return_value="No token logic found.")

    with (
        patch("app.services.reasoning.hybrid_search", mock_hybrid_search),
        patch("app.services.reasoning.generate_chat_completion", mock_completion),
    ):
        await answer_code_question(
            session=session,
            repository_id=repo_id,
            query=query,
            limit=5,
            temperature=0.2,
            settings=mock_settings,
        )

    # 1. hybrid_search called with repo_id, query, limit, and settings
    mock_hybrid_search.assert_awaited_once_with(
        session=session,
        repository_id=repo_id,
        query=query,
        limit=5,
        settings=mock_settings,
        http_client=None,
    )

    # 2. generate_chat_completion called with settings and temperature
    mock_completion.assert_awaited_once()
    call_kwargs = mock_completion.call_args[1]
    assert call_kwargs["settings"] == mock_settings
    assert call_kwargs["temperature"] == 0.2


@pytest.mark.asyncio
async def test_answer_code_question_default_temperature_is_zero(
    mock_settings: Settings,
) -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    mock_hybrid_search = AsyncMock(return_value=[])
    mock_completion = AsyncMock(return_value="Answer.")

    with (
        patch("app.services.reasoning.hybrid_search", mock_hybrid_search),
        patch("app.services.reasoning.generate_chat_completion", mock_completion),
    ):
        await answer_code_question(
            session=session,
            repository_id=repo_id,
            query="test query",
            settings=mock_settings,
        )

    call_kwargs = mock_completion.call_args[1]
    assert call_kwargs["temperature"] == 0.0


@pytest.mark.asyncio
async def test_answer_code_question_uses_get_settings_by_default(
    mock_settings: Settings,
) -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    mock_hybrid_search = AsyncMock(return_value=[])
    mock_completion = AsyncMock(return_value="Answer.")

    with (
        patch("app.services.reasoning.get_settings", return_value=mock_settings),
        patch("app.services.reasoning.hybrid_search", mock_hybrid_search),
        patch("app.services.reasoning.generate_chat_completion", mock_completion),
    ):
        await answer_code_question(
            session=session,
            repository_id=repo_id,
            query="test default settings",
            settings=None,
        )

    mock_hybrid_search.assert_awaited_once_with(
        session=session,
        repository_id=repo_id,
        query="test default settings",
        limit=10,
        settings=mock_settings,
        http_client=None,
    )
    mock_completion.assert_awaited_once_with(
        messages=mock_completion.call_args[1]["messages"],
        settings=mock_settings,
        temperature=0.0,
    )


# ============================================================================
# 2. Prompt Construction and Message Passing
# ============================================================================


@pytest.mark.asyncio
async def test_answer_code_question_passes_results_to_prompt_builder(
    mock_settings: Settings,
) -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    query = "Database configuration?"

    chunk = make_chunk_record(file_path="src/config.py")
    hybrid_res = make_hybrid_result(chunk)

    mock_hybrid_search = AsyncMock(return_value=[hybrid_res])
    mock_completion = AsyncMock(return_value="DB config is in config.py")

    with (
        patch("app.services.reasoning.hybrid_search", mock_hybrid_search),
        patch("app.services.reasoning.generate_chat_completion", mock_completion),
        patch("app.services.reasoning.build_chat_messages", wraps=None) as spy_prompts,
    ):
        # We use a real or custom return for build_chat_messages
        spy_prompts.return_value = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "usr"},
        ]
        await answer_code_question(
            session=session,
            repository_id=repo_id,
            query=query,
            max_context_chars=12000,
            settings=mock_settings,
        )

    spy_prompts.assert_called_once_with(
        query=query,
        results=[hybrid_res],
        max_context_chars=12000,
    )
    mock_completion.assert_awaited_once_with(
        messages=[{"role": "system", "content": "sys"}, {"role": "user", "content": "usr"}],
        settings=mock_settings,
        temperature=0.0,
    )


# ============================================================================
# 3. Source Ordering and Preservation
# ============================================================================


@pytest.mark.asyncio
async def test_answer_code_question_preserves_source_ordering(
    mock_settings: Settings,
) -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    c1 = make_chunk_record(file_path="src/first.py")
    c2 = make_chunk_record(file_path="src/second.py")
    c3 = make_chunk_record(file_path="src/third.py")

    r1 = make_hybrid_result(c1, score=0.09)
    r2 = make_hybrid_result(c2, score=0.07)
    r3 = make_hybrid_result(c3, score=0.05)

    mock_hybrid_search = AsyncMock(return_value=[r1, r2, r3])
    mock_completion = AsyncMock(return_value="Multi-chunk answer.")

    with (
        patch("app.services.reasoning.hybrid_search", mock_hybrid_search),
        patch("app.services.reasoning.generate_chat_completion", mock_completion),
    ):
        response = await answer_code_question(
            session=session,
            repository_id=repo_id,
            query="multi order test",
            settings=mock_settings,
        )

    assert len(response.sources) == 3
    assert [s.file_path for s in response.sources] == [
        "src/first.py",
        "src/second.py",
        "src/third.py",
    ]
    assert [s.score for s in response.sources] == [0.09, 0.07, 0.05]


# ============================================================================
# 4. Empty Retrieval Behavior
# ============================================================================


@pytest.mark.asyncio
async def test_answer_code_question_empty_retrieval_still_calls_llm(
    mock_settings: Settings,
) -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()
    query = "Find non-existent feature"

    mock_hybrid_search = AsyncMock(return_value=[])
    mock_completion = AsyncMock(
        return_value="The requested feature is not mentioned in the available codebase context."
    )

    with (
        patch("app.services.reasoning.hybrid_search", mock_hybrid_search),
        patch("app.services.reasoning.generate_chat_completion", mock_completion),
    ):
        response = await answer_code_question(
            session=session,
            repository_id=repo_id,
            query=query,
            settings=mock_settings,
        )

    assert response.sources == []
    assert "not mentioned" in response.answer
    mock_completion.assert_awaited_once()


# ============================================================================
# 5. Error Propagation
# ============================================================================


@pytest.mark.asyncio
async def test_answer_code_question_empty_query_raises_value_error(
    mock_settings: Settings,
) -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    with pytest.raises(ValueError, match="query cannot be empty or whitespace-only"):
        await answer_code_question(
            session=session,
            repository_id=repo_id,
            query="   ",
            settings=mock_settings,
        )


@pytest.mark.asyncio
async def test_answer_code_question_propagates_retrieval_failure(
    mock_settings: Settings,
) -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    mock_hybrid_search = AsyncMock(side_effect=EmbeddingError("Ollama embedding failed"))

    with (
        patch("app.services.reasoning.hybrid_search", mock_hybrid_search),
        pytest.raises(EmbeddingError, match="Ollama embedding failed"),
    ):
        await answer_code_question(
            session=session,
            repository_id=repo_id,
            query="valid query",
            settings=mock_settings,
        )


@pytest.mark.asyncio
async def test_answer_code_question_propagates_llm_error(
    mock_settings: Settings,
) -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    mock_hybrid_search = AsyncMock(return_value=[])
    mock_completion = AsyncMock(side_effect=LLMError("Ollama chat timed out."))

    with (
        patch("app.services.reasoning.hybrid_search", mock_hybrid_search),
        patch("app.services.reasoning.generate_chat_completion", mock_completion),
        pytest.raises(LLMError, match="Ollama chat timed out"),
    ):
        await answer_code_question(
            session=session,
            repository_id=repo_id,
            query="valid query",
            settings=mock_settings,
        )


@pytest.mark.asyncio
async def test_answer_code_question_validates_citations_against_prompt_budget(
    mock_settings: Settings,
) -> None:
    session = AsyncMock(spec=AsyncSession)
    repo_id = uuid4()

    # Chunk 1: small, will fit in prompt budget
    chunk1 = make_chunk_record(
        file_path="src/auth/service.py",
        start_line=10,
        end_line=30,
        content="def login(): pass",
    )
    res1 = make_hybrid_result(chunk1, score=0.09)

    # Chunk 2: will be omitted when max_context_chars is small
    chunk2 = make_chunk_record(
        file_path="src/billing/service.py",
        start_line=10,
        end_line=30,
        content="def charge_card(card, amount): pass",
    )
    res2 = make_hybrid_result(chunk2, score=0.07)

    llm_answer = (
        "Login is in `src/auth/service.py:15-25`, and billing is in `src/billing/service.py:15-25`."
    )
    mock_hybrid_search = AsyncMock(return_value=[res1, res2])
    mock_completion = AsyncMock(return_value=llm_answer)

    with (
        patch("app.services.reasoning.hybrid_search", mock_hybrid_search),
        patch("app.services.reasoning.generate_chat_completion", mock_completion),
    ):
        # Set max_context_chars small enough to include chunk 1 but not both
        response = await answer_code_question(
            session=session,
            repository_id=repo_id,
            query="auth and billing",
            max_context_chars=250,
            settings=mock_settings,
        )

    # Both retrieved sources are preserved
    assert len(response.sources) == 2
    # But citations are validated against prompt-included sources only!
    assert len(response.citations) == 2

    # Chunk 1 was included in prompt -> VERIFIED
    auth_cit = next(c for c in response.citations if c.file_path == "src/auth/service.py")
    assert auth_cit.status == CitationStatus.VERIFIED
    assert auth_cit.matched_source_path == "src/auth/service.py"

    # Chunk 2 was omitted from prompt -> UNRETRIEVED_FILE
    billing_cit = next(c for c in response.citations if c.file_path == "src/billing/service.py")
    assert billing_cit.status == CitationStatus.UNRETRIEVED_FILE
    assert billing_cit.matched_source_path is None
