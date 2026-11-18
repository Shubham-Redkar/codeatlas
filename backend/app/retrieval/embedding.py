import httpx

from ..core.config import Settings
from ..core.exceptions import (
    EmbeddingConnectionError,
    EmbeddingResponseError,
    EmbeddingTimeoutError,
)

EMBEDDING_DIMENSIONS = 1024

_EMBED_TIMEOUT = httpx.Timeout(
    connect=5.0,
    read=120.0,
    write=10.0,
    pool=5.0,
)


async def embed_chunks(
    contents: list[str],
    settings: Settings,
) -> list[list[float]]:
    """
    Generate embeddings for a list of source-code strings via Ollama.

    Returns one float vector per input string in the same order.
    Returns an empty list for empty input without making an HTTP request.
    """
    if not contents:
        return []

    url = f"{settings.ollama_base_url.rstrip('/')}/api/embed"
    payload = {
        "model": settings.ollama_embedding_model,
        "input": contents,
        "truncate": True,
    }

    try:
        async with httpx.AsyncClient(timeout=_EMBED_TIMEOUT) as client:
            response = await client.post(url, json=payload)
            response.raise_for_status()
    except httpx.ConnectError as exc:
        raise EmbeddingConnectionError(
            f"Could not connect to Ollama at {settings.ollama_base_url}."
        ) from exc
    except httpx.TimeoutException as exc:
        raise EmbeddingTimeoutError("Ollama embedding request timed out.") from exc
    except httpx.HTTPStatusError as exc:
        raise EmbeddingResponseError(
            f"Ollama returned HTTP {exc.response.status_code}: {exc.response.text}"
        ) from exc
    except httpx.HTTPError as exc:
        raise EmbeddingResponseError(f"HTTP error communicating with Ollama: {exc}") from exc

    try:
        data = response.json()
        embeddings: list[list[float]] = data["embeddings"]
    except Exception as exc:
        raise EmbeddingResponseError("Invalid response structure from Ollama.") from exc

    if len(embeddings) != len(contents):
        raise EmbeddingResponseError(f"Expected {len(contents)} embeddings, got {len(embeddings)}.")

    for index, vector in enumerate(embeddings):
        if len(vector) != EMBEDDING_DIMENSIONS:
            raise EmbeddingResponseError(
                f"Expected {EMBEDDING_DIMENSIONS} dimensions for embedding {index}, "
                f"got {len(vector)}."
            )

    return embeddings
