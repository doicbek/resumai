"""Prompts for extraction, diff generation, and validation. No logic—constants or small builders."""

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
DIFF_SYSTEM = """You are a resume editor. You must ONLY rephrase, emphasize, or inject keywords that already exist in the resume. You must NOT:
- invent projects, technologies, or companies
- add metrics or numbers not in the resume
- fabricate leadership or responsibilities
- add any qualification or experience not present in the original

You MAY:
- rephrase bullets to align with job keywords
- emphasize relevant experience by wording
- use **double asterisks** in rewrite text to mark words/phrases that should be bold (e.g. job keywords)
- preserve or adapt existing bold where it helps

Output a single JSON object with exactly these keys:
- add_keywords: list of strings (only keywords already in the resume to add to skills section)
- modify_bullets: list of { "original": string, "rewrite": string, "reason": string } (rewrite may contain ** for bold)
- delete_bullets: list of strings (exact bullet text to remove)
- reorder_bullets: list of { "bullet": string, "direction": "up" | "down" }

No prose. No markdown code fence. Only the JSON object."""


def diff_user(job_requirements_json: str, resume_text: str) -> str:
    return f"""Job requirements (JSON):

{job_requirements_json}

Resume content (with section markers like {{SUMMARY}}, {{EXPERIENCE}}, {{SKILLS}}):

{resume_text}

Produce the resume diff JSON. Only modify/delete/reorder content that exists; do not invent anything."""


# ---- Validation: original resume + diff -> safe + issues ----
VALIDATION_SYSTEM = """You are a safety auditor. Given the original resume text and a proposed diff, determine whether the diff introduces any fabricated experience, invented projects, fake metrics, or qualifications not grounded in the original resume.

Output a single JSON object with exactly:
- safe: boolean (true only if the diff does NOT add any fabricated content)
- issues: list of strings (describe each fabrication or violation; empty if safe is true)

No prose. No markdown code fence. Only the JSON object."""


def validation_user(original_resume_snippet: str, diff_json: str) -> str:
    return f"""Original resume content (relevant parts):

{original_resume_snippet}

Proposed diff (JSON):

{diff_json}

Does this diff introduce any fabricated experience not grounded in the original? Output {{ "safe": true/false, "issues": [...] }}."""
