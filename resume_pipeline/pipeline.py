"""Pipeline: scrape -> extract -> copy -> load -> discussion (HM + PM) -> synthesize -> apply edits -> shorten -> highlighter (bold in intro only) -> summarize -> export PDF."""

import os
import tempfile
import time
from pathlib import Path

from resume_pipeline.config import get_config
from resume_pipeline.llm.client import LLMClientError, completion_json
from resume_pipeline.llm.prompts import EXTRACTION_SYSTEM, extraction_user
from resume_pipeline.models import JobRequirements
from resume_pipeline.scraping.job_scraper import ScrapeError, scrape_job_posting
from resume_pipeline.utils import console
from resume_pipeline.utils.logging import get_logger

logger = get_logger(__name__)


class PipelineError(Exception):
    """Raised when a pipeline step fails."""

    def __init__(self, step: str, message: str, payload: object = None):
        self.step = step
        self.message = message
        self.payload = payload
        super().__init__(f"[{step}] {message}")


def _timed_step(step_name: str):
    """Context manager for step timing (no logging)."""

    class _Timed:
        def __enter__(self):
            self.start = time.perf_counter()
            return self

        def __exit__(self, *args):
            pass

    return _Timed()


def _format_diff_summary(diff) -> str:
    """Return a short summary of the diff for user output."""
    from resume_pipeline.models import ResumeDiff

    if not isinstance(diff, ResumeDiff):
        diff = ResumeDiff.model_validate(diff) if hasattr(diff, "model_dump") else diff
    parts = []
    if diff.modify_bullets:
        parts.append(f"{len(diff.modify_bullets)} bullet(s) modified")
    if diff.add_keywords:
        parts.append(f"keywords added: {', '.join(diff.add_keywords)}")
    if diff.delete_bullets:
        parts.append(f"{len(diff.delete_bullets)} bullet(s) removed")
    if diff.reorder_bullets:
        parts.append(f"{len(diff.reorder_bullets)} bullet(s) reordered")
    if not parts:
        return "No changes applied."
    return "Summary of changes: " + "; ".join(parts) + "."


def _make_copy_name(company: str) -> str:
    """Build a unique copy name: resume_CompanyName_YYYY-MM-DD_HHMMSS."""
    import re
    from datetime import datetime

    safe = re.sub(r"[^\w\s-]", "", (company or "company").strip())[:50]
    safe = re.sub(r"[-\s]+", "_", safe).strip("_") or "company"
    now = datetime.utcnow()
    return f"resume_{safe}_{now:%Y-%m-%d}_{now:%H%M%S}"


def run_pipeline(
    job_url: str,
    *,
    dry_run: bool = False,
    output_path: str | None = None,
) -> str:
    """
    Run the full pipeline. Returns the path to the exported PDF.
    Raises PipelineError or other explicit exceptions on failure.
    """
    config = get_config()

    # 1. Scrape
    console.step("Scrape", "job posting")
    with _timed_step("scrape"):
        try:
            job_markdown = scrape_job_posting(
                job_url,
                firecrawl_api_key=config.FIRECRAWL_API_KEY,
                timeout_seconds=config.SCRAPE_TIMEOUT_SECONDS,
            )
        except ScrapeError as e:
            raise PipelineError("scrape", str(e)) from e
        if not job_markdown or len(job_markdown.strip()) < 50:
            raise PipelineError("scrape", "Scraped content too short or empty")

    # 2. Extract
    console.step("Extract", "requirements from job")
    with _timed_step("extract"):
        messages = [
            {"role": "system", "content": EXTRACTION_SYSTEM},
            {"role": "user", "content": extraction_user(job_markdown)},
        ]
        try:
            data = completion_json(
                messages,
                model=config.OPENAI_MODEL,
                timeout_seconds=config.OPENAI_TIMEOUT_SECONDS,
                max_retries=config.OPENAI_MAX_RETRIES,
            )
            requirements = JobRequirements.model_validate(data)
        except LLMClientError as e:
            raise PipelineError("extract", f"LLM call failed: {e}", payload={"raw": str(e)}) from e
        except Exception as e:
            raise PipelineError(
                "extract",
                "Structured extraction failed: could not parse JSON into JobRequirements",
                payload={"error": str(e)},
            ) from e

    # 3. Copy Doc (skip if dry_run to avoid creating a copy)
    copy_id: str | None = None
    if not dry_run:
        console.step("Copy", "resume document")
        with _timed_step("copy_doc"):
            copy_id = _create_resume_copy(
                config.RESUME_DOC_ID,
                parent_folder_id=config.GOOGLE_DRIVE_COPY_FOLDER_ID,
                copy_name=_make_copy_name(requirements.company),
            )
            if not copy_id:
                raise PipelineError("copy_doc", "Failed to create copy of resume Doc")
    else:
        copy_id = config.RESUME_DOC_ID  # Use original for load in dry-run

    # 4. Load resume (from copy or original if dry-run)
    console.step("Load", "resume content")
    with _timed_step("load_resume"):
        resume_data = _load_resume_content(copy_id)
        if not resume_data:
            raise PipelineError("load_resume", "Failed to load resume content from copy")
    original_text_for_summary = resume_data["text"]
    resume_text = resume_data["text"]

    # 5. Load additional skills file: bullet points the personal manager always has access to (ADDITIONAL_SKILLS_PATH or skills.txt / additional_skills.txt in cwd)
    additional_skills_text = _load_additional_skills(config)
    if additional_skills_text:
        console.info(f"Using additional skills list ({len(additional_skills_text)} chars) for Personal Manager.")

    # 6. Discussion: HM critique -> PM response
    console.step("Discussion", "HM critique → PM response")
    with _timed_step("discussion"):
        from resume_pipeline.resume.diff_generator import run_discussion

        transcript = run_discussion(
            job_markdown,
            resume_text,
            additional_skills_text,
            config=config,
            requirements=requirements,
        )

    # 7. Extract individual recommendations from PM response
    from resume_pipeline.resume.diff_generator import (
        extract_recommendations,
        synthesize_single_recommendation,
    )

    pm_response = (transcript[-1][1] or "").strip() if transcript else ""
    with _timed_step("extract_recommendations"):
        recommendations = extract_recommendations(pm_response, config=config)
    if not recommendations:
        recommendations = [pm_response] if pm_response else []
    console.step("Recommendations", "extracted from PM")
    console.bullet_list("Edits to apply:", recommendations)

    # 8. For each recommendation: synthesize single-item diff, find best place, apply (per-item)
    console.step("Apply edits", "synthesize and write to doc")
    with _timed_step("apply_edits"):
        if dry_run:
            for i, rec in enumerate(recommendations):
                _diff = synthesize_single_recommendation(
                    rec, resume_text, job_markdown, config=config
                )
                if _diff and (_diff.modify_bullets or _diff.delete_bullets or _diff.reorder_bullets):
                    console.diff_line(i + 1, len(recommendations), _format_diff_summary(_diff), dry_run=True)
            console.info("Would apply edits per recommendation (dry-run)")
        else:
            for i, rec in enumerate(recommendations):
                resume_data = _load_resume_content(copy_id)
                if not resume_data:
                    break
                current_text = resume_data.get("text", "")
                diff = synthesize_single_recommendation(
                    rec, current_text, job_markdown, config=config
                )
                if not diff:
                    continue
                if diff.modify_bullets or diff.delete_bullets or diff.reorder_bullets:
                    console.diff_line(i + 1, len(recommendations), _format_diff_summary(diff), dry_run=False)
                    _apply_diff_to_doc(copy_id, diff, resume_data)

    if dry_run:
        return "(dry-run; no PDF written)"

    # 9. Shorten to one page: loop — check length, one LLM edit at a time, then fallback
    console.step("Shorten", "to one page")
    with _timed_step("shorten"):
        temp_fd, temp_pdf = tempfile.mkstemp(suffix=".pdf")
        try:
            os.close(temp_fd)
            max_shorten_iterations = 15
            for _ in range(max_shorten_iterations):
                _export_pdf(copy_id, temp_pdf)
                pages = _get_pdf_page_count(temp_pdf)
                if pages <= 1:
                    break
                resume_data = _load_resume_content(copy_id)
                if not resume_data:
                    break
                shorten_diff = _generate_shorten_diff(
                    resume_data["text"],
                    lines_to_remove=1,
                    config=config,
                    one_edit_only=True,
                )
                if not shorten_diff or (
                    not shorten_diff.delete_bullets and not shorten_diff.modify_bullets
                ):
                    break
                _apply_diff_to_doc(copy_id, shorten_diff, resume_data)
            _shorten_to_one_page(copy_id, temp_pdf_path=temp_pdf)
        finally:
            if os.path.isfile(temp_pdf):
                try:
                    os.remove(temp_pdf)
                except OSError:
                    pass

    # 10. Highlighter: decide which keywords to bold in intro only (after header, before Professional Experience)
    console.step("Highlight", "keywords in intro")
    with _timed_step("highlighter"):
        _apply_keyword_highlight(copy_id, config, job_description=job_markdown, requirements=requirements)

    # 11. Summarize difference to original resume for output
    final_data = _load_resume_content(copy_id)
    final_text = (final_data or {}).get("text", "")
    if original_text_for_summary and final_text:
        summary = _summarize_resume_diff(original_text_for_summary, final_text, config)
        if summary:
            console.summary_block(summary)

    # 12. Export PDF
    console.step("Export", "PDF")
    with _timed_step("export_pdf"):
        out_path = output_path or "output/tailored_resume.pdf"
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        _export_pdf(copy_id, out_path)
    console.path_saved(out_path)

    return out_path


def _create_resume_copy(
    source_doc_id: str,
    parent_folder_id: str | None = None,
    copy_name: str | None = None,
) -> str:
    """Create a copy of the resume Doc via Drive API. Returns the new file id."""
    from resume_pipeline.resume.google_docs_editor import create_resume_copy

    return create_resume_copy(
        source_doc_id, parent_folder_id=parent_folder_id, copy_name=copy_name
    )


def _load_resume_content(doc_id: str) -> dict | None:
    """Load resume content and bold metadata from the Doc. Returns dict with 'text' and optional 'bold_metadata'."""
    from resume_pipeline.resume.google_docs_editor import load_resume_content

    return load_resume_content(doc_id)


def _load_additional_skills(config) -> str:
    """Load additional skills file (bullet points) for the personal manager. Uses ADDITIONAL_SKILLS_PATH if set, else tries default paths. Returns content or empty string."""
    path = getattr(config, "ADDITIONAL_SKILLS_PATH", None) or ""
    path = path.strip()
    if not path:
        # Default: look for skills file in cwd so PM always has access when file exists
        for name in ("skills.txt", "additional_skills.txt"):
            p = Path(name)
            if p.is_file():
                path = str(p)
                break
        else:
            return ""
    p = Path(path)
    if not p.is_file():
        return ""
    try:
        content = p.read_text(encoding="utf-8").strip()
        logger.info("Loaded additional skills from %s (%d chars)", p, len(content))
        return content
    except Exception:
        return ""


def _apply_diff_to_doc(doc_id: str, diff: object, resume_data: dict) -> None:
    """Apply ResumeDiff to the document (copy)."""
    from resume_pipeline.resume.google_docs_editor import apply_diff

    apply_diff(doc_id, diff, resume_data, dry_run=False)




def _generate_shorten_diff(
    resume_text: str, lines_to_remove: int, config, *, one_edit_only: bool = False
):
    """Ask LLM to suggest edits to shorten the resume. Returns ResumeDiff or None."""
    from resume_pipeline.resume.diff_generator import generate_shorten_diff

    return generate_shorten_diff(
        resume_text, lines_to_remove, config, one_edit_only=one_edit_only
    )


def _shorten_to_one_page(doc_id: str, temp_pdf_path: str | None = None) -> None:
    """Shorten the Doc to one page (fallback: delete from end / Coursera line / blank lines until one page)."""
    from resume_pipeline.resume.google_docs_editor import shorten_to_one_page

    shorten_to_one_page(doc_id, temp_pdf_path=temp_pdf_path)


def _get_pdf_page_count(pdf_path: str) -> int:
    """Return number of pages in the PDF at pdf_path."""
    from resume_pipeline.resume.google_docs_editor import get_pdf_page_count

    return get_pdf_page_count(pdf_path)


def _export_pdf(doc_id: str, output_path: str) -> None:
    """Export the Doc to PDF at output_path."""
    from resume_pipeline.resume.google_docs_editor import export_to_pdf

    export_to_pdf(doc_id, output_path)


def _apply_keyword_highlight(
    doc_id: str, config, job_description: str = "", requirements=None
) -> None:
    """LLM chooses keywords to bold in intro only (after header, before experience/education); knows job description."""
    from resume_pipeline.resume.keyword_highlight import apply_keyword_highlight

    apply_keyword_highlight(
        doc_id, config, job_description=job_description, requirements=requirements
    )


def _summarize_resume_diff(original_text: str, final_text: str, config) -> str | None:
    """Return 1-2 sentence human-readable summary of changes, or None."""
    from resume_pipeline.resume.diff_summary import summarize_resume_diff

    return summarize_resume_diff(original_text, final_text, config)
