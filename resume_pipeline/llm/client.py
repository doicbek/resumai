"""OpenAI API wrapper: single entry point, retries, exponential backoff, timeout, JSON enforcement."""

import json
import time
from typing import Any

from openai import OpenAI

from resume_pipeline.utils.logging import get_logger

logger = get_logger(__name__)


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
) -> str:
    """
    Call OpenAI chat completion. Returns the content string.
    Uses exponential backoff on retries. Raises LLMClientError on timeout or invalid response.
    """
    client = OpenAI()
    if response_format is None:
        response_format = {"type": "json_object"}

    last_error: Exception | None = None
    for attempt in range(max_retries):
        try:
            start = time.perf_counter()
            resp = client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.0,
                response_format=response_format,
                timeout=timeout_seconds,
            )
            duration_ms = (time.perf_counter() - start) * 1000
            content = resp.choices[0].message.content
            if content is None:
                raise LLMClientError("Empty content in completion response")
            logger.info(
                "llm_completion",
                extra={
                    "step": "llm",
                    "duration": f"{duration_ms:.0f}ms",
                    "model": model,
                    "attempt": attempt + 1,
                },
            )
            return content
        except Exception as e:  # noqa: BLE001
            last_error = e
            if attempt < max_retries - 1:
                wait = 2**attempt
                logger.warning(
                    "llm_retry",
                    extra={"step": "llm", "attempt": attempt + 1, "wait_sec": wait, "error": str(e)},
                )
                time.sleep(wait)
            else:
                logger.error(
                    "llm_failed",
                    extra={"step": "llm", "error": str(e)},
                )
                raise LLMClientError(f"LLM call failed after {max_retries} attempts: {e}") from e

    raise LLMClientError(f"LLM call failed: {last_error}") from last_error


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
        logger.error("llm_json_parse_failed", extra={"step": "llm", "raw_preview": content[:500]})
        raise LLMClientError(f"LLM response was not valid JSON: {e}") from e
