import asyncio
import math
import time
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

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
MAX_RETRIES = 2
RETRY_BACKOFF_FACTOR = 0.5
MAX_RETRY_AFTER_SECONDS = 5.0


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
        return any(term in lower for term in ("daily", "per_day", "per day", "tpd", "rpd"))
    return False


async def _generate_ollama(
    messages: list[dict[str, Any]],
    settings: Settings,
    temperature: float,
    http_client: httpx.AsyncClient | None = None,
) -> str:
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
        if http_client is not None:
            response = await http_client.post(url, json=payload, timeout=_CHAT_TIMEOUT)
            response.raise_for_status()
        else:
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
    if not isinstance(content, str) or not content.strip():
        raise LLMResponseError(
            "Invalid response structure from Ollama: missing or invalid 'content' field."
        )

    return content


async def _generate_groq(
    messages: list[dict[str, Any]],
    settings: Settings,
    temperature: float,
    http_client: httpx.AsyncClient | None = None,
    deadline_monotonic: float | None = None,
) -> str:
    api_key = (settings.groq_api_key or "").strip()
    if not api_key:
        raise LLMResponseError("Groq API key is not configured.")

    effective_deadline = (
        deadline_monotonic
        if deadline_monotonic is not None
        else time.monotonic() + settings.ai_request_timeout_seconds
    )

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": settings.groq_llm_model.strip(),
        "messages": messages,
        "temperature": float(temperature),
        "max_completion_tokens": settings.groq_max_output_tokens,
        "reasoning_effort": "low",
        "include_reasoning": False,
    }

    response: httpx.Response | None = None
    for attempt in range(MAX_RETRIES + 1):
        remaining = effective_deadline - time.monotonic()
        if remaining <= 0.0:
            raise LLMTimeoutError("Groq reasoning operation exceeded its deadline.")

        read_timeout = min(settings.ai_request_timeout_seconds, remaining)
        timeout = httpx.Timeout(
            connect=min(5.0, remaining),
            read=read_timeout,
            write=min(10.0, remaining),
            pool=min(5.0, remaining),
        )
        try:
            if http_client is not None:
                response = await http_client.post(
                    GROQ_CHAT_URL,
                    json=payload,
                    headers=headers,
                    timeout=timeout,
                )
                response.raise_for_status()
            else:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    response = await client.post(
                        GROQ_CHAT_URL,
                        json=payload,
                        headers=headers,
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
                raise LLMTimeoutError("Groq reasoning request timed out.") from exc
            raise LLMConnectionError("Could not connect to Groq reasoning API.") from exc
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
                raise LLMResponseError("Groq authentication failed. Check GROQ_API_KEY.") from exc
            if status_code == 429:
                raise LLMResponseError("Groq rate limit or daily quota exceeded.") from exc
            raise LLMResponseError(f"Groq reasoning API returned HTTP {status_code}.") from exc
        except httpx.HTTPError as exc:
            raise LLMResponseError(
                f"HTTP error communicating with Groq reasoning API: {type(exc).__name__}"
            ) from exc

    if response is None:
        raise LLMResponseError("Failed to receive response from Groq reasoning API.")

    try:
        data = response.json()
    except Exception as exc:
        raise LLMResponseError("Invalid JSON response from Groq reasoning API.") from exc

    if not isinstance(data, dict):
        raise LLMResponseError("Invalid response structure from Groq: expected a JSON object.")

    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise LLMResponseError("Invalid response structure from Groq: missing 'choices'.")

    first_choice = choices[0]
    message = first_choice.get("message") if isinstance(first_choice, dict) else None
    if not isinstance(message, dict):
        raise LLMResponseError("Invalid response structure from Groq: missing 'message'.")

    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise LLMResponseError("Groq returned an empty or invalid assistant message.")

    return content


async def generate_chat_completion(
    messages: list[dict[str, Any]],
    settings: Settings,
    temperature: float = 0.0,
    http_client: httpx.AsyncClient | None = None,
    deadline_monotonic: float | None = None,
) -> str:
    """Generate a chat completion using the configured LLM provider (Ollama or Groq)."""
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

    if settings.ai_llm_provider == "groq":
        return await _generate_groq(
            messages=messages,
            settings=settings,
            temperature=temperature,
            http_client=http_client,
            deadline_monotonic=deadline_monotonic,
        )

    return await _generate_ollama(
        messages=messages,
        settings=settings,
        temperature=temperature,
        http_client=http_client,
    )
