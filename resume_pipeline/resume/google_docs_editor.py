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
    Horizontal rules and section breaks are included as placeholder segments so we don't
    accidentally delete them when applying edits (they are skipped when building segments
    otherwise, creating index gaps that can be spanned by deleteContentRange).
    Index 0 is reserved (newline before first char); body content usually starts at 1.
    """
    segments: list[tuple[int, int, str, bool]] = []
    for element in content:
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
        elif element.get("horizontalRule") or element.get("sectionBreak"):
            # Preserve horizontal rules and section breaks as placeholder so index space has no gaps.
            # Otherwise deleteContentRange can span over them and remove the line.
            start = element.get("startIndex")
            end = element.get("endIndex")
            if start is not None and end is not None and end > start:
                placeholder = "\n" * (end - start)
                segments.append((start, end, placeholder, False))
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
    # Build segments for position lookup (include horizontal rules / section breaks as placeholders)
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
        elif element.get("horizontalRule") or element.get("sectionBreak"):
            start = element.get("startIndex")
            end = element.get("endIndex")
            if start is not None and end is not None and end > start:
                placeholder = "\n" * (end - start)
                segments.append((start, end, placeholder, False))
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
    """Remove all bold/emphasis markers from rewrite and return plain text only. Synthesizer must not add bold—highlighter does that."""
    if not rewrite:
        return rewrite
    # Strip **...**, *...* (word-boundary), __...__
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", rewrite)
    s = re.sub(r"\*([^*]+?)\*", r"\1", s)
    s = re.sub(r"__(.+?)__", r"\1", s)
    return s


# Only apply bold to keyword-length phrases. Reject anything that looks like a sentence.
MAX_BOLD_SPAN_CHARS = 20
MAX_BOLD_SPAN_WORDS = 3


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


def _find_education_section_start(segments: list[tuple[int, int, str, bool]]) -> int | None:
    """Return the document start index of the education section, or None."""
    for header in (
        "{{EDUCATION}}",
        "EDUCATION & CERTIFICATIONS",
        "EDUCATION",
        "Education",
        "Academic",
    ):
        idx = _find_text_index(segments, header)
        if idx is not None:
            return idx[0]
    return None


def _find_intro_bold_region(segments: list[tuple[int, int, str, bool]]) -> tuple[int, int]:
    """
    Return (start, end) document indices for the region where keyword bolding is allowed:
    after the header (name/contact), before PROFESSIONAL EXPERIENCE and EDUCATION & CERTIFICATIONS.
    """
    # Header ends at first occurrence of summary/profile section marker
    header_end = 0
    for marker in ("{{SUMMARY}}", "{{EXPERIENCE}}", "SUMMARY", "Profile", "PROFESSIONAL EXPERIENCE"):
        idx = _find_text_index(segments, marker)
        if idx is not None:
            header_end = idx[0]
            break
    protected_start = _get_protected_section_start(segments)
    return (header_end, protected_start)


def _get_protected_section_start(segments: list[tuple[int, int, str, bool]]) -> int:
    """
    Return the document index at which job positions and education begin.
    Content at or after this index must never be removed when shortening.
    """
    exp = _find_experience_section_start(segments)
    edu = _find_education_section_start(segments)
    candidates = [i for i in (exp, edu) if i is not None]
    return min(candidates) if candidates else 999999


def _range_without_trailing_newline(
    segments: list[tuple[int, int, str, bool]], start_idx: int, end_idx: int
) -> tuple[int, int]:
    """
    Return (start_idx, end_idx) with end_idx reduced so the range does not include
    a trailing newline. Docs API deleteContentRange cannot include the newline at the end of a segment.
    """
    if end_idx <= start_idx:
        return (start_idx, end_idx)
    check = end_idx - 1
    for seg_start, seg_end, text, _ in segments:
        if seg_start <= check < seg_end:
            pos = check - seg_start
            if 0 <= pos < len(text) and text[pos] == "\n":
                return (start_idx, end_idx - 1)
            break
    return (start_idx, end_idx)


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


def _find_phrase_in_region(
    segments: list[tuple[int, int, str, bool]],
    region_start: int,
    region_end: int,
    phrase: str,
) -> tuple[int, int] | None:
    """Find first occurrence of phrase in [region_start, region_end). Return (startIndex, endIndex) or None."""
    if not phrase or region_start >= region_end:
        return None
    region_segments = [s for s in segments if s[1] > region_start and s[0] < region_end]
    if not region_segments:
        return None
    full = "".join(s[2] for s in region_segments)
    pos = full.find(phrase)
    if pos == -1:
        return None
    cur = 0
    for start, end, text, _ in region_segments:
        if cur + len(text) > pos:
            s = start + (pos - cur)
            e = s + len(phrase)
            if s >= region_start and e <= region_end:
                return (s, e)
            return None
        cur += len(text)
    return None


def _get_char_at(segments: list[tuple[int, int, str, bool]], doc_index: int) -> str | None:
    """Return the character at document index doc_index, or None if out of range."""
    for start, end, text, _ in segments:
        if start <= doc_index < end:
            return text[doc_index - start]
    return None


def _expand_range_to_line(
    segments: list[tuple[int, int, str, bool]], start_idx: int, end_idx: int
) -> tuple[int, int]:
    """
    Expand (start_idx, end_idx) to full line boundaries so the range includes the entire line
    (e.g. bullet character + text + newline). Avoids leaving an empty bullet when deleting.
    """
    if not segments:
        return (start_idx, end_idx)
    doc_end = max(e for _, e, _, _ in segments)
    # Line start: first character after the previous newline (or 0)
    line_start = start_idx
    for i in range(start_idx - 1, -1, -1):
        c = _get_char_at(segments, i)
        if c == "\n":
            line_start = i + 1
            break
        if c is None:
            break
    # Line end: index after the newline at end of this line (so we delete the newline too)
    line_end = end_idx
    for i in range(end_idx, doc_end):
        c = _get_char_at(segments, i)
        if c == "\n":
            line_end = i + 1
            break
        if c is None:
            break
    return (line_start, line_end)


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
    # No "protected section" for main edits—edits may apply anywhere. Only bolding is restricted to intro (see apply_intro_bold_only); shortening protects job/education (see _find_one_deletable_range).

    mod_applied, mod_skip_not_found, mod_skip_other = 0, 0, 0
    del_applied, del_skip_not_found, del_skip_other = 0, 0, 0

    # 1) modify_bullets: replace original with rewrite (plain), one at a time to keep indices valid
    for mod in diff.modify_bullets:
        original = mod.original.strip()
        plain_rewrite = _strip_bold_markers(mod.rewrite)
        if not original:
            mod_skip_other += 1
            continue
        idx = _find_text_index(segments, original)
        if idx is None:
            mod_skip_not_found += 1
            continue
        start_idx, end_idx = _range_without_trailing_newline(segments, *idx)
        if start_idx >= end_idx:
            mod_skip_other += 1
            continue
        if dry_run:
            mod_applied += 1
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
        mod_applied += 1
        data = load_resume_content(doc_id)
        segments = data["content_segments"]

    # Bold in intro is applied later by the keyword_highlight pass (LLM chooses phrases); skip here.

    # 2) delete_bullets — expand to full line (bullet char + text + newline) so we don't leave an empty bullet
    for bullet in diff.delete_bullets:
        bullet = bullet.strip()
        if not bullet:
            del_skip_other += 1
            continue
        idx = _find_text_index(segments, bullet)
        if idx is None:
            del_skip_not_found += 1
            continue
        s, e = _expand_range_to_line(segments, idx[0], idx[1])
        if s >= e:
            del_skip_other += 1
            continue
        if dry_run:
            del_applied += 1
            continue
        docs.documents().batchUpdate(
            documentId=doc_id,
            body={"requests": [{"deleteContentRange": {"range": {"startIndex": s, "endIndex": e}}}]},
        ).execute()
        del_applied += 1
        data = load_resume_content(doc_id)
        segments = data["content_segments"]

    # 3) add_keywords: not applied—keywords are incorporated into intro bullets via modify_bullets only (no appending at end).

    if diff.reorder_bullets and not dry_run:
        pass  # Reorder not implemented


def apply_intro_bold_only(doc_id: str, resume_data: dict[str, Any], phrases: list[str]) -> None:
    """
    Clear bold and apply new bold only in the intro region: after the header (name/contact),
    before PROFESSIONAL EXPERIENCE and EDUCATION & CERTIFICATIONS. No bold in header, experience, or education.
    """
    segments = resume_data.get("content_segments") or []
    if not segments:
        return
    intro_start, intro_end = _find_intro_bold_region(segments)
    if intro_start >= intro_end:
        return
    docs = _docs_service()
    requests: list[dict] = []
    # Clear bold only in the intro region (not header, not experience/education)
    for start, end, _text, bold in segments:
        if start >= intro_end:
            break
        if start < intro_start:
            continue
        if bold:
            requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": start, "endIndex": end},
                    "textStyle": {"bold": False},
                    "fields": "bold",
                },
            })
    # Bold only the suggested phrases that fall inside the intro region (keyword-length only)
    for phrase in phrases:
        phrase = (phrase or "").strip()
        if not phrase or len(phrase) > MAX_BOLD_SPAN_CHARS or len(phrase.split()) > MAX_BOLD_SPAN_WORDS:
            continue
        idx = _find_phrase_in_region(segments, intro_start, intro_end, phrase)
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
    Never returns a range in job positions or education (only intro/summary before those sections).
    Prefers last paragraph, then second-to-last, then Coursera line (if in intro), then blank lines in intro.
    """
    data = load_resume_content(doc_id)
    segments = data.get("content_segments") or []
    doc = data.get("doc")
    if not doc:
        return None
    body = doc.get("body") or {}
    content = body.get("content") or []
    protected_start = _get_protected_section_start(segments)

    paras = list(_paragraph_ranges_from_content(content))

    def _nonempty(start: int, end: int):
        s, e = _range_without_trailing_newline(segments, start, end)
        return (s, e) if s < e else None

    def _allowed(start: int) -> bool:
        """Only allow deleting content strictly before experience/education."""
        return start < protected_start

    # 1) Last paragraph (if before job/education and non-empty)
    if paras:
        start, end, _ = paras[-1]
        if _allowed(start):
            r = _nonempty(start, end)
            if r is not None:
                return r
    # 2) Second-to-last paragraph
    if len(paras) >= 2:
        start, end, _ = paras[-2]
        if _allowed(start):
            r = _nonempty(start, end)
            if r is not None:
                return r
    # 3) Coursera line if present and in intro (not in education section)
    idx = _find_text_index(segments, SHORTEN_ALWAYS_DELETABLE_LINE)
    if idx is not None and _allowed(idx[0]):
        r = _nonempty(*idx)
        if r is not None:
            return r
    # 4) First blank or whitespace-only paragraph before job/education
    for start, end, text in paras:
        if start >= protected_start:
            continue
        if not text or text.strip() == "":
            r = _nonempty(start, end)
            if r is not None:
                return r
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
            if start_idx >= end_idx:
                return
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
