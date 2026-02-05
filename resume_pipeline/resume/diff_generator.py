"""Generate ResumeDiff from JobRequirements and resume text via LLM."""

from resume_pipeline.config import Settings
from resume_pipeline.llm.client import LLMClientError, completion_json
from resume_pipeline.llm.prompts import DIFF_SYSTEM, SHORTEN_SYSTEM, diff_user, shorten_user
from resume_pipeline.models import JobRequirements, ResumeDiff


def _priority_keywords_from_requirements(requirements: JobRequirements) -> list[str]:
    """Build a deduplicated list of the most important keywords to incorporate (must-haves first, then keywords)."""
    seen: set[str] = set()
    out: list[str] = []
    for s in (requirements.must_have_skills or []) + (requirements.keywords or []):
        t = (s or "").strip()
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out


def generate_diff(requirements: JobRequirements, resume_text: str, config: Settings) -> ResumeDiff | None:
    """
    Call LLM to produce a ResumeDiff. Returns None on failure; raises on parse error with context.
    Injects priority keywords (must_have_skills + keywords) so the model tries harder to incorporate them.
    """
    job_json = requirements.model_dump_json(indent=0)
    priority = _priority_keywords_from_requirements(requirements)
    user_content = diff_user(job_json, resume_text)
    if priority:
        user_content += "\n\nPriority keywords to incorporate (weave as many as possible into intro and experience bullets, rephrasing where needed): " + ", ".join(priority[:25])
    messages = [
        {"role": "system", "content": DIFF_SYSTEM},
        {"role": "user", "content": user_content},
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


def generate_shorten_diff(resume_text: str, lines_to_remove: int, config: Settings) -> ResumeDiff | None:
    """
    Call LLM to suggest edits to shorten the resume by approximately lines_to_remove lines.
    Returns a ResumeDiff with delete_bullets and/or modify_bullets (shortened); add_keywords and reorder_bullets empty.
    """
    messages = [
        {"role": "system", "content": SHORTEN_SYSTEM},
        {"role": "user", "content": shorten_user(lines_to_remove, resume_text)},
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
            f"Shorten diff generation failed: could not parse response into ResumeDiff. {e}"
        ) from e
