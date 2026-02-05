"""Decide which keywords to bold in the intro via LLM; apply only in intro (no bold in header, experience, or education)."""

from resume_pipeline.config import Settings
from resume_pipeline.llm.client import LLMClientError, completion_json
from resume_pipeline.llm.prompts import KEYWORD_HIGHLIGHT_SYSTEM, keyword_highlight_user
from resume_pipeline.models import IntroBoldPhrases

from resume_pipeline.resume.google_docs_editor import apply_intro_bold_only, load_resume_content


def suggest_intro_bold_phrases(
    resume_text: str,
    config: Settings,
    job_description: str = "",
    priority_keywords: list[str] | None = None,
) -> list[str]:
    """
    Ask LLM which phrases to bold in the intro only (after header, before experience/education).
    Uses job_description for context. No bolding in PROFESSIONAL EXPERIENCE, EDUCATION & CERTIFICATIONS, or header.
    """
    try:
        user_content = keyword_highlight_user(resume_text, job_description)
    except TypeError:
        user_content = keyword_highlight_user(resume_text) + (
            "\n\nJob description (for context):\n" + (job_description[:8000] or "—") if job_description else ""
        )
    if priority_keywords:
        user_content += "\n\nPrefer bolding these job-relevant terms when they appear in the intro: " + ", ".join(
            priority_keywords[:20]
        )
    messages = [
        {"role": "system", "content": KEYWORD_HIGHLIGHT_SYSTEM},
        {"role": "user", "content": user_content},
    ]
    try:
        data = completion_json(
            messages,
            model=config.OPENAI_MODEL,
            timeout_seconds=config.OPENAI_TIMEOUT_SECONDS,
            max_retries=config.OPENAI_MAX_RETRIES,
        )
        result = IntroBoldPhrases.model_validate(data)
        return result.phrases or []
    except LLMClientError:
        raise
    except Exception:
        return []


def apply_keyword_highlight(
    doc_id: str,
    config: Settings,
    job_description: str = "",
    requirements=None,
) -> None:
    """
    Load doc, ask LLM which keywords to bold in the intro only (after header, before
    PROFESSIONAL EXPERIENCE and EDUCATION & CERTIFICATIONS). No bold in header, experience, or education.
    job_description is passed to the LLM for context.
    """
    data = load_resume_content(doc_id)
    if not data:
        return
    text = data.get("text", "")
    if not text.strip():
        return
    try:
        from resume_pipeline.resume.diff_generator import _priority_keywords_from_requirements
        priority = _priority_keywords_from_requirements(requirements) if requirements else None
    except Exception:
        priority = None
    phrases = suggest_intro_bold_phrases(
        text, config, job_description=job_description, priority_keywords=priority
    )
    if not phrases:
        return
    apply_intro_bold_only(doc_id, data, phrases)
