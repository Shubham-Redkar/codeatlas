import asyncio
import math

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
MAX_RETRIES = 2
RETRY_BACKOFF_FACTOR = 0.5


async def _embed_batch(
    batch: list[str],
    settings: Settings,
    client: httpx.AsyncClient,
) -> list[list[float]]:
    """Generate embeddings for a single batch with bounded retries on transient failures."""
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
            # Retry only on transient upstream 502/503/504 errors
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
        embeddings: list[list[float]] = data["embeddings"]
    except Exception as exc:
        raise EmbeddingResponseError("Invalid response structure from Ollama.") from exc

    if not isinstance(embeddings, list) or len(embeddings) != len(batch):
        actual_len = len(embeddings) if isinstance(embeddings, list) else 0
        raise EmbeddingResponseError(f"Expected {len(batch)} embeddings, got {actual_len}.")

    for index, vector in enumerate(embeddings):
        if not isinstance(vector, list) or len(vector) != EMBEDDING_DIMENSIONS:
            actual_dims = len(vector) if isinstance(vector, list) else 0
            raise EmbeddingResponseError(
                f"Expected {EMBEDDING_DIMENSIONS} dimensions for embedding {index}, "
                f"got {actual_dims}."
            )
        if not all(isinstance(val, (int, float)) and math.isfinite(val) for val in vector):
            raise EmbeddingResponseError(
                f"Embedding at index {index} contains non-finite or non-numeric values."
            )

    return embeddings


async def embed_chunks(
    contents: list[str],
    settings: Settings,
    http_client: httpx.AsyncClient | None = None,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> list[list[float]]:
    """
    Generate embeddings for a list of source-code strings via Ollama in bounded batches.

    Returns one float vector per input string in the same order.
    Returns an empty list for empty input without making an HTTP request.
    """
    if not contents:
        return []

    client = http_client or get_http_client()
    effective_batch_size = max(1, batch_size)

    all_embeddings: list[list[float]] = []
    for i in range(0, len(contents), effective_batch_size):
        batch = contents[i : i + effective_batch_size]
        batch_embeddings = await _embed_batch(batch=batch, settings=settings, client=client)
        all_embeddings.extend(batch_embeddings)

    return all_embeddings
