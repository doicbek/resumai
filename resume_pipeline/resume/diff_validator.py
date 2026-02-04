"""Safety audit: ensure ResumeDiff does not introduce fabricated experience."""

from resume_pipeline.config import Settings
from resume_pipeline.llm.client import completion_json
from resume_pipeline.llm.prompts import VALIDATION_SYSTEM, validation_user
from resume_pipeline.models import ResumeDiff, ValidationResult


class UnsafeDiffError(Exception):
    """Raised when the diff is not safe (fabricated content detected)."""

    def __init__(self, issues: list[str]):
        self.issues = issues
        super().__init__(f"Unsafe diff: {issues}")


def validate_diff(original_resume_text: str, diff: ResumeDiff, config: Settings) -> None:
    """
    Call LLM to audit the diff. Raises UnsafeDiffError if safe is False.
    Does not auto-fix; pipeline should abort.
    """
    # Send relevant part of resume (e.g. experience + skills) plus full diff
    snippet = original_resume_text[:12000] if len(original_resume_text) > 12000 else original_resume_text
    diff_json = diff.model_dump_json(indent=0)
    messages = [
        {"role": "system", "content": VALIDATION_SYSTEM},
        {"role": "user", "content": validation_user(snippet, diff_json)},
    ]
    data = completion_json(
        messages,
        model=config.OPENAI_MODEL,
        timeout_seconds=config.OPENAI_TIMEOUT_SECONDS,
        max_retries=config.OPENAI_MAX_RETRIES,
    )
    result = ValidationResult.model_validate(data)
    if not result.safe:
        raise UnsafeDiffError(result.issues)
