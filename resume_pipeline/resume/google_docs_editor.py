"""Google Docs/Drive: copy resume, load content (with bold), apply diff, export PDF."""

import json
import os
import re
from typing import Any

from google.auth import exceptions as google_auth_exceptions
from google.oauth2 import service_account
from googleapiclient.discovery import build

# Scopes for Docs (read/write) and Drive (copy, export)
SCOPES = [
    "https://www.googleapis.com/auth/documents",
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/drive.file",
]

_SERVICE_ACCOUNT_HELP = (
    "GOOGLE_APPLICATION_CREDENTIALS must point to a **Service Account** JSON key file, "
    "not an OAuth client ID/secret. Create one in Google Cloud Console: "
    "IAM & Admin → Service Accounts → select (or create) an account → Keys → Add key → JSON. "
    "Then share your resume Google Doc with that account's email (e.g. xxx@project.iam.gserviceaccount.com) as Editor."
)


def _get_credentials():
    """Build credentials from GOOGLE_APPLICATION_CREDENTIALS (must be a Service Account JSON)."""
    path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    if not path or not os.path.isfile(path):
        raise ValueError(
            "GOOGLE_APPLICATION_CREDENTIALS must point to a valid JSON file. " + _SERVICE_ACCOUNT_HELP
        )
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError(_SERVICE_ACCOUNT_HELP)
        if "client_email" not in data or "private_key" not in data:
            raise ValueError(_SERVICE_ACCOUNT_HELP)
    except json.JSONDecodeError as e:
        raise ValueError(f"GOOGLE_APPLICATION_CREDENTIALS file is not valid JSON: {e}. " + _SERVICE_ACCOUNT_HELP)
    except ValueError:
        raise
    try:
        return service_account.Credentials.from_service_account_file(path, scopes=SCOPES)
    except google_auth_exceptions.MalformedError as e:
        raise ValueError(
            f"Credentials file is not a Service Account key (missing token_uri/client_email). {_SERVICE_ACCOUNT_HELP}"
        ) from e


def _docs_service():
    return build("docs", "v1", credentials=_get_credentials())


def _drive_service():
    return build("drive", "v3", credentials=_get_credentials())


def log_drive_quota() -> None:
    """No-op: quota was previously logged; output is now limited to errors and summary."""


def create_resume_copy(
    source_doc_id: str,
    parent_folder_id: str | None = None,
    copy_name: str | None = None,
) -> str:
    """
    Create a copy of the resume Doc via Drive API. Returns the new file id.
    copy_name: display name for the copy (e.g. resume_Snowflake_2026-02-04_143052); default "Tailored resume copy".
    If parent_folder_id is set, the copy is created in that folder. For service accounts
    created after April 2025, use a folder inside a Shared Drive (they can't own My Drive
    items); share the Shared Drive or folder with the service account and pass
    supportsAllDrives=True (used when parent is set).
    """
    from googleapiclient.errors import HttpError

    drive = _drive_service()
    body: dict[str, Any] = {"name": copy_name or "Tailored resume copy"}
    if parent_folder_id:
        body["parents"] = [parent_folder_id]
    try:
        # supportsAllDrives=True required when parent is in a Shared Drive (Google change Apr 2025)
        result = drive.files().copy(
            fileId=source_doc_id,
            body=body,
            supportsAllDrives=True,
        ).execute()
    except HttpError as e:
        if e.resp.status == 403 and "storageQuotaExceeded" in str(e):
            msg = (
                "Drive storage quota exceeded. New service accounts (created after April 15, 2025) "
                "cannot own Drive items. Set GOOGLE_DRIVE_COPY_FOLDER_ID to a folder inside a Shared Drive "
                "(not My Drive), and share that Shared Drive or folder with the service account. "
                "The copy will then belong to the Shared Drive and not use the service account's quota."
            )
            raise ValueError(msg) from e
        raise
    copy_id = result.get("id")
    if not copy_id:
        raise RuntimeError("Drive copy did not return an id")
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


# Only apply bold to spans that look like keywords (short). LLMs often bold whole sentences;
# we skip long spans so only keyword-length phrases get highlighted.
MAX_BOLD_SPAN_CHARS = 28
MAX_BOLD_SPAN_WORDS = 4


def _bold_spans_from_rewrite(rewrite: str) -> list[tuple[int, int]]:
    """Return list of (start, end) offsets in the *plain* text that should be bold (from **...**).
    Long spans (full sentences) are excluded so only keyword-length phrases are bolded."""
    plain = _strip_bold_markers(rewrite)
    spans: list[tuple[int, int]] = []
    for m in re.finditer(r"\*\*(.+?)\*\*", rewrite):
        text = m.group(1)
        if len(text) > MAX_BOLD_SPAN_CHARS:
            continue
        if len(text.split()) > MAX_BOLD_SPAN_WORDS:
            continue
        before = rewrite[: m.start()]
        plain_before = _strip_bold_markers(before)
        start = len(plain_before)
        end = start + len(text)
        spans.append((start, end))
    return spans


def _find_experience_section_start(segments: list[tuple[int, int, str, bool]]) -> int | None:
    """Return the document start index of the experience section (first of EXPERIENCE, PROFESSIONAL EXPERIENCE, etc.), or None."""
    for header in ("{{EXPERIENCE}}", "PROFESSIONAL EXPERIENCE", "EXPERIENCE", "Work Experience", "Employment"):
        idx = _find_text_index(segments, header)
        if idx is not None:
            return idx[0]
    return None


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


def _find_phrase_in_intro(
    segments: list[tuple[int, int, str, bool]], experience_start: int | None, phrase: str
) -> tuple[int, int] | None:
    """Find first occurrence of phrase in the intro only (before experience_start). Return (startIndex, endIndex) or None."""
    if not phrase or experience_start is None:
        return None
    intro_segments = [s for s in segments if s[0] < experience_start]
    if not intro_segments:
        return None
    full = "".join(s[2] for s in intro_segments)
    pos = full.find(phrase)
    if pos == -1:
        return None
    cur = 0
    for start, end, text, _ in intro_segments:
        if cur + len(text) > pos:
            return (start + (pos - cur), start + (pos - cur) + len(phrase))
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
            continue
        start_idx, end_idx = idx
        if dry_run:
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

    # Bold in intro is applied later by the keyword_highlight pass (LLM chooses phrases); skip here.

    # 2) delete_bullets
    for bullet in diff.delete_bullets:
        bullet = bullet.strip()
        if not bullet:
            continue
        idx = _find_text_index(segments, bullet)
        if idx is None:
            continue
        s, e = idx
        if dry_run:
            continue
        docs.documents().batchUpdate(
            documentId=doc_id,
            body={"requests": [{"deleteContentRange": {"range": {"startIndex": s, "endIndex": e}}}]},
        ).execute()
        data = load_resume_content(doc_id)
        segments = data["content_segments"]

    # 3) add_keywords: not applied—keywords are incorporated into intro bullets via modify_bullets only (no appending at end).

    if diff.reorder_bullets and not dry_run:
        pass  # Reorder not implemented


def apply_intro_bold_only(doc_id: str, resume_data: dict[str, Any], phrases: list[str]) -> None:
    """
    Clear all bold in the intro (before PROFESSIONAL EXPERIENCE), then bold only the given phrases
    that appear in the intro. No changes to experience or education sections.
    """
    segments = resume_data.get("content_segments") or []
    if not segments:
        return
    experience_start = _find_experience_section_start(segments)
    if experience_start is None:
        return
    docs = _docs_service()
    requests: list[dict] = []
    # Clear bold in intro
    for start, end, _text, bold in segments:
        if start >= experience_start:
            break
        if bold:
            requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": start, "endIndex": end},
                    "textStyle": {"bold": False},
                    "fields": "bold",
                },
            })
    # Bold only the suggested phrases in intro (keyword-length only)
    for phrase in phrases:
        phrase = (phrase or "").strip()
        if not phrase or len(phrase) > MAX_BOLD_SPAN_CHARS or len(phrase.split()) > MAX_BOLD_SPAN_WORDS:
            continue
        idx = _find_phrase_in_intro(segments, experience_start, phrase)
        if idx is not None:
            s, e = idx
            requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": s, "endIndex": e},
                    "textStyle": {"bold": True},
                    "fields": "bold",
                },
            })
    if requests:
        docs.documents().batchUpdate(documentId=doc_id, body={"requests": requests}).execute()


def export_to_pdf(doc_id: str, output_path: str) -> None:
    """Export the Doc as PDF and write to output_path. Creates parent directory if needed."""
    from pathlib import Path

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    drive = _drive_service()
    request = drive.files().export_media(fileId=doc_id, mimeType="application/pdf")
    content = request.execute()
    Path(output_path).write_bytes(content)


def get_pdf_page_count(pdf_path: str) -> int:
    """Return the number of pages in the PDF file at pdf_path."""
    from pypdf import PdfReader

    return len(PdfReader(pdf_path).pages)


def get_doc_line_count(doc_id: str) -> int:
    """Return the number of lines (paragraphs) in the document."""
    data = load_resume_content(doc_id)
    doc = data.get("doc")
    if not doc:
        return 0
    body = doc.get("body") or {}
    content = body.get("content") or []
    return sum(1 for _ in _paragraph_ranges_from_content(content))


def get_lines_over_one_page(doc_id: str, temp_pdf_path: str) -> int:
    """
    Export doc to temp PDF, check page count. If one page or less, return 0.
    Otherwise return the estimated number of lines to remove to fit one page
    (based on total paragraph count and page count).
    """
    export_to_pdf(doc_id, temp_pdf_path)
    pages = get_pdf_page_count(temp_pdf_path)
    if pages <= 1:
        return 0
    total_lines = get_doc_line_count(doc_id)
    if total_lines <= 0:
        return 1
    # lines to remove ≈ (pages - 1) / pages * total_lines
    lines_to_remove = max(1, round(total_lines * (pages - 1) / pages))
    return lines_to_remove


# Line that can always be removed to shorten the resume (user-specified)
SHORTEN_ALWAYS_DELETABLE_LINE = "Machine Learning Specialization, Coursera (2022)"


def _paragraph_ranges_from_content(content: list[dict]) -> list[tuple[int, int, str]]:
    """Yield (start_index, end_index, text) for each paragraph in Docs API body.content."""
    for element in content:
        para = element.get("paragraph")
        if not para:
            continue
        elements_list = para.get("elements") or []
        if not elements_list:
            continue
        starts: list[int] = []
        ends: list[int] = []
        texts: list[str] = []
        for pe in elements_list:
            start = pe.get("startIndex")
            end = pe.get("endIndex")
            if start is not None:
                starts.append(start)
            if end is not None:
                ends.append(end)
            tr = pe.get("textRun") or {}
            texts.append(tr.get("content", ""))
        if starts and ends:
            yield (min(starts), max(ends), "".join(texts))


def _find_one_deletable_range(doc_id: str) -> tuple[int, int] | None:
    """
    Return (start_index, end_index) of one range to delete to shorten the doc, or None.
    Prefers last paragraph, then second-to-last (always safe to remove), then Coursera line, then blank lines.
    """
    data = load_resume_content(doc_id)
    segments = data.get("content_segments") or []
    doc = data.get("doc")
    if not doc:
        return None
    body = doc.get("body") or {}
    content = body.get("content") or []

    paras = list(_paragraph_ranges_from_content(content))
    # 1) Prefer last paragraph (and on next call, the new last = former second-to-last); these can always be removed
    if paras:
        start, end, _ = paras[-1]
        return (start, end)

    # 2) Coursera line if present
    idx = _find_text_index(segments, SHORTEN_ALWAYS_DELETABLE_LINE)
    if idx is not None:
        return idx

    # 3) First blank or whitespace-only paragraph
    for start, end, text in paras:
        if not text or text.strip() == "":
            return (start, end)
    return None


def shorten_to_one_page(doc_id: str, temp_pdf_path: str | None = None) -> None:
    """
    If the document exceeds one page when exported to PDF, shorten it by deleting
    from the end first (last line, then second-to-last, etc.), then the Coursera line or blank lines until one page.
    Uses temp_pdf_path for temporary export; if None, uses a temporary file in the system temp dir.
    """
    import tempfile
    from pathlib import Path

    path = temp_pdf_path
    if not path:
        fd, path = tempfile.mkstemp(suffix=".pdf")
        try:
            os.close(fd)
        except OSError:
            pass
    try:
        docs = _docs_service()
        max_loops = 50
        for _ in range(max_loops):
            export_to_pdf(doc_id, path)
            pages = get_pdf_page_count(path)
            if pages <= 1:
                return
            r = _find_one_deletable_range(doc_id)
            if r is None:
                return
            start_idx, end_idx = r
            docs.documents().batchUpdate(
                documentId=doc_id,
                body={"requests": [{"deleteContentRange": {"range": {"startIndex": start_idx, "endIndex": end_idx}}}]},
            ).execute()
    finally:
        if not temp_pdf_path and path and os.path.isfile(path):
            try:
                os.remove(path)
            except OSError:
                pass
