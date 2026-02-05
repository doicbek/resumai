"""Two-agent discussion (hiring manager + personal manager) and synthesis into ResumeDiff; shorten."""

from resume_pipeline.config import Settings
from resume_pipeline.llm.client import LLMClientError, completion_json, completion_text
from resume_pipeline.llm.prompts import (
    HIRING_MANAGER_SYSTEM,
    PERSONAL_MANAGER_SYSTEM,
    SHORTEN_SYSTEM,
    SYNTHESIZE_EDITS_SYSTEM,
    hiring_manager_user,
    personal_manager_user,
    shorten_user,
    synthesize_edits_user,
)
from resume_pipeline.models import ResumeDiff


def _priority_keywords_from_requirements(requirements) -> list[str]:
    """Build a deduplicated list of important keywords (for copy naming / keyword highlight)."""
    if requirements is None:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for s in (getattr(requirements, "must_have_skills", None) or []) + (
        getattr(requirements, "keywords", None) or []
    ):
        t = (s or "").strip()
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out


def run_discussion(
    job_description: str,
    resume_text: str,
    additional_skills_text: str,
    config: Settings,
) -> list[tuple[str, str]]:
    """
    Run a two-agent discussion: Hiring Manager critiques the resume for the job;
    Personal Manager (with resume + additional skills) responds with what is reasonable to claim.
    Returns a list of (role_name, content) e.g. [("Hiring Manager", "..."), ("Personal Manager", "...")].
    """
    transcript: list[tuple[str, str]] = []

    # Turn 1: Hiring Manager critiques the resume from job description POV (free-form text)
    hm_messages = [
        {"role": "system", "content": HIRING_MANAGER_SYSTEM},
        {"role": "user", "content": hiring_manager_user(job_description, resume_text)},
    ]
    try:
        hm_content = completion_text(
            hm_messages,
            model=config.OPENAI_MODEL,
            timeout_seconds=config.OPENAI_TIMEOUT_SECONDS,
            max_retries=config.OPENAI_MAX_RETRIES,
        )
    except LLMClientError:
        raise
    except Exception as e:
        raise RuntimeError(f"Hiring manager step failed: {e}") from e
    transcript.append(("Hiring Manager", (hm_content or "").strip()))

    # Turn 2: Personal Manager responds (resume + additional skills + HM critique; free-form text)
    pm_messages = [
        {"role": "system", "content": PERSONAL_MANAGER_SYSTEM},
        {
            "role": "user",
            "content": personal_manager_user(
                resume_text, additional_skills_text, transcript[-1][1]
            ),
        },
    ]
    try:
        pm_content = completion_text(
            pm_messages,
            model=config.OPENAI_MODEL,
            timeout_seconds=config.OPENAI_TIMEOUT_SECONDS,
            max_retries=config.OPENAI_MAX_RETRIES,
        )
    except LLMClientError:
        raise
    except Exception as e:
        raise RuntimeError(f"Personal manager step failed: {e}") from e
    transcript.append(("Personal Manager", (pm_content or "").strip()))

    return transcript


def _format_transcript(transcript: list[tuple[str, str]]) -> str:
    """Format discussion transcript as a single string for the synthesis step."""
    return "\n\n".join(
        f"**{role}:**\n{content}" for role, content in transcript
    )


def synthesize_edits(
    conversation_transcript: str,
    resume_text: str,
    job_description: str,
    config: Settings,
    *,
    validation_feedback: list[str] | None = None,
) -> ResumeDiff | None:
    """
    Synthesize the hiring manager / personal manager discussion into a concrete ResumeDiff (edits).
    If validation_feedback is provided, the prompt is augmented so the model avoids those issues.
    Returns ResumeDiff or None on failure.
    """
    user_content = synthesize_edits_user(
        conversation_transcript, resume_text, job_description
    )
    if validation_feedback:
        user_content += "\n\nA previous edit proposal was rejected by the safety auditor. Avoid the following and output a NEW edit proposal (same JSON format). You must still propose specific edits (modify_bullets and/or delete_bullets):\n"
        user_content += "\n".join(f"- {issue}" for issue in validation_feedback)
    messages = [
        {"role": "system", "content": SYNTHESIZE_EDITS_SYSTEM},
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
            f"Synthesis failed: could not parse response into ResumeDiff. {e}"
        ) from e


def generate_shorten_diff(
    resume_text: str,
    lines_to_remove: int,
    config: Settings,
    *,
    one_edit_only: bool = False,
) -> ResumeDiff | None:
    """
    Call LLM to suggest edits to shorten the resume by approximately lines_to_remove lines.
    Returns a ResumeDiff with delete_bullets and/or modify_bullets (shortened); add_keywords and reorder_bullets empty.
    If one_edit_only is True, the LLM is asked to suggest exactly one edit (one delete or one shorten) per call.
    """
    user_content = shorten_user(lines_to_remove, resume_text)
    if one_edit_only:
        user_content += "\n\nSuggest exactly one edit only: either one delete_bullets entry or one modify_bullets entry (shorten one bullet). Do not suggest multiple deletions or modifications."
    user_content += "\n\nNever suggest deleting or shortening any line that is a job position (e.g. role at company, dates) or an education entry (degree, school, certification). Only suggest edits in the intro/summary section before the experience and education sections."
    messages = [
        {"role": "system", "content": SHORTEN_SYSTEM},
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
            f"Shorten diff generation failed: could not parse response into ResumeDiff. {e}"
        ) from e
