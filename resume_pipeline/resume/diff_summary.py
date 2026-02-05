"""Human-readable 1-2 sentence summary of resume changes (original vs tailored)."""

from resume_pipeline.config import Settings
from resume_pipeline.llm.client import LLMClientError, completion_json
from resume_pipeline.llm.prompts import SUMMARY_DIFF_SYSTEM, summary_diff_user
from resume_pipeline.models import DiffSummaryResult


def summarize_resume_diff(original_text: str, final_text: str, config: Settings) -> str | None:
    """Return 1-2 sentence summary of differences, or None on failure."""
    if not original_text.strip() or not final_text.strip():
        return None
    messages = [
        {"role": "system", "content": SUMMARY_DIFF_SYSTEM},
        {"role": "user", "content": summary_diff_user(original_text, final_text)},
    ]
    try:
        data = completion_json(
            messages,
            model=config.OPENAI_MODEL,
            timeout_seconds=config.OPENAI_TIMEOUT_SECONDS,
            max_retries=config.OPENAI_MAX_RETRIES,
        )
        result = DiffSummaryResult.model_validate(data)
        return (result.summary or "").strip() or None
    except (LLMClientError, Exception):
        return None
