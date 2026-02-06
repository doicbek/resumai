"""Two-agent discussion (hiring manager + personal manager) and synthesis into ResumeDiff; shorten."""

from resume_pipeline.config import Settings
from resume_pipeline.llm.client import LLMClientError, completion_json, completion_text
from resume_pipeline.llm.prompts import (
    EXTRACT_RECOMMENDATIONS_SYSTEM,
    HIRING_MANAGER_SYSTEM,
    PERSONAL_MANAGER_SYSTEM,
    SHORTEN_SYSTEM,
    SYNTHESIZE_EDITS_SYSTEM,
    SYNTHESIZE_SINGLE_RECOMMENDATION_SYSTEM,
    extract_recommendations_user,
    hiring_manager_user,
    personal_manager_user,
    shorten_user,
    synthesize_edits_user,
    synthesize_single_recommendation_user,
)
from resume_pipeline.models import ModifyBullet, ResumeDiff


def _strip_bold_from_diff(diff: ResumeDiff) -> ResumeDiff:
    """Remove any bold/emphasis markers from modify_bullets.rewrite; highlighter handles bold."""
    from resume_pipeline.resume.google_docs_editor import _strip_bold_markers
    if not diff.modify_bullets:
        return diff
    new_mods = [
        ModifyBullet(original=m.original, rewrite=_strip_bold_markers(m.rewrite), reason=m.reason or "")
        for m in diff.modify_bullets
    ]
    return ResumeDiff(
        add_keywords=diff.add_keywords,
        modify_bullets=new_mods,
        delete_bullets=diff.delete_bullets,
        reorder_bullets=diff.reorder_bullets,
    )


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


def _format_requirements_for_hm(requirements) -> str:
    """Format extracted job requirements for the hiring manager (order = decreasing weight)."""
    if requirements is None:
        return ""
    lines: list[str] = []
    for field in (
        "must_have_skills",
        "nice_to_have_skills",
        "keywords",
        "responsibilities",
        "role",
        "company",
        "seniority",
        "domain",
    ):
        val = getattr(requirements, field, None)
        if val is None:
            continue
        if isinstance(val, list):
            lines.append(f"{field}: " + ", ".join(str(v).strip() for v in val if v))
        else:
            s = str(val).strip()
            if s:
                lines.append(f"{field}: {s}")
    return "\n".join(lines) if lines else ""


def run_discussion(
    job_description: str,
    resume_text: str,
    additional_skills_text: str,
    config: Settings,
    *,
    requirements=None,
) -> list[tuple[str, str]]:
    """
    Run a two-turn discussion:
    1) Hiring Manager critiques the resume for the job.
    2) Personal Manager responds with what is reasonable to claim (resume + skills).
    Returns a list of (role_name, content).
    """
    transcript: list[tuple[str, str]] = []

    # Turn 1: Hiring Manager critiques the resume (structured requirements + raw job description)
    structured_req = _format_requirements_for_hm(requirements)
    hm_messages = [
        {"role": "system", "content": HIRING_MANAGER_SYSTEM},
        {
            "role": "user",
            "content": hiring_manager_user(job_description, resume_text, structured_req),
        },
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


def extract_recommendations(
    personal_manager_response: str,
    config: Settings,
) -> list[str]:
    """
    Extract a list of individual recommendations from the PM's response.
    Returns a list of strings; each string is one recommendation to implement.
    """
    if not (personal_manager_response or "").strip():
        return []
    messages = [
        {"role": "system", "content": EXTRACT_RECOMMENDATIONS_SYSTEM},
        {"role": "user", "content": extract_recommendations_user(personal_manager_response)},
    ]
    try:
        data = completion_json(
            messages,
            model=config.OPENAI_MODEL,
            timeout_seconds=config.OPENAI_TIMEOUT_SECONDS,
            max_retries=config.OPENAI_MAX_RETRIES,
        )
        recs = data.get("recommendations")
        if isinstance(recs, list):
            return [str(r).strip() for r in recs if r and str(r).strip()]
        return []
    except (LLMClientError, Exception):
        return []


def synthesize_single_recommendation(
    recommendation: str,
    resume_text: str,
    job_description: str,
    config: Settings,
) -> ResumeDiff | None:
    """
    For one PM recommendation, find the best place in the document and produce
    the minimal ResumeDiff for that single change.
    """
    if not (recommendation or "").strip():
        return None
    user_content = synthesize_single_recommendation_user(
        recommendation, resume_text, job_description
    )
    messages = [
        {"role": "system", "content": SYNTHESIZE_SINGLE_RECOMMENDATION_SYSTEM},
        {"role": "user", "content": user_content},
    ]
    try:
        data = completion_json(
            messages,
            model=config.OPENAI_MODEL,
            timeout_seconds=config.OPENAI_TIMEOUT_SECONDS,
            max_retries=config.OPENAI_MAX_RETRIES,
        )
        diff = ResumeDiff.model_validate(data)
        return _strip_bold_from_diff(diff)
    except (LLMClientError, Exception):
        return None


def synthesize_edits(
    transcript: list[tuple[str, str]],
    resume_text: str,
    job_description: str,
    config: Settings,
    *,
    validation_feedback: list[str] | None = None,
) -> ResumeDiff | None:
    """
    Synthesize the Personal Manager's final response into a concrete ResumeDiff (edits).
    Uses only the PM's final (refined) list; relevance is evaluated against the job description.
    If validation_feedback is provided, the prompt is augmented so the model avoids those issues.
    Returns ResumeDiff or None on failure.
    """
    # Last turn is always Personal Manager refine
    personal_manager_final = (transcript[-1][1] or "").strip() if transcript else ""
    user_content = synthesize_edits_user(
        personal_manager_final, resume_text, job_description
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
        diff = ResumeDiff.model_validate(data)
        return _strip_bold_from_diff(diff)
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
        diff = ResumeDiff.model_validate(data)
        return _strip_bold_from_diff(diff)
    except LLMClientError:
        raise
    except Exception as e:
        raise RuntimeError(
            f"Shorten diff generation failed: could not parse response into ResumeDiff. {e}"
        ) from e
