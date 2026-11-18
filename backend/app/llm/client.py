from typing import Any

import httpx

from ..core.config import Settings
from ..core.exceptions import (
    LLMConnectionError,
    LLMResponseError,
    LLMTimeoutError,
)

_CHAT_TIMEOUT = httpx.Timeout(
    connect=5.0,
    read=180.0,
    write=10.0,
    pool=5.0,
)


async def generate_chat_completion(
    messages: list[dict[str, Any]],
    settings: Settings,
    temperature: float = 0.0,
) -> str:
    """Generate a chat completion using Ollama.

    Args:
        messages: Non-empty list of message dicts with 'role' and 'content' keys.
        settings: Application settings containing Ollama configuration.
        temperature: Sampling temperature (>= 0.0). Defaults to 0.0.

    Returns:
        The generated content string from the assistant message.

    Raises:
        ValueError: If messages or temperature are invalid.
        LLMError: If communication, timeout, or response validation fails.
    """
    if not messages:
        raise ValueError("messages cannot be empty.")

    for index, msg in enumerate(messages):
        if not isinstance(msg, dict) or "role" not in msg or "content" not in msg:
            raise ValueError(
                f"Each message must be a dictionary containing 'role' and 'content' keys; "
                f"invalid message at index {index}: {msg!r}."
            )

    if not isinstance(temperature, (int, float)) or temperature < 0.0:
        raise ValueError(f"temperature must be a non-negative number, got {temperature!r}.")

    url = f"{settings.ollama_base_url.rstrip('/')}/api/chat"
    payload = {
        "model": settings.ollama_llm_model,
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": float(temperature),
        },
    }

    try:
        async with httpx.AsyncClient(timeout=_CHAT_TIMEOUT) as client:
            response = await client.post(url, json=payload)
            response.raise_for_status()
    except httpx.ConnectError as exc:
        raise LLMConnectionError(
            f"Could not connect to Ollama at {settings.ollama_base_url}."
        ) from exc
    except httpx.TimeoutException as exc:
        raise LLMTimeoutError("Ollama chat request timed out.") from exc
    except httpx.HTTPStatusError as exc:
        raise LLMResponseError(
            f"Ollama returned HTTP {exc.response.status_code}: {exc.response.text}"
        ) from exc
    except httpx.HTTPError as exc:
        raise LLMResponseError(f"HTTP error communicating with Ollama: {exc}") from exc

    try:
        data = response.json()
    except Exception as exc:
        raise LLMResponseError("Invalid JSON response from Ollama.") from exc

    if not isinstance(data, dict):
        raise LLMResponseError("Invalid response structure from Ollama: expected a JSON object.")

    message = data.get("message")
    if not isinstance(message, dict):
        raise LLMResponseError("Invalid response structure from Ollama: missing 'message' field.")

    content = message.get("content")
    if not isinstance(content, str):
        raise LLMResponseError(
            "Invalid response structure from Ollama: missing or invalid 'content' in message."
        )

    return content
