import asyncio
import math
import time
from typing import Literal

import httpx

from ..api.dependencies import get_http_client
from ..core.config import Settings
from ..core.exceptions import (
    EmbeddingConnectionError,
    EmbeddingResponseError,
    EmbeddingTimeoutError,
)

EMBEDDING_DIMENSIONS = 1024
DEFAULT_BATCH_SIZE = 32
GEMINI_MAX_BATCH_SIZE = 16
MAX_RETRIES = 2
RETRY_BACKOFF_FACTOR = 0.5
MAX_RETRY_AFTER_SECONDS = 5.0
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

EmbeddingTaskType = Literal["RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY"]


def get_embedding_identity(settings: Settings) -> str:
    """Return the canonical compatibility identity for the active embedding configuration."""
    if settings.ai_embedding_provider == "gemini":
        return f"gemini:{settings.gemini_embedding_model}:dim={EMBEDDING_DIMENSIONS}"
    return settings.ollama_embedding_model


def _parse_retry_after_seconds(response: httpx.Response) -> float | None:
    raw = response.headers.get("Retry-After")
    if not raw:
        return None
    try:
        delay = float(raw.strip())
    except ValueError:
        return None
    if not math.isfinite(delay) or delay < 0.0:
        return None
    return min(delay, MAX_RETRY_AFTER_SECONDS)


def _is_permanent_http_error(status_code: int, body_text: str) -> bool:
    if status_code in (400, 401, 403, 404):
        return True
    if status_code == 429:
        lower = body_text.lower()
        return any(term in lower for term in ("daily", "per_day", "per day", "quota exceeded"))
    return False


def _validate_vector(vector: object, index: int) -> list[float]:
    if not isinstance(vector, list) or len(vector) != EMBEDDING_DIMENSIONS:
        actual_dims = len(vector) if isinstance(vector, list) else 0
        raise EmbeddingResponseError(
            f"Expected {EMBEDDING_DIMENSIONS} dimensions for embedding {index}, got {actual_dims}."
        )
    if not all(isinstance(val, (int, float)) and math.isfinite(val) for val in vector):
        raise EmbeddingResponseError(
            f"Embedding at index {index} contains non-finite or non-numeric values."
        )
    return [float(val) for val in vector]


def _normalize_l2(vector: list[float], index: int) -> list[float]:
    norm = math.sqrt(sum(val * val for val in vector))
    if not math.isfinite(norm) or norm <= 0.0:
        raise EmbeddingResponseError(f"Embedding at index {index} has zero or non-finite norm.")
    return [val / norm for val in vector]


async def _embed_batch_ollama(
    batch: list[str],
    settings: Settings,
    client: httpx.AsyncClient,
) -> list[list[float]]:
    """Generate embeddings for a single batch via Ollama with bounded retries."""
    url = f"{settings.ollama_base_url.rstrip('/')}/api/embed"
    payload = {
        "model": settings.ollama_embedding_model,
        "input": batch,
        "truncate": True,
    }

    response: httpx.Response | None = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            response = await client.post(url, json=payload)
            response.raise_for_status()
            break
        except (httpx.ConnectTimeout, httpx.ReadTimeout, httpx.ConnectError) as exc:
            if attempt < MAX_RETRIES:
                await asyncio.sleep(RETRY_BACKOFF_FACTOR * (2**attempt))
                continue
            if isinstance(exc, httpx.TimeoutException):
                raise EmbeddingTimeoutError("Ollama embedding request timed out.") from exc
            raise EmbeddingConnectionError(
                f"Could not connect to Ollama at {settings.ollama_base_url}."
            ) from exc
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (502, 503, 504) and attempt < MAX_RETRIES:
                await asyncio.sleep(RETRY_BACKOFF_FACTOR * (2**attempt))
                continue
            raise EmbeddingResponseError(
                f"Ollama returned HTTP {exc.response.status_code}: {exc.response.text}"
            ) from exc
        except httpx.HTTPError as exc:
            raise EmbeddingResponseError(f"HTTP error communicating with Ollama: {exc}") from exc

    if response is None:
        raise EmbeddingResponseError("Failed to receive response from Ollama.")

    try:
        data = response.json()
        raw_embeddings = data["embeddings"]
    except Exception as exc:
        raise EmbeddingResponseError("Invalid response structure from Ollama.") from exc

    if not isinstance(raw_embeddings, list) or len(raw_embeddings) != len(batch):
        actual_len = len(raw_embeddings) if isinstance(raw_embeddings, list) else 0
        raise EmbeddingResponseError(f"Expected {len(batch)} embeddings, got {actual_len}.")

    return [_validate_vector(vec, idx) for idx, vec in enumerate(raw_embeddings)]


async def _embed_batch_gemini(
    batch: list[str],
    settings: Settings,
    client: httpx.AsyncClient,
    task_type: EmbeddingTaskType,
    deadline_monotonic: float | None = None,
) -> list[list[float]]:
    """Generate L2-normalized 1024-dim embeddings via Gemini batchEmbedContents."""
    api_key = (settings.gemini_api_key or "").strip()
    if not api_key:
        raise EmbeddingResponseError("Gemini API key is not configured.")

    effective_deadline = (
        deadline_monotonic
        if deadline_monotonic is not None
        else time.monotonic() + settings.ai_request_timeout_seconds
    )

    model_name = settings.gemini_embedding_model.strip()
    url = f"{GEMINI_API_BASE}/{model_name}:batchEmbedContents"
    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
    }
    payload = {
        "requests": [
            {
                "model": f"models/{model_name}",
                "content": {"parts": [{"text": text}]},
                "taskType": task_type,
                "outputDimensionality": EMBEDDING_DIMENSIONS,
            }
            for text in batch
        ]
    }

    response: httpx.Response | None = None
    for attempt in range(MAX_RETRIES + 1):
        remaining = effective_deadline - time.monotonic()
        if remaining <= 0.0:
            raise EmbeddingTimeoutError("Gemini embedding operation exceeded its deadline.")

        request_timeout = min(settings.ai_request_timeout_seconds, remaining)
        try:
            response = await client.post(
                url,
                json=payload,
                headers=headers,
                timeout=request_timeout,
            )
            response.raise_for_status()
            break
        except (httpx.ConnectTimeout, httpx.ReadTimeout, httpx.ConnectError) as exc:
            remaining_after = effective_deadline - time.monotonic()
            delay = RETRY_BACKOFF_FACTOR * (2**attempt)
            if attempt < MAX_RETRIES and remaining_after > delay + 0.5:
                await asyncio.sleep(delay)
                continue
            if isinstance(exc, httpx.TimeoutException) or remaining_after <= 0.0:
                raise EmbeddingTimeoutError("Gemini embedding request timed out.") from exc
            raise EmbeddingConnectionError("Could not connect to Gemini embedding API.") from exc
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            body_text = exc.response.text or ""
            remaining_after = effective_deadline - time.monotonic()
            delay = _parse_retry_after_seconds(exc.response)
            if delay is None:
                delay = RETRY_BACKOFF_FACTOR * (2**attempt)
            if (
                not _is_permanent_http_error(status_code, body_text)
                and status_code in (429, 502, 503, 504)
                and attempt < MAX_RETRIES
                and remaining_after > delay + 0.5
            ):
                await asyncio.sleep(delay)
                continue
            if status_code in (401, 403):
                raise EmbeddingResponseError(
                    "Gemini embedding authentication failed. Check GEMINI_API_KEY."
                ) from exc
            if status_code == 429:
                raise EmbeddingResponseError(
                    "Gemini embedding rate limit or quota exceeded."
                ) from exc
            raise EmbeddingResponseError(
                f"Gemini embedding API returned HTTP {status_code}."
            ) from exc
        except httpx.HTTPError as exc:
            raise EmbeddingResponseError(
                f"HTTP error communicating with Gemini embedding API: {type(exc).__name__}"
            ) from exc

    if response is None:
        raise EmbeddingResponseError("Failed to receive response from Gemini embedding API.")

    try:
        data = response.json()
        raw_items = data["embeddings"]
    except Exception as exc:
        raise EmbeddingResponseError(
            "Invalid response structure from Gemini embedding API."
        ) from exc

    if not isinstance(raw_items, list) or len(raw_items) != len(batch):
        actual_len = len(raw_items) if isinstance(raw_items, list) else 0
        raise EmbeddingResponseError(
            f"Expected {len(batch)} embeddings from Gemini, got {actual_len}."
        )

    normalized_vectors: list[list[float]] = []
    for idx, item in enumerate(raw_items):
        if not isinstance(item, dict) or "values" not in item:
            raise EmbeddingResponseError(f"Missing 'values' in Gemini embedding at index {idx}.")
        validated = _validate_vector(item["values"], idx)
        # gemini-embedding-001 at <3072 dimensions is not auto-normalized by the API.
        normalized_vectors.append(_normalize_l2(validated, idx))

    return normalized_vectors


async def _embed_batch(
    batch: list[str],
    settings: Settings,
    client: httpx.AsyncClient,
    task_type: EmbeddingTaskType = "RETRIEVAL_DOCUMENT",
    deadline_monotonic: float | None = None,
) -> list[list[float]]:
    if settings.ai_embedding_provider == "gemini":
        return await _embed_batch_gemini(
            batch=batch,
            settings=settings,
            client=client,
            task_type=task_type,
            deadline_monotonic=deadline_monotonic,
        )
    return await _embed_batch_ollama(batch=batch, settings=settings, client=client)


async def embed_chunks(
    contents: list[str],
    settings: Settings,
    http_client: httpx.AsyncClient | None = None,
    batch_size: int = DEFAULT_BATCH_SIZE,
    task_type: EmbeddingTaskType = "RETRIEVAL_DOCUMENT",
    deadline_monotonic: float | None = None,
) -> list[list[float]]:
    """Generate embeddings for source-code strings using the configured provider."""
    if not contents:
        return []

    client = http_client or get_http_client()
    effective_batch_size = max(1, batch_size)
    if settings.ai_embedding_provider == "gemini":
        effective_batch_size = min(effective_batch_size, GEMINI_MAX_BATCH_SIZE)

    effective_deadline = deadline_monotonic
    if settings.ai_embedding_provider == "gemini" and effective_deadline is None:
        effective_deadline = time.monotonic() + settings.ai_request_timeout_seconds

    all_embeddings: list[list[float]] = []
    for i in range(0, len(contents), effective_batch_size):
        batch = contents[i : i + effective_batch_size]
        batch_embeddings = await _embed_batch(
            batch=batch,
            settings=settings,
            client=client,
            task_type=task_type,
            deadline_monotonic=effective_deadline,
        )
        all_embeddings.extend(batch_embeddings)

    return all_embeddings


async def embed_query(
    query: str,
    settings: Settings,
    http_client: httpx.AsyncClient | None = None,
    deadline_monotonic: float | None = None,
) -> list[float]:
    """Generate a single query embedding using RETRIEVAL_QUERY task semantics."""
    vectors = await embed_chunks(
        contents=[query],
        settings=settings,
        http_client=http_client,
        batch_size=1,
        task_type="RETRIEVAL_QUERY",
        deadline_monotonic=deadline_monotonic,
    )
    return vectors[0]
