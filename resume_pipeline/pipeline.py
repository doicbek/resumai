"""Pipeline orchestration: scrape -> extract -> copy -> load -> diff -> validate -> apply -> export PDF."""

import time
from pathlib import Path

from resume_pipeline.config import get_config
from resume_pipeline.llm.client import LLMClientError, completion_json
from resume_pipeline.llm.prompts import EXTRACTION_SYSTEM, extraction_user
from resume_pipeline.models import JobRequirements
from resume_pipeline.scraping.job_scraper import ScrapeError, scrape_job_posting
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
    """Context manager to log step duration."""

    class _Timed:
        def __enter__(self):
            self.start = time.perf_counter()
            logger.info("step_start", extra={"step": step_name})
            return self

        def __exit__(self, *args):
            duration_ms = (time.perf_counter() - self.start) * 1000
            logger.info("step_end", extra={"step": step_name, "duration": f"{duration_ms:.0f}ms"})

    return _Timed()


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
        with _timed_step("copy_doc"):
            copy_id = _create_resume_copy(config.RESUME_DOC_ID)
            if not copy_id:
                raise PipelineError("copy_doc", "Failed to create copy of resume Doc")
    else:
        copy_id = config.RESUME_DOC_ID  # Use original for load in dry-run

    # 4. Load resume (from copy or original if dry-run)
    with _timed_step("load_resume"):
        resume_data = _load_resume_content(copy_id)
        if not resume_data:
            raise PipelineError("load_resume", "Failed to load resume content from copy")

    # 5. Generate diff
    with _timed_step("diff_gen"):
        from resume_pipeline.resume.diff_generator import generate_diff

        diff = generate_diff(requirements, resume_data["text"], config=config)
        if diff is None:
            raise PipelineError("diff_gen", "Diff generation failed")

    # 6. Validate diff
    with _timed_step("validate"):
        from resume_pipeline.resume.diff_validator import validate_diff

        try:
            validate_diff(resume_data["text"], diff, config=config)
        except Exception as e:
            raise PipelineError("validate", str(e)) from e

    # 7. Apply edits to copy (or dry-run)
    with _timed_step("apply_edits"):
        if dry_run:
            logger.info("dry_run_skip_apply", extra={"step": "apply_edits"})
        else:
            _apply_diff_to_doc(copy_id, diff, resume_data)

    if dry_run:
        return "(dry-run; no PDF written)"

    # 8. Export PDF
    with _timed_step("export_pdf"):
        out_path = output_path or "output/tailored_resume.pdf"
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        _export_pdf(copy_id, out_path)

    return out_path


def _create_resume_copy(source_doc_id: str) -> str:
    """Create a copy of the resume Doc via Drive API. Returns the new file id."""
    from resume_pipeline.resume.google_docs_editor import create_resume_copy

    return create_resume_copy(source_doc_id)


def _load_resume_content(doc_id: str) -> dict | None:
    """Load resume content and bold metadata from the Doc. Returns dict with 'text' and optional 'bold_metadata'."""
    from resume_pipeline.resume.google_docs_editor import load_resume_content

    return load_resume_content(doc_id)


def _apply_diff_to_doc(doc_id: str, diff: object, resume_data: dict) -> None:
    """Apply ResumeDiff to the document (copy)."""
    from resume_pipeline.resume.google_docs_editor import apply_diff

    apply_diff(doc_id, diff, resume_data, dry_run=False)


def _export_pdf(doc_id: str, output_path: str) -> None:
    """Export the Doc to PDF at output_path."""
    from resume_pipeline.resume.google_docs_editor import export_to_pdf

    export_to_pdf(doc_id, output_path)
