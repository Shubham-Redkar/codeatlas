from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.core.config import Settings
from app.core.exceptions import (
    LLMConnectionError,
    LLMError,
    LLMResponseError,
    LLMTimeoutError,
    UpstreamConnectionError,
    UpstreamResponseError,
    UpstreamTimeoutError,
)
from app.llm.client import generate_chat_completion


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
async def test_generate_chat_completion_success(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    messages = [{"role": "user", "content": "Explain binary search."}]
    expected_content = "Binary search is an efficient search algorithm on sorted arrays."

    fake_response = MagicMock(spec=httpx.Response)
    fake_response.raise_for_status = MagicMock()
    fake_response.json.return_value = {
        "model": "qwen2.5-coder:7b",
        "message": {
            "role": "assistant",
            "content": expected_content,
        },
        "done": True,
    }

    mock_post = AsyncMock(return_value=fake_response)
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    result = await generate_chat_completion(
        messages=messages,
        settings=settings,
        temperature=0.0,
    )

    assert result == expected_content
    mock_post.assert_awaited_once()


@pytest.mark.asyncio
async def test_generate_chat_completion_correct_url_and_payload(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    messages = [
        {"role": "system", "content": "You are a code reasoning assistant."},
        {"role": "user", "content": "Where is the router defined?"},
    ]

    fake_response = MagicMock(spec=httpx.Response)
    fake_response.raise_for_status = MagicMock()
    fake_response.json.return_value = {
        "model": "qwen2.5-coder:7b",
        "message": {
            "role": "assistant",
            "content": "It is defined in router.py",
        },
    }

    mock_post = AsyncMock(return_value=fake_response)
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    await generate_chat_completion(
        messages=messages,
        settings=settings,
        temperature=0.7,
    )

    mock_post.assert_awaited_once()
    call_args, call_kwargs = mock_post.call_args
    assert call_args[0] == "http://localhost:11434/api/chat"
    assert call_kwargs["json"] == {
        "model": "qwen2.5-coder:7b",
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": 0.7,
        },
    }


@pytest.mark.asyncio
async def test_generate_chat_completion_empty_messages_raises(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    mock_post = AsyncMock()
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with pytest.raises(ValueError, match="messages cannot be empty"):
        await generate_chat_completion(
            messages=[],
            settings=settings,
        )

    mock_post.assert_not_awaited()


@pytest.mark.asyncio
async def test_generate_chat_completion_invalid_message_structure_raises(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    mock_post = AsyncMock()
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with pytest.raises(ValueError, match="Each message must be a dictionary"):
        await generate_chat_completion(
            messages=[{"invalid": "structure"}],  # type: ignore[list-item]
            settings=settings,
        )

    mock_post.assert_not_awaited()


@pytest.mark.asyncio
async def test_generate_chat_completion_connection_failure_raises_llm_error(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    mock_post = AsyncMock(side_effect=httpx.ConnectError("Failed to connect"))
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with pytest.raises(LLMConnectionError, match="Could not connect to Ollama") as exc_info:
        await generate_chat_completion(
            messages=[{"role": "user", "content": "Hi"}],
            settings=settings,
        )

    assert isinstance(exc_info.value, UpstreamConnectionError)
    assert isinstance(exc_info.value, LLMError)


@pytest.mark.asyncio
async def test_generate_chat_completion_timeout_raises_llm_error(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    mock_post = AsyncMock(side_effect=httpx.ReadTimeout("Request timed out"))
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with pytest.raises(LLMTimeoutError, match="timed out") as exc_info:
        await generate_chat_completion(
            messages=[{"role": "user", "content": "Hi"}],
            settings=settings,
        )

    assert isinstance(exc_info.value, UpstreamTimeoutError)
    assert isinstance(exc_info.value, LLMError)


@pytest.mark.asyncio
async def test_generate_chat_completion_http_status_error_raises_llm_error(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    fake_response = MagicMock(spec=httpx.Response)
    fake_response.status_code = 500
    fake_response.text = '{"error": "internal error"}'
    fake_response.raise_for_status.side_effect = httpx.HTTPStatusError(
        message="500 Internal Server Error",
        request=MagicMock(spec=httpx.Request),
        response=fake_response,
    )

    mock_post = AsyncMock(return_value=fake_response)
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with pytest.raises(LLMResponseError, match="HTTP 500") as exc_info:
        await generate_chat_completion(
            messages=[{"role": "user", "content": "Hi"}],
            settings=settings,
        )

    assert isinstance(exc_info.value, UpstreamResponseError)
    assert isinstance(exc_info.value, LLMError)


@pytest.mark.asyncio
async def test_generate_chat_completion_invalid_json_raises_llm_error(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    fake_response = MagicMock(spec=httpx.Response)
    fake_response.raise_for_status = MagicMock()
    fake_response.json.side_effect = ValueError("Invalid JSON format")

    mock_post = AsyncMock(return_value=fake_response)
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with pytest.raises(LLMResponseError, match="Invalid JSON response from Ollama") as exc_info:
        await generate_chat_completion(
            messages=[{"role": "user", "content": "Hi"}],
            settings=settings,
        )

    assert isinstance(exc_info.value, UpstreamResponseError)
    assert isinstance(exc_info.value, LLMError)


@pytest.mark.asyncio
async def test_generate_chat_completion_missing_message_field_raises_llm_error(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    fake_response = MagicMock(spec=httpx.Response)
    fake_response.raise_for_status = MagicMock()
    fake_response.json.return_value = {
        "model": "qwen2.5-coder:7b",
        "done": True,
    }

    mock_post = AsyncMock(return_value=fake_response)
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with pytest.raises(LLMResponseError, match="missing 'message' field") as exc_info:
        await generate_chat_completion(
            messages=[{"role": "user", "content": "Hi"}],
            settings=settings,
        )

    assert isinstance(exc_info.value, UpstreamResponseError)
    assert isinstance(exc_info.value, LLMError)


@pytest.mark.asyncio
async def test_generate_chat_completion_missing_or_invalid_content_raises_llm_error(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    fake_response = MagicMock(spec=httpx.Response)
    fake_response.raise_for_status = MagicMock()
    fake_response.json.return_value = {
        "model": "qwen2.5-coder:7b",
        "message": {
            "role": "assistant",
            # content is missing
        },
    }

    mock_post = AsyncMock(return_value=fake_response)
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with pytest.raises(LLMResponseError, match="missing or invalid 'content'"):
        await generate_chat_completion(
            messages=[{"role": "user", "content": "Hi"}],
            settings=settings,
        )


@pytest.mark.asyncio
async def test_generate_chat_completion_non_string_content_raises_llm_error(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    fake_response = MagicMock(spec=httpx.Response)
    fake_response.raise_for_status = MagicMock()
    fake_response.json.return_value = {
        "model": "qwen2.5-coder:7b",
        "message": {
            "role": "assistant",
            "content": 12345,  # non-string content
        },
    }

    mock_post = AsyncMock(return_value=fake_response)
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with pytest.raises(LLMResponseError, match="missing or invalid 'content'"):
        await generate_chat_completion(
            messages=[{"role": "user", "content": "Hi"}],
            settings=settings,
        )


@pytest.mark.asyncio
async def test_generate_chat_completion_negative_temperature_raises(
    settings: Settings,
) -> None:
    with pytest.raises(ValueError, match="temperature must be a non-negative number"):
        await generate_chat_completion(
            messages=[{"role": "user", "content": "Hi"}],
            settings=settings,
            temperature=-0.5,
        )


@pytest.mark.asyncio
async def test_generate_chat_completion_non_dict_json_raises_llm_error(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    fake_response = MagicMock(spec=httpx.Response)
    fake_response.raise_for_status = MagicMock()
    fake_response.json.return_value = ["not", "a", "dict"]

    mock_post = AsyncMock(return_value=fake_response)
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with pytest.raises(LLMResponseError, match="expected a JSON object"):
        await generate_chat_completion(
            messages=[{"role": "user", "content": "Hi"}],
            settings=settings,
        )


@pytest.mark.asyncio
async def test_generate_chat_completion_non_dict_message_field_raises_llm_error(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> None:
    fake_response = MagicMock(spec=httpx.Response)
    fake_response.raise_for_status = MagicMock()
    fake_response.json.return_value = {
        "model": "qwen2.5-coder:7b",
        "message": "not-a-dict",
    }

    mock_post = AsyncMock(return_value=fake_response)
    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with pytest.raises(LLMResponseError, match="missing 'message' field"):
        await generate_chat_completion(
            messages=[{"role": "user", "content": "Hi"}],
            settings=settings,
        )


def test_settings_ollama_llm_model_env_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OLLAMA_LLM_MODEL", "custom-coder:14b")
    settings = Settings(  # pyright: ignore[reportCallIssue]
        app_name="Test",
        environment="testing",
        log_level="INFO",
        database_url="postgresql+asyncpg://user:pass@localhost:5432/test",
        ollama_base_url="http://localhost:11434",
        ollama_embedding_model="qwen3-embedding:0.6b",
    )
    assert settings.ollama_llm_model == "custom-coder:14b"


def test_settings_ollama_aliases_from_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OLLAMA_LLM_API_KEY", "custom-from-api-key:7b")
    monkeypatch.setenv("OLLAMA_EMBEDDING_API_KEY", "custom-embed-from-api-key:0.6b")
    settings = Settings(  # pyright: ignore[reportCallIssue]
        app_name="Test",
        environment="testing",
        log_level="INFO",
        database_url="postgresql+asyncpg://user:pass@localhost:5432/test",
        ollama_base_url="http://localhost:11434",
    )
    assert settings.ollama_llm_model == "custom-from-api-key:7b"
    assert settings.ollama_embedding_model == "custom-embed-from-api-key:0.6b"
