"""OpenAI API wrapper: single entry point, retries, exponential backoff, timeout, JSON enforcement."""

import json
import time
from typing import Any

from openai import OpenAI


class LLMClientError(Exception):
    """Raised when the LLM client fails (timeout, non-JSON, etc.)."""

    pass


def completion(
    messages: list[dict[str, str]],
    *,
    model: str,
    timeout_seconds: int,
    max_retries: int = 3,
    response_format: dict[str, str] | None = None,
    require_json: bool = True,
) -> str:
    """
    Call OpenAI chat completion. Returns the content string.
    Uses exponential backoff on retries. Raises LLMClientError on timeout or invalid response.
    If require_json is False, response is returned as plain text (no JSON enforcement).
    """
    client = OpenAI()
    if response_format is None:
        response_format = {"type": "json_object"} if require_json else None

    last_error: Exception | None = None
    for attempt in range(max_retries):
        try:
            start = time.perf_counter()
            kwargs = dict(
                model=model,
                messages=messages,
                temperature=0.0,
                timeout=timeout_seconds,
            )
            if response_format is not None:
                kwargs["response_format"] = response_format
            resp = client.chat.completions.create(**kwargs)
            duration_ms = (time.perf_counter() - start) * 1000
            content = resp.choices[0].message.content
            if content is None:
                raise LLMClientError("Empty content in completion response")
            return content
        except Exception as e:  # noqa: BLE001
            last_error = e
            if attempt < max_retries - 1:
                time.sleep(2**attempt)
            else:
                raise LLMClientError(f"LLM call failed after {max_retries} attempts: {e}") from e

    raise LLMClientError(f"LLM call failed: {last_error}") from last_error


def completion_text(
    messages: list[dict[str, str]],
    *,
    model: str,
    timeout_seconds: int,
    max_retries: int = 3,
) -> str:
    """Call completion and return raw content (no JSON parsing). For free-form agent responses."""
    return completion(
        messages,
        model=model,
        timeout_seconds=timeout_seconds,
        max_retries=max_retries,
        require_json=False,
    )


def completion_json(
    messages: list[dict[str, str]],
    *,
    model: str,
    timeout_seconds: int,
    max_retries: int = 3,
) -> dict[str, Any]:
    """Same as completion but parses response as JSON. Raises if not valid JSON."""
    content = completion(
        messages,
        model=model,
        timeout_seconds=timeout_seconds,
        max_retries=max_retries,
        response_format={"type": "json_object"},
    )
    try:
        return json.loads(content)
    except json.JSONDecodeError as e:
        raise LLMClientError(f"LLM response was not valid JSON: {e}") from e
