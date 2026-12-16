from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.core.config import Settings
from app.core.exceptions import LLMResponseError, LLMTimeoutError
from app.llm.client import generate_chat_completion


def _groq_settings() -> Settings:
    return Settings(
        app_name="CodeAtlas Test",
        environment="testing",
        log_level="INFO",
        database_url="postgresql+asyncpg://user:pass@localhost:5432/test",
        ai_llm_provider="groq",
        groq_api_key="secret-groq-test-key",
        groq_llm_model="openai/gpt-oss-20b",
        groq_max_output_tokens=1024,
    )


@pytest.mark.asyncio
async def test_groq_chat_completion_success_and_hides_reasoning() -> None:
    settings = _groq_settings()
    captured: dict = {}

    async def fake_post(url: str, *, json: dict, headers: dict, **kwargs: object) -> MagicMock:
        captured["url"] = url
        captured["json"] = json
        captured["headers"] = headers
        resp = MagicMock(spec=httpx.Response)
        resp.raise_for_status = MagicMock()
        resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "reasoning": "INTERNAL CHAIN OF THOUGHT MUST NOT LEAK",
                        "content": "Auth is handled in `app/services/auth.py:10-20`.",
                    }
                }
            ]
        }
        return resp

    client = MagicMock(spec=httpx.AsyncClient)
    client.post = AsyncMock(side_effect=fake_post)

    answer = await generate_chat_completion(
        messages=[
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "Where is auth?"},
        ],
        settings=settings,
        temperature=0.0,
        http_client=client,
    )

    assert answer == "Auth is handled in `app/services/auth.py:10-20`."
    assert "INTERNAL CHAIN OF THOUGHT" not in answer
    assert captured["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer secret-groq-test-key"
    assert captured["json"]["model"] == "openai/gpt-oss-20b"
    assert captured["json"]["max_completion_tokens"] == 1024
    assert captured["json"]["reasoning_effort"] == "low"
    assert captured["json"]["include_reasoning"] is False


@pytest.mark.asyncio
async def test_groq_auth_failure_no_retry_and_no_key_leak() -> None:
    settings = _groq_settings()
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp = httpx.Response(401, request=req, text="Invalid key secret-groq-test-key")
    client = MagicMock(spec=httpx.AsyncClient)
    client.post = AsyncMock(side_effect=httpx.HTTPStatusError("401", request=req, response=resp))

    with pytest.raises(LLMResponseError, match="Groq authentication failed") as exc_info:
        await generate_chat_completion(
            messages=[{"role": "user", "content": "hi"}],
            settings=settings,
            http_client=client,
        )

    assert "secret-groq-test-key" not in str(exc_info.value)
    assert client.post.await_count == 1


@pytest.mark.asyncio
async def test_groq_rate_limit_and_timeout_and_empty_content() -> None:
    settings = _groq_settings()
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")

    # Daily TPD/RPD 429 -> no retry
    resp_daily = httpx.Response(429, request=req, text="RPD limit reached")
    client = MagicMock(spec=httpx.AsyncClient)
    client.post = AsyncMock(
        side_effect=httpx.HTTPStatusError("429", request=req, response=resp_daily)
    )
    with pytest.raises(LLMResponseError, match="rate limit or daily quota exceeded"):
        await generate_chat_completion(
            messages=[{"role": "user", "content": "hi"}],
            settings=settings,
            http_client=client,
        )
    assert client.post.await_count == 1

    # Empty content
    resp_empty = MagicMock(spec=httpx.Response)
    resp_empty.raise_for_status = MagicMock()
    resp_empty.json.return_value = {"choices": [{"message": {"content": "   "}}]}
    client.post = AsyncMock(return_value=resp_empty)
    with pytest.raises(LLMResponseError, match="empty or invalid"):
        await generate_chat_completion(
            messages=[{"role": "user", "content": "hi"}],
            settings=settings,
            http_client=client,
        )

    # Timeout
    client.post = AsyncMock(side_effect=httpx.ReadTimeout("timeout"))
    with pytest.raises(LLMTimeoutError):
        await generate_chat_completion(
            messages=[{"role": "user", "content": "hi"}],
            settings=settings,
            http_client=client,
        )


@pytest.mark.asyncio
async def test_groq_deadline_skips_retry_and_expired_deadline_fails_fast() -> None:
    import time

    settings = _groq_settings()
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp_503 = httpx.Response(503, request=req, text="unavailable")
    client = MagicMock(spec=httpx.AsyncClient)
    client.post = AsyncMock(
        side_effect=httpx.HTTPStatusError("503", request=req, response=resp_503)
    )

    with pytest.raises(LLMResponseError, match="HTTP 503"):
        await generate_chat_completion(
            messages=[{"role": "user", "content": "hi"}],
            settings=settings,
            http_client=client,
            deadline_monotonic=time.monotonic() + 0.2,
        )
    assert client.post.await_count == 1

    client2 = MagicMock(spec=httpx.AsyncClient)
    client2.post = AsyncMock()
    with pytest.raises(LLMTimeoutError, match="deadline"):
        await generate_chat_completion(
            messages=[{"role": "user", "content": "hi"}],
            settings=settings,
            http_client=client2,
            deadline_monotonic=time.monotonic() - 0.1,
        )
    client2.post.assert_not_awaited()
