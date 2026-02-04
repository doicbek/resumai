"""Generate ResumeDiff from JobRequirements and resume text via LLM."""

from resume_pipeline.config import Settings
from resume_pipeline.llm.client import LLMClientError, completion_json
from resume_pipeline.llm.prompts import DIFF_SYSTEM, diff_user
from resume_pipeline.models import JobRequirements, ResumeDiff


def generate_diff(requirements: JobRequirements, resume_text: str, config: Settings) -> ResumeDiff | None:
    """
    Call LLM to produce a ResumeDiff. Returns None on failure; raises on parse error with context.
    """
    job_json = requirements.model_dump_json(indent=0)
    messages = [
        {"role": "system", "content": DIFF_SYSTEM},
        {"role": "user", "content": diff_user(job_json, resume_text)},
    ]
    try:
        data = completion_json(
            messages,
            model=config.OPENAI_MODEL,
            timeout_seconds=config.OPENAI_TIMEOUT_SECONDS,
            max_retries=config.OPENAI_MAX_RETRIES,
        )
        return ResumeDiff.model_validate(data)
    except LLMClientError:
        raise
    except Exception as e:
        raise RuntimeError(
            f"Diff generation failed: could not parse response into ResumeDiff. {e}"
        ) from e
