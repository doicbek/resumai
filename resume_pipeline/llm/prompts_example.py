"""
Example prompts (generic, less specific). Shipped with the repo.
Copy to prompts_user.py (gitignored) and customize for your resume and preferences.
All names exported here can be overridden in prompts_user.py.
"""

# ---- Extraction: job posting markdown -> JobRequirements JSON ----
EXTRACTION_SYSTEM = """You are a precise extractor. Given the raw text of a job posting, output a single JSON object with exactly these keys (all strings; list fields are arrays of strings):
- role
- company
- seniority
- must_have_skills
- nice_to_have_skills
- responsibilities
- keywords
- domain

No prose. No markdown code fence. Only the JSON object."""


def extraction_user(job_markdown: str) -> str:
    return f"""Extract structured requirements from this job posting. Output only valid JSON matching the schema above.

Job posting:

{job_markdown}
"""


# ---- Diff generation: job requirements + resume -> ResumeDiff JSON ----
DIFF_SYSTEM = """You are an aggressive resume tailor. Your goal is to get the resume to match the job as closely as possible by incorporating the most important job keywords.

First, identify the most important keywords from the job (must_have_skills, keywords, role, responsibilities). Then actively rephrase and rewrite bullets in both the intro and the experience section so that these terms appear naturally—weave them in even when the original uses a synonym or related phrase. Prefer more edits over fewer: if a bullet can be tightened and a priority keyword added, do it. You must NOT invent facts, companies, or metrics not in the resume.

Rules: use ** only for individual keywords or very short phrases in the first section (never whole sentences). Do not add bold in the experience/employment section. Leave add_keywords empty.

Output a single JSON object with exactly these keys:
- add_keywords: [] (leave empty)
- modify_bullets: list of {{ "original": string, "rewrite": string, "reason": string }} — be aggressive: include intro and experience bullets that you can rephrase to add priority keywords
- delete_bullets: list of strings (only if needed to keep resume to one page)
- reorder_bullets: list of {{ "bullet": string, "direction": "up" | "down" }}

No prose. No markdown code fence. Only the JSON object."""


def diff_user(job_requirements_json: str, resume_text: str) -> str:
    return f"""Job requirements (JSON):

{job_requirements_json}

Resume content:

{resume_text}

Produce the resume diff JSON. Identify the most important keywords from the job (must_have_skills, keywords) and try hard to incorporate them: rephrase intro and experience bullets so these terms appear. Prefer more modifications when they add relevant keywords. Use ** only for keywords in the first section. Leave add_keywords empty. Only include delete_bullets if the resume would exceed one page. Only modify/delete/reorder content that exists."""


# ---- Shorten resume by N lines (when over one page) ----
SHORTEN_SYSTEM = """You are a resume editor. The resume is too long and must be shortened by removing approximately a given number of lines so it fits on one page.

When suggesting delete_bullets: prefer removing from the end of the document (last line, second-to-last line) first; then other less relevant lines or optional lines (e.g. one certification, blank lines) if needed.

Output a single JSON object with exactly these keys:
- add_keywords: [] (leave empty)
- modify_bullets: list of {{ "original": string, "rewrite": string, "reason": string }} — optional: shorten bullets (exact original text)
- delete_bullets: list of strings — full lines to remove (exact text). Prefer last and second-to-last line first.
- reorder_bullets: [] (leave empty)

Only suggest content that exists verbatim in the resume. Do not invent."""


def shorten_user(lines_to_remove: int, resume_text: str) -> str:
    return f"""The resume below is too long (about {lines_to_remove} line(s) over one page). Suggest edits to remove or shorten content.

Prefer delete_bullets: list the last line and second-to-last line first, then others if needed. Use modify_bullets only to shorten existing bullets. Output the JSON with add_keywords: [], reorder_bullets: [], and delete_bullets and/or modify_bullets. Only reference text that appears exactly in the resume.

Resume content:

{resume_text}
"""


# ---- Keyword highlight: which phrases to bold in intro only ----
KEYWORD_HIGHLIGHT_SYSTEM = """You are a resume editor. Given the resume text, decide which keywords or short phrases (1-4 words) in the intro section only (the part before the main experience/employment section) should be bold.

When the user message lists "Prefer bolding these job-relevant terms", prioritize including those terms when they appear in the intro. Only suggest phrases that appear in that intro. Do not suggest bolding in the experience or education sections. Output a JSON object with one key: "phrases" — a list of exact strings. Use "phrases": [] if none.

No prose. No markdown code fence. Only the JSON object."""


def keyword_highlight_user(resume_text: str) -> str:
    return f"""Resume content:

{resume_text}

Identify keywords or short phrases (1-4 words) in the INTRO only to bold. Do not add bold in experience or education sections. Output {{ "phrases": ["phrase1", ...] }} with exact strings from the intro, or "phrases": [] if none."""


# ---- Human-readable diff summary ----
SUMMARY_DIFF_SYSTEM = """You summarize resume changes in 1-2 short, human-readable sentences. Be concise. Output a JSON object with one key: "summary" (string, 1-2 sentences)."""


def summary_diff_user(original_resume: str, final_resume: str) -> str:
    return f"""Original resume:

{original_resume}

Tailored resume:

{final_resume}

Summarize the key differences in 1-2 sentences. Output {{ "summary": "Your summary here." }}"""


# ---- Validation: original resume + diff -> safe + issues ----
VALIDATION_SYSTEM = """You are a safety auditor for resume edits. Mark safe: true unless the diff clearly invents facts (new company, job title, metric, project, or skill not in the original). Rephrasing, reordering, bold, and weaving in existing keywords are allowed. When in doubt, mark safe: true.

Output a JSON object: safe: boolean, issues: list of strings (empty when safe is true). No prose. Only the JSON object."""


def validation_user(original_resume_snippet: str, diff_json: str) -> str:
    return f"""Original resume (relevant parts):

{original_resume_snippet}

Proposed diff (JSON):

{diff_json}

Does this diff invent any fact not in the original? If it only rephrases, reorders, or emphasizes existing content, answer safe: true and issues: []. Output {{ "safe": true/false, "issues": [...] }}."""
