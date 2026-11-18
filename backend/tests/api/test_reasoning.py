from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_db
from app.api.routes import repositories
from app.core.exceptions import (
    CodeAtlasError,
    EmbeddingConnectionError,
    EmbeddingResponseError,
    EmbeddingTimeoutError,
    LLMConnectionError,
    LLMResponseError,
    LLMTimeoutError,
)
from app.main import app as fastapi_app
from app.services.reasoning import ReasoningResponse, RetrievedSource


def make_retrieved_source(
    file_path: str = "src/auth/service.py",
    symbol_name: str = "authenticate",
    symbol_kind: str = "function",
    parent_name: str | None = None,
    score: float = 0.045,
) -> RetrievedSource:
    return RetrievedSource(
        file_path=file_path,
        start_line=10,
        end_line=25,
        language="python",
        symbol_name=symbol_name,
        symbol_kind=symbol_kind,
        parent_name=parent_name,
        score=score,
        rrf_score=0.035,
        rerank_score=0.010,
        vector_rank=1,
        graph_rank=2,
        vector_distance=0.15,
        graph_depth=1,
        graph_direction="both",
    )


@pytest_asyncio.fixture
async def api_client(monkeypatch):
    """Create an API test client with mocked DB session and app exception handling enabled."""

    async def override_get_db():
        yield None

    monkeypatch.setitem(
        fastapi_app.dependency_overrides,
        get_db,
        override_get_db,
    )

    transport = ASGITransport(
        app=fastapi_app,
        raise_app_exceptions=False,
    )

    async with AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        yield client


# ============================================================================
# 1. Successful Query & Response Serialization
# ============================================================================


@pytest.mark.asyncio
async def test_query_repository_success_returns_200(
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_id = uuid4()
    mock_source = make_retrieved_source()
    mock_response = ReasoningResponse(
        answer="Authentication is handled by AuthService.",
        sources=[mock_source],
    )

    mock_answer = AsyncMock(return_value=mock_response)
    monkeypatch.setattr(repositories, "answer_code_question", mock_answer)

    response = await api_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"query": "Where is authentication handled?", "limit": 5},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["answer"] == "Authentication is handled by AuthService."
    assert len(data["sources"]) == 1

    source_data = data["sources"][0]
    assert source_data["file_path"] == "src/auth/service.py"
    assert source_data["start_line"] == 10
    assert source_data["end_line"] == 25
    assert source_data["language"] == "python"
    assert source_data["symbol_name"] == "authenticate"
    assert source_data["symbol_kind"] == "function"
    assert source_data["parent_name"] is None
    assert source_data["score"] == 0.045
    assert source_data["rrf_score"] == 0.035
    assert source_data["rerank_score"] == 0.010
    assert source_data["vector_rank"] == 1
    assert source_data["graph_rank"] == 2
    assert source_data["vector_distance"] == 0.15
    assert source_data["graph_depth"] == 1
    assert source_data["graph_direction"] == "both"


@pytest.mark.asyncio
async def test_query_repository_propagates_parameters_to_service(
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_id = uuid4()
    mock_response = ReasoningResponse(answer="Result.", sources=[])
    mock_answer = AsyncMock(return_value=mock_response)
    monkeypatch.setattr(repositories, "answer_code_question", mock_answer)

    response = await api_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"query": "How is caching done?", "limit": 7},
    )

    assert response.status_code == 200
    mock_answer.assert_awaited_once()
    call_kwargs = mock_answer.call_args[1]
    assert call_kwargs["repository_id"] == repo_id
    assert call_kwargs["query"] == "How is caching done?"
    assert call_kwargs["limit"] == 7


@pytest.mark.asyncio
async def test_query_repository_multiple_sources_preserve_order(
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_id = uuid4()
    s1 = make_retrieved_source(file_path="src/a.py", score=0.09)
    s2 = make_retrieved_source(file_path="src/b.py", score=0.07)
    s3 = make_retrieved_source(file_path="src/c.py", score=0.05)

    mock_response = ReasoningResponse(
        answer="Multi-source answer.",
        sources=[s1, s2, s3],
    )
    mock_answer = AsyncMock(return_value=mock_response)
    monkeypatch.setattr(repositories, "answer_code_question", mock_answer)

    response = await api_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"query": "Test order"},
    )

    assert response.status_code == 200
    sources = response.json()["sources"]
    assert len(sources) == 3
    assert [s["file_path"] for s in sources] == ["src/a.py", "src/b.py", "src/c.py"]
    assert [s["score"] for s in sources] == [0.09, 0.07, 0.05]


@pytest.mark.asyncio
async def test_query_repository_empty_sources_handled(
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_id = uuid4()
    mock_response = ReasoningResponse(
        answer="No relevant code was found in the repository.",
        sources=[],
    )
    mock_answer = AsyncMock(return_value=mock_response)
    monkeypatch.setattr(repositories, "answer_code_question", mock_answer)

    response = await api_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"query": "Non-existent feature"},
    )

    assert response.status_code == 200
    data = response.json()
    assert "No relevant code" in data["answer"]
    assert data["sources"] == []


# ============================================================================
# 2. Validation Failures (HTTP 422)
# ============================================================================


@pytest.mark.asyncio
async def test_query_repository_missing_query_returns_422(
    api_client: AsyncClient,
) -> None:
    repo_id = uuid4()
    response = await api_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"limit": 10},
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_query_repository_empty_or_whitespace_query_returns_422(
    api_client: AsyncClient,
) -> None:
    repo_id = uuid4()

    # Empty string
    res_empty = await api_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"query": ""},
    )
    assert res_empty.status_code == 422

    # Whitespace-only string
    res_whitespace = await api_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"query": "   \n\t  "},
    )
    assert res_whitespace.status_code == 422


@pytest.mark.asyncio
async def test_query_repository_invalid_uuid_returns_422(
    api_client: AsyncClient,
) -> None:
    response = await api_client.post(
        "/api/v1/repositories/not-a-valid-uuid/query",
        json={"query": "Where is the router?"},
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_query_repository_invalid_limit_returns_422(
    api_client: AsyncClient,
) -> None:
    repo_id = uuid4()

    # Limit = 0 (< 1)
    res_zero = await api_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"query": "test", "limit": 0},
    )
    assert res_zero.status_code == 422

    # Limit = 101 (> 100)
    res_large = await api_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"query": "test", "limit": 101},
    )
    assert res_large.status_code == 422


@pytest.mark.asyncio
async def test_query_repository_unexpected_fields_returns_422(
    api_client: AsyncClient,
) -> None:
    repo_id = uuid4()
    response = await api_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"query": "test", "extra_unallowed_field": True},
    )

    assert response.status_code == 422


# ============================================================================
# 3. Exception Handling (HTTP 400, 502, 503, 504, & 500)
# ============================================================================


@pytest.mark.asyncio
async def test_query_repository_llm_connection_error_returns_503(
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_id = uuid4()
    mock_answer = AsyncMock(
        side_effect=LLMConnectionError("Could not connect to Ollama at http://secret-ollama:11434")
    )
    monkeypatch.setattr(repositories, "answer_code_question", mock_answer)

    response = await api_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"query": "Valid query"},
    )

    assert response.status_code == 503
    data = response.json()
    assert data["code"] == "SERVICE_UNAVAILABLE"
    assert data["detail"] == "The AI reasoning service is currently unavailable."
    assert "secret-ollama" not in response.text


@pytest.mark.asyncio
async def test_query_repository_llm_timeout_error_returns_504(
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_id = uuid4()
    mock_answer = AsyncMock(side_effect=LLMTimeoutError("Ollama chat request timed out."))
    monkeypatch.setattr(repositories, "answer_code_question", mock_answer)

    response = await api_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"query": "Valid query"},
    )

    assert response.status_code == 504
    data = response.json()
    assert data["code"] == "GATEWAY_TIMEOUT"
    assert data["detail"] == "The AI reasoning service timed out while processing the request."


@pytest.mark.asyncio
async def test_query_repository_llm_response_error_returns_502(
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_id = uuid4()
    mock_answer = AsyncMock(
        side_effect=LLMResponseError("Ollama returned HTTP 500: internal server error")
    )
    monkeypatch.setattr(repositories, "answer_code_question", mock_answer)

    response = await api_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"query": "Valid query"},
    )

    assert response.status_code == 502
    data = response.json()
    assert data["code"] == "BAD_GATEWAY"
    assert data["detail"] == "The AI reasoning service returned an invalid or unexpected response."
    assert "internal server error" not in response.text


@pytest.mark.asyncio
async def test_query_repository_embedding_connection_error_returns_503(
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_id = uuid4()
    mock_answer = AsyncMock(
        side_effect=EmbeddingConnectionError(
            "Could not connect to Ollama at http://secret-ollama:11434"
        )
    )
    monkeypatch.setattr(repositories, "answer_code_question", mock_answer)

    response = await api_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"query": "Valid query"},
    )

    assert response.status_code == 503
    data = response.json()
    assert data["code"] == "SERVICE_UNAVAILABLE"
    assert data["detail"] == "The AI reasoning service is currently unavailable."
    assert "secret-ollama" not in response.text


@pytest.mark.asyncio
async def test_query_repository_embedding_timeout_error_returns_504(
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_id = uuid4()
    mock_answer = AsyncMock(
        side_effect=EmbeddingTimeoutError("Ollama embedding request timed out.")
    )
    monkeypatch.setattr(repositories, "answer_code_question", mock_answer)

    response = await api_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"query": "Valid query"},
    )

    assert response.status_code == 504
    data = response.json()
    assert data["code"] == "GATEWAY_TIMEOUT"
    assert data["detail"] == "The AI reasoning service timed out while processing the request."


@pytest.mark.asyncio
async def test_query_repository_embedding_response_error_returns_502(
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_id = uuid4()
    mock_answer = AsyncMock(
        side_effect=EmbeddingResponseError("Ollama returned HTTP 500: internal server error")
    )
    monkeypatch.setattr(repositories, "answer_code_question", mock_answer)

    response = await api_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"query": "Valid query"},
    )

    assert response.status_code == 502
    data = response.json()
    assert data["code"] == "BAD_GATEWAY"
    assert data["detail"] == "The AI reasoning service returned an invalid or unexpected response."


@pytest.mark.asyncio
async def test_query_repository_generic_codeatlas_error_returns_400(
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_id = uuid4()
    mock_answer = AsyncMock(side_effect=CodeAtlasError("Invalid repository operation"))
    monkeypatch.setattr(repositories, "answer_code_question", mock_answer)

    response = await api_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"query": "Valid query"},
    )

    assert response.status_code == 400
    data = response.json()
    assert data["code"] == "CODE_ATLAS_ERROR"
    assert data["detail"] == "Invalid repository operation"


@pytest.mark.asyncio
async def test_query_repository_unexpected_error_returns_500(
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_id = uuid4()
    mock_answer = AsyncMock(side_effect=RuntimeError("Database connection lost."))
    monkeypatch.setattr(repositories, "answer_code_question", mock_answer)

    response = await api_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"query": "Valid query"},
    )

    assert response.status_code == 500
    data = response.json()
    assert data["code"] == "INTERNAL_SERVER_ERROR"
