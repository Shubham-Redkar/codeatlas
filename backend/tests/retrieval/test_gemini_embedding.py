import math
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.core.config import Settings
from app.core.exceptions import EmbeddingResponseError, EmbeddingTimeoutError
from app.retrieval.embedding import embed_chunks, embed_query


def _gemini_settings() -> Settings:
    return Settings(
        app_name="CodeAtlas Test",
        environment="testing",
        log_level="INFO",
        database_url="postgresql+asyncpg://user:pass@localhost:5432/test",
        ai_embedding_provider="gemini",
        gemini_api_key="secret-gemini-test-key",
        gemini_embedding_model="gemini-embedding-001",
    )


@pytest.mark.asyncio
async def test_gemini_embed_chunks_normalizes_and_splits_batches() -> None:
    settings = _gemini_settings()
    raw_vec = [2.0] * 1024

    async def fake_post(url: str, *, json: dict, headers: dict, **kwargs: object) -> MagicMock:
        assert url.endswith("/models/gemini-embedding-001:batchEmbedContents")
        assert "secret-gemini-test-key" not in url
        assert headers["x-goog-api-key"] == "secret-gemini-test-key"
        reqs = json["requests"]
        assert len(reqs) <= 16
        assert reqs[0]["taskType"] == "RETRIEVAL_DOCUMENT"
        assert reqs[0]["outputDimensionality"] == 1024
        resp = MagicMock(spec=httpx.Response)
        resp.raise_for_status = MagicMock()
        resp.json.return_value = {"embeddings": [{"values": list(raw_vec)} for _ in reqs]}
        return resp

    client = MagicMock(spec=httpx.AsyncClient)
    client.post = AsyncMock(side_effect=fake_post)

    # 20 items -> split into 16 + 4 batches
    vectors = await embed_chunks([f"chunk {i}" for i in range(20)], settings, http_client=client)
    assert len(vectors) == 20
    assert client.post.await_count == 2
    norm = math.sqrt(sum(v * v for v in vectors[0]))
    assert math.isclose(norm, 1.0, rel_tol=1e-6)


@pytest.mark.asyncio
async def test_gemini_embed_query_uses_retrieval_query_task() -> None:
    settings = _gemini_settings()
    captured_payload: dict = {}

    async def fake_post(url: str, *, json: dict, headers: dict, **kwargs: object) -> MagicMock:
        captured_payload.update(json)
        resp = MagicMock(spec=httpx.Response)
        resp.raise_for_status = MagicMock()
        resp.json.return_value = {"embeddings": [{"values": [1.0] * 1024}]}
        return resp

    client = MagicMock(spec=httpx.AsyncClient)
    client.post = AsyncMock(side_effect=fake_post)

    vec = await embed_query("where is auth?", settings, http_client=client)
    assert len(vec) == 1024
    assert captured_payload["requests"][0]["taskType"] == "RETRIEVAL_QUERY"


@pytest.mark.asyncio
async def test_gemini_auth_error_not_retried_and_key_not_leaked() -> None:
    settings = _gemini_settings()
    req = httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/models/x")
    resp = httpx.Response(401, request=req, text="Invalid API key secret-gemini-test-key")
    client = MagicMock(spec=httpx.AsyncClient)
    client.post = AsyncMock(side_effect=httpx.HTTPStatusError("401", request=req, response=resp))

    with pytest.raises(EmbeddingResponseError, match="authentication failed") as exc_info:
        await embed_chunks(["hello"], settings, http_client=client)

    assert "secret-gemini-test-key" not in str(exc_info.value)
    assert client.post.await_count == 1


@pytest.mark.asyncio
async def test_gemini_rate_limit_retries_once_and_daily_quota_stops() -> None:
    settings = _gemini_settings()
    req = httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/models/x")

    # Transient 429 with Retry-After -> retries and succeeds
    resp_429 = httpx.Response(429, request=req, headers={"Retry-After": "0"}, text="rate limit")
    resp_ok = MagicMock(spec=httpx.Response)
    resp_ok.raise_for_status = MagicMock()
    resp_ok.json.return_value = {"embeddings": [{"values": [1.0] * 1024}]}
    client = MagicMock(spec=httpx.AsyncClient)
    client.post = AsyncMock(
        side_effect=[httpx.HTTPStatusError("429", request=req, response=resp_429), resp_ok]
    )
    vectors = await embed_chunks(["hello"], settings, http_client=client)
    assert len(vectors) == 1
    assert client.post.await_count == 2

    # Daily quota 429 -> does NOT retry
    resp_daily = httpx.Response(429, request=req, text="Daily quota exceeded")
    client2 = MagicMock(spec=httpx.AsyncClient)
    client2.post = AsyncMock(
        side_effect=httpx.HTTPStatusError("429", request=req, response=resp_daily)
    )
    with pytest.raises(EmbeddingResponseError, match="quota exceeded"):
        await embed_chunks(["hello"], settings, http_client=client2)
    assert client2.post.await_count == 1


@pytest.mark.asyncio
async def test_gemini_rejects_bad_dimensions_zero_norm_and_timeout() -> None:
    settings = _gemini_settings()

    # Zero norm vector
    resp_zero = MagicMock(spec=httpx.Response)
    resp_zero.raise_for_status = MagicMock()
    resp_zero.json.return_value = {"embeddings": [{"values": [0.0] * 1024}]}
    client = MagicMock(spec=httpx.AsyncClient)
    client.post = AsyncMock(return_value=resp_zero)
    with pytest.raises(EmbeddingResponseError, match="zero or non-finite norm"):
        await embed_chunks(["hello"], settings, http_client=client)

    # Wrong dimension
    resp_dim = MagicMock(spec=httpx.Response)
    resp_dim.raise_for_status = MagicMock()
    resp_dim.json.return_value = {"embeddings": [{"values": [1.0] * 768}]}
    client.post = AsyncMock(return_value=resp_dim)
    with pytest.raises(EmbeddingResponseError, match="1024 dimensions"):
        await embed_chunks(["hello"], settings, http_client=client)

    # Timeout
    client.post = AsyncMock(side_effect=httpx.ReadTimeout("timed out"))
    with pytest.raises(EmbeddingTimeoutError):
        await embed_chunks(["hello"], settings, http_client=client)


@pytest.mark.asyncio
async def test_gemini_deadline_skips_retry_when_budget_exhausted() -> None:
    import time

    settings = _gemini_settings()
    req = httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/models/x")
    resp_503 = httpx.Response(503, request=req, text="unavailable")
    client = MagicMock(spec=httpx.AsyncClient)
    client.post = AsyncMock(
        side_effect=httpx.HTTPStatusError("503", request=req, response=resp_503)
    )

    # Remaining budget < retry delay (0.5s) -> must NOT retry
    with pytest.raises(EmbeddingResponseError, match="HTTP 503"):
        await embed_chunks(
            ["hello"],
            settings,
            http_client=client,
            deadline_monotonic=time.monotonic() + 0.2,
        )
    assert client.post.await_count == 1

    # Already expired deadline -> raises EmbeddingTimeoutError before any HTTP call
    client2 = MagicMock(spec=httpx.AsyncClient)
    client2.post = AsyncMock()
    with pytest.raises(EmbeddingTimeoutError, match="deadline"):
        await embed_chunks(
            ["hello"],
            settings,
            http_client=client2,
            deadline_monotonic=time.monotonic() - 0.1,
        )
    client2.post.assert_not_awaited()
