"""Google Docs/Drive: copy resume, load content (with bold), apply diff, export PDF."""

import re
from typing import Any

from google.oauth2 import service_account
from googleapiclient.discovery import build

from resume_pipeline.utils.logging import get_logger

logger = get_logger(__name__)

# Scopes for Docs (read/write) and Drive (copy, export)
SCOPES = [
    "https://www.googleapis.com/auth/documents",
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/drive.file",
]


def _get_credentials():
    """Build credentials from GOOGLE_APPLICATION_CREDENTIALS."""
    import os

    path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    if not path or not os.path.isfile(path):
        raise ValueError("GOOGLE_APPLICATION_CREDENTIALS must point to a valid service account JSON file")
    return service_account.Credentials.from_service_account_file(path, scopes=SCOPES)


def _docs_service():
    return build("docs", "v1", credentials=_get_credentials())


def _drive_service():
    return build("drive", "v3", credentials=_get_credentials())


def create_resume_copy(source_doc_id: str) -> str:
    """Create a copy of the resume Doc via Drive API. Returns the new file id."""
    drive = _drive_service()
    body = {"name": "Tailored resume copy"}
    result = drive.files().copy(fileId=source_doc_id, body=body).execute()
    copy_id = result.get("id")
    if not copy_id:
        raise RuntimeError("Drive copy did not return an id")
    logger.info("resume_copy_created", extra={"step": "copy_doc", "copy_id": copy_id})
    return copy_id


def _walk_content(content: list[dict], body_start: int = 1) -> tuple[str, list[tuple[int, int, bool]]]:
    """
    Walk Docs API body.content (structural elements), return combined text and
    list of (start_index, end_index, is_bold) for each text run.
    Index 0 is reserved (newline before first char); body content usually starts at 1.
    """
    segments: list[tuple[int, int, str, bool]] = []
    for element in content:
        el = element.get("paragraph") or element.get("table") or element.get("sectionBreak") or element.get("tableOfContents")
        if element.get("paragraph"):
            para = element["paragraph"]
            elements_list = para.get("elements") or []
            for pe in elements_list:
                tr = pe.get("textRun")
                if not tr:
                    continue
                text = tr.get("content", "")
                if not text:
                    continue
                style = tr.get("textStyle") or {}
                bold = style.get("bold") is True
                start = pe.get("startIndex")
                end = pe.get("endIndex")
                if start is not None and end is not None:
                    segments.append((start, end, text, bold))
        elif element.get("table"):
            for row in element["table"].get("tableRows") or []:
                for cell in row.get("tableCells") or []:
                    for cont in cell.get("content") or []:
                        if cont.get("paragraph"):
                            for pe in cont["paragraph"].get("elements") or []:
                                tr = pe.get("textRun")
                                if not tr:
                                    continue
                                text = tr.get("content", "")
                                if not text:
                                    continue
                                bold = (tr.get("textStyle") or {}).get("bold") is True
                                start = pe.get("startIndex")
                                end = pe.get("endIndex")
                                if start is not None and end is not None:
                                    segments.append((start, end, text, bold))

    segments.sort(key=lambda x: x[0])
    full_text = "".join(s[2] for s in segments)
    bold_ranges: list[tuple[int, int, bool]] = []
    for start, end, text, bold in segments:
        bold_ranges.append((start, end, bold))
    return full_text, bold_ranges


def load_resume_content(doc_id: str) -> dict[str, Any]:
    """
    Load resume from the Doc. Returns dict with:
    - text: full plain text (for LLM and diff)
    - bold_ranges: list of (startIndex, endIndex, bold) for styling
    - doc: raw document (for index lookup when applying diff)
    - content_segments: list of (start, end, text, bold) for finding bullet positions
    """
    docs = _docs_service()
    doc = docs.documents().get(documentId=doc_id).execute()
    body = doc.get("body") or {}
    content = body.get("content") or []
    full_text, bold_ranges = _walk_content(content)
    # Build segments for position lookup
    segments: list[tuple[int, int, str, bool]] = []
    for element in content:
        if element.get("paragraph"):
            for pe in element["paragraph"].get("elements") or []:
                tr = pe.get("textRun")
                if not tr:
                    continue
                text = tr.get("content", "")
                if not text:
                    continue
                bold = (tr.get("textStyle") or {}).get("bold") is True
                start = pe.get("startIndex")
                end = pe.get("endIndex")
                if start is not None and end is not None:
                    segments.append((start, end, text, bold))
        elif element.get("table"):
            for row in element["table"].get("tableRows") or []:
                for cell in row.get("tableCells") or []:
                    for cont in cell.get("content") or []:
                        if cont.get("paragraph"):
                            for pe in cont["paragraph"].get("elements") or []:
                                tr = pe.get("textRun")
                                if not tr:
                                    continue
                                text = tr.get("content", "")
                                if not text:
                                    continue
                                bold = (tr.get("textStyle") or {}).get("bold") is True
                                start = pe.get("startIndex")
                                end = pe.get("endIndex")
                                if start is not None and end is not None:
                                    segments.append((start, end, text, bold))
    segments.sort(key=lambda x: x[0])
    return {
        "text": full_text,
        "bold_ranges": bold_ranges,
        "doc": doc,
        "content_segments": segments,
    }


def _strip_bold_markers(rewrite: str) -> str:
    """Remove ** from rewrite and return plain text."""
    return re.sub(r"\*\*(.+?)\*\*", r"\1", rewrite)


def _bold_spans_from_rewrite(rewrite: str) -> list[tuple[int, int]]:
    """Return list of (start, end) offsets in the *plain* text that should be bold (from **...**)."""
    plain = _strip_bold_markers(rewrite)
    spans: list[tuple[int, int]] = []
    for m in re.finditer(r"\*\*(.+?)\*\*", rewrite):
        # Start of this bold segment in plain text = number of chars before it in plain
        before = rewrite[: m.start()]
        plain_before = _strip_bold_markers(before)
        start = len(plain_before)
        end = start + len(m.group(1))
        spans.append((start, end))
    return spans


def _find_text_index(segments: list[tuple[int, int, str, bool]], search: str) -> tuple[int, int] | None:
    """Find first occurrence of search in concatenated segments. Return (startIndex, endIndex) or None."""
    # Build a simple offset map: segment (start, end) -> we have text in order
    offset = 0
    for start, end, text, _ in segments:
        if search in text:
            idx = text.find(search)
            # start/end are document indices
            return (start + idx, start + idx + len(search))
        offset += len(text)
    # Search across segment boundaries
    full = "".join(s[2] for s in segments)
    pos = full.find(search)
    if pos == -1:
        return None
    # Map character offset back to document index
    cur = 0
    for start, end, text, _ in segments:
        if cur + len(text) > pos:
            return (start + (pos - cur), start + (pos - cur) + len(search))
        cur += len(text)
    return None


def apply_diff(
    doc_id: str,
    diff: Any,
    resume_data: dict[str, Any],
    dry_run: bool = False,
) -> None:
    """
    Apply ResumeDiff to the document. If dry_run, only log edits.
    Uses range-based updates; preserves/adapts bold via ** in rewrite.
    """
    from resume_pipeline.models import ResumeDiff

    if not isinstance(diff, ResumeDiff):
        diff = ResumeDiff.model_validate(diff) if hasattr(diff, "model_dump") else diff

    data = resume_data
    segments = data.get("content_segments") or []
    docs = _docs_service()

    # 1) modify_bullets: replace original with rewrite (plain), one at a time to keep indices valid
    for mod in diff.modify_bullets:
        original = mod.original.strip()
        plain_rewrite = _strip_bold_markers(mod.rewrite)
        if not original:
            continue
        idx = _find_text_index(segments, original)
        if idx is None:
            logger.warning("modify_bullet_not_found", extra={"original_preview": original[:80]})
            continue
        start_idx, end_idx = idx
        if dry_run:
            logger.info(
                "dry_run_modify",
                extra={"original": original[:80], "rewrite": plain_rewrite[:80], "start": start_idx, "end": end_idx},
            )
            continue
        docs.documents().batchUpdate(
            documentId=doc_id,
            body={
                "requests": [
                    {"deleteContentRange": {"range": {"startIndex": start_idx, "endIndex": end_idx}}},
                    {"insertText": {"location": {"index": start_idx}, "text": plain_rewrite}},
                ],
            },
        ).execute()
        data = load_resume_content(doc_id)
        segments = data["content_segments"]

    # Apply bold for modify_bullets
    if not dry_run and diff.modify_bullets:
        data = load_resume_content(doc_id)
        segments = data["content_segments"]
        bold_requests: list[dict] = []
        for mod in diff.modify_bullets:
            plain_rewrite = _strip_bold_markers(mod.rewrite)
            spans = _bold_spans_from_rewrite(mod.rewrite)
            if not spans:
                continue
            idx = _find_text_index(segments, plain_rewrite)
            if idx is None:
                continue
            start_idx, _ = idx
            for (s, e) in spans:
                bold_requests.append({
                    "updateTextStyle": {
                        "range": {"startIndex": start_idx + s, "endIndex": start_idx + e},
                        "textStyle": {"bold": True},
                        "fields": "bold",
                    },
                })
        if bold_requests:
            docs.documents().batchUpdate(documentId=doc_id, body={"requests": bold_requests}).execute()
        data = load_resume_content(doc_id)
        segments = data["content_segments"]

    # 2) delete_bullets
    for bullet in diff.delete_bullets:
        bullet = bullet.strip()
        if not bullet:
            continue
        idx = _find_text_index(segments, bullet)
        if idx is None:
            logger.warning("delete_bullet_not_found", extra={"bullet_preview": bullet[:80]})
            continue
        s, e = idx
        if dry_run:
            logger.info("dry_run_delete", extra={"bullet": bullet[:80], "start": s, "end": e})
            continue
        docs.documents().batchUpdate(
            documentId=doc_id,
            body={"requests": [{"deleteContentRange": {"range": {"startIndex": s, "endIndex": e}}}]},
        ).execute()
        data = load_resume_content(doc_id)
        segments = data["content_segments"]

    # 3) add_keywords: append to skills section
    if diff.add_keywords and not dry_run:
        data = load_resume_content(doc_id)
        text = data["text"]
        segments = data["content_segments"]
        insert_index = None
        if "{{SKILLS}}" in text or "SKILLS" in text:
            idx = _find_text_index(segments, "{{SKILLS}}" if "{{SKILLS}}" in text else "SKILLS")
            if idx:
                insert_index = idx[1]
        if insert_index is None and segments:
            insert_index = segments[-1][1] - 1
        if insert_index is not None:
            extra = ", ".join(diff.add_keywords)
            docs.documents().batchUpdate(
                documentId=doc_id,
                body={"requests": [{"insertText": {"location": {"index": insert_index}, "text": f", {extra}"}}]},
            ).execute()

    if diff.reorder_bullets and not dry_run:
        logger.info("reorder_bullets_skipped", extra={"count": len(diff.reorder_bullets)})


def export_to_pdf(doc_id: str, output_path: str) -> None:
    """Export the Doc as PDF and write to output_path. Creates parent directory if needed."""
    from pathlib import Path

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    drive = _drive_service()
    request = drive.files().export_media(fileId=doc_id, mimeType="application/pdf")
    content = request.execute()
    Path(output_path).write_bytes(content)
    logger.info("pdf_exported", extra={"step": "export_pdf", "path": output_path})
