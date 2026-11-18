from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.core.config import Settings
from app.core.exceptions import (
    EmbeddingConnectionError,
    EmbeddingError,
    EmbeddingResponseError,
    EmbeddingTimeoutError,
    UpstreamConnectionError,
    UpstreamResponseError,
    UpstreamTimeoutError,
)
from app.retrieval.embedding import embed_chunks


@pytest.fixture
def settings() -> Settings:
    return Settings(
        app_name="CodeAtlas Test",
        environment="testing",
        log_level="INFO",
        database_url="postgresql+asyncpg://user:pass@localhost:5432/test",
        ollama_base_url="http://localhost:11434",
        ollama_embedding_model="qwen3-embedding:0.6b",
        ollama_llm_model="qwen2.5-coder:7b",
    )


@pytest.mark.asyncio
async def test_embed_chunks_success_returns_expected_vectors(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    contents = [
        "def calculate_total(items): return sum(items)",
        "def greet(name): return f'Hello {name}'",
    ]
    expected_vectors = [[0.05] * 1024, [0.08] * 1024]

    fake_response = MagicMock(spec=httpx.Response)
    fake_response.raise_for_status = MagicMock()
    fake_response.json.return_value = {
        "model": "qwen3-embedding:0.6b",
        "embeddings": expected_vectors,
    }

    mock_post = AsyncMock(return_value=fake_response)
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    vectors = await embed_chunks(contents=contents, settings=settings)

    assert len(vectors) == 2
    assert vectors == expected_vectors
    assert all(len(vector) == 1024 for vector in vectors)

    mock_post.assert_awaited_once()
    call_args, call_kwargs = mock_post.call_args
    assert call_args[0] == "http://localhost:11434/api/embed"
    assert call_kwargs["json"] == {
        "model": "qwen3-embedding:0.6b",
        "input": contents,
        "truncate": True,
    }


@pytest.mark.asyncio
async def test_embed_chunks_empty_input_returns_empty_list_without_http(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    mock_post = AsyncMock()
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    vectors = await embed_chunks(contents=[], settings=settings)

    assert vectors == []
    mock_post.assert_not_awaited()


@pytest.mark.asyncio
async def test_embed_chunks_http_error_raises_embedding_error(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    fake_response = MagicMock(spec=httpx.Response)
    fake_response.status_code = 404
    fake_response.text = '{"error": "model not found"}'
    fake_response.raise_for_status.side_effect = httpx.HTTPStatusError(
        message="404 Not Found",
        request=MagicMock(spec=httpx.Request),
        response=fake_response,
    )

    mock_post = AsyncMock(return_value=fake_response)
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with pytest.raises(EmbeddingResponseError, match="HTTP 404") as exc_info:
        await embed_chunks(contents=["def foo(): pass"], settings=settings)

    assert isinstance(exc_info.value, UpstreamResponseError)
    assert isinstance(exc_info.value, EmbeddingError)


@pytest.mark.asyncio
async def test_embed_chunks_timeout_raises_embedding_error(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    mock_post = AsyncMock(side_effect=httpx.ReadTimeout("Request timed out"))
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with pytest.raises(EmbeddingTimeoutError, match="timed out") as exc_info:
        await embed_chunks(contents=["def foo(): pass"], settings=settings)

    assert isinstance(exc_info.value, UpstreamTimeoutError)
    assert isinstance(exc_info.value, EmbeddingError)


@pytest.mark.asyncio
async def test_embed_chunks_connection_error_raises_embedding_error(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    mock_post = AsyncMock(side_effect=httpx.ConnectError("Failed to connect"))
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with pytest.raises(EmbeddingConnectionError, match="Could not connect to Ollama") as exc_info:
        await embed_chunks(contents=["def foo(): pass"], settings=settings)

    assert isinstance(exc_info.value, UpstreamConnectionError)
    assert isinstance(exc_info.value, EmbeddingError)


@pytest.mark.asyncio
async def test_embed_chunks_mismatched_count_raises_embedding_error(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    fake_response = MagicMock(spec=httpx.Response)
    fake_response.raise_for_status = MagicMock()
    fake_response.json.return_value = {
        "model": "qwen3-embedding:0.6b",
        "embeddings": [[0.01] * 1024],  # 1 vector returned for 2 inputs
    }

    mock_post = AsyncMock(return_value=fake_response)
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with pytest.raises(EmbeddingResponseError, match="Expected 2 embeddings, got 1"):
        await embed_chunks(
            contents=["def foo(): pass", "def bar(): pass"],
            settings=settings,
        )


@pytest.mark.asyncio
async def test_embed_chunks_invalid_dimension_raises_embedding_error(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    fake_response = MagicMock(spec=httpx.Response)
    fake_response.raise_for_status = MagicMock()
    fake_response.json.return_value = {
        "model": "qwen3-embedding:0.6b",
        "embeddings": [[0.01] * 512],  # Invalid dimension (512 instead of 1024)
    }

    mock_post = AsyncMock(return_value=fake_response)
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with pytest.raises(EmbeddingResponseError, match="Expected 1024 dimensions"):
        await embed_chunks(
            contents=["def foo(): pass"],
            settings=settings,
        )
