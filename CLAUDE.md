# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Project Does

ResumAI is a pipeline that tailors a Google Docs resume to a specific job posting. It scrapes a LinkedIn job URL, runs a two-agent LLM discussion (Hiring Manager critiques + Personal Manager defends), synthesizes concrete edits, applies them to a copy of the resume via Google Docs API, and exports a PDF.

## Commands

```bash
# Install
pip install -r requirements.txt
playwright install chromium  # for scraping fallback

# Run pipeline (CLI)
python run.py "https://www.linkedin.com/jobs/view/..."
python run.py "URL" --dry-run          # no Google Docs writes
python run.py "URL" --output path.pdf  # custom output path

# Run interactive TUI
python run.py --tui

# Lint & test (configured but no test suite exists yet)
ruff check .
pytest
```

## Environment

Requires a `.env` file (see `.env.example`). Key variables:
- `OPENAI_API_KEY`, `RESUME_DOC_ID`, `GOOGLE_APPLICATION_CREDENTIALS` — required
- `FIRECRAWL_API_KEY` — optional, preferred scraper for LinkedIn
- `GOOGLE_DRIVE_COPY_FOLDER_ID` — required for service accounts created after April 2025
- `ADDITIONAL_SKILLS_PATH` — optional skills file (markdown with `# Section` headers, or flat bullet list for backward compat)
- `OPENAI_MODEL` — defaults to `gpt-4o-mini`

## Architecture

**Entry points:**
- **CLI:** `run.py` → `resume_pipeline.pipeline.run_pipeline()`
- **TUI:** `run.py --tui` → `resume_pipeline.tui.app.ResumAIApp`

**Pipeline steps (in order):**
1. **Scrape** — Firecrawl → Playwright fallback (`scraping/job_scraper.py`)
2. **Extract** — LLM extracts `JobRequirements` JSON from job markdown
3. **Copy** — Drive API copies the resume Doc (skipped in dry-run)
4. **Load** — Read resume text + bold metadata from the copy
5. **Load Skills** — Optional additional skills file
6. **Discussion** — HM critiques resume against job → PM responds with honest claims
7. **Extract Recommendations** — Break PM response into individual items
8. **Apply Edits** — Per-recommendation: synthesize a minimal `ResumeDiff` → apply to doc, reload
9. **Shorten** — Loop: export PDF, check page count, LLM suggests one conservative edit. Fallback: delete from end
10. **Highlight** — LLM picks keywords to bold in intro only (max 3 words / 20 chars per phrase)
11. **Summarize** — LLM generates 1-2 sentence change summary
12. **Export** — Drive API exports to PDF

**Key design decisions:**
- The original resume Doc is **never edited** — always works on a copy.
- Per-recommendation synthesis: each PM recommendation becomes an independent minimal `ResumeDiff`, applied one at a time. Doc state is reloaded between edits so index math stays correct.
- Bold formatting is handled by a separate keyword-highlight pass (synthesizer outputs plain text). Only the intro section gets bold — never header, experience, or education.
- Shortening never removes job titles, dates, or education sections.
- `prompts_user.py` is **gitignored** — it contains all LLM prompts and is user-customizable. `prompts_example.py` is the committed template.

## Key Modules

| Module | Role |
|--------|------|
| `pipeline.py` | Orchestrates all 12 steps, timing, error handling. Accepts `OutputHandler` for UI abstraction |
| `models.py` | Pydantic models: `JobRequirements`, `ResumeDiff`, `ModifyBullet`, etc. All use `extra="forbid"` |
| `llm/client.py` | OpenAI wrapper with exponential backoff, JSON mode enforcement |
| `llm/prompts.py` | Dynamic loader — imports from `prompts_user.py` (or `PROMPTS_FILE` env var) |
| `resume/diff_generator.py` | Two-agent discussion, recommendation extraction, per-recommendation synthesis, shortening |
| `resume/google_docs_editor.py` | All Google Docs/Drive operations — copy, load, apply diffs, bold, export, shorten |
| `resume/keyword_highlight.py` | LLM-driven keyword bolding for intro section only |
| `scraping/job_scraper.py` | Firecrawl + Playwright scraping with markdown cleanup |
| `skills/parser.py` | Parses markdown skills files into `SkillSection`/`SkillEntry` dataclasses |
| `skills/formatter.py` | Renders structured skills into formatted text for LLM prompts |
| `utils/output.py` | `OutputHandler` Protocol — abstraction for pipeline-to-UI communication |
| `utils/console.py` | CLI output with ANSI colors + `CLIOutputHandler` (default `OutputHandler` impl) |
| `tui/app.py` | Textual TUI app — `RunScreen` (pipeline runner) + `SkillsScreen` (skills editor with LLM refiner) |
| `tui/handler.py` | `TUIOutputHandler` — bridges pipeline events to Textual messages |

## Error Handling

All pipeline step failures raise `PipelineError(step_name, message, payload)`. The `payload` dict contains debugging context (e.g., raw LLM response, Pydantic validation errors). Extraction failures are typically Pydantic validation errors from `JobRequirements.model_validate()` — the `extra="forbid"` config rejects any unexpected fields.

## Resume Format Conventions

The resume uses section markers (`{{SUMMARY}}`, `{{EXPERIENCE}}`, `{{EDUCATION}}`) or alternative headers like "PROFESSIONAL EXPERIENCE". The "intro" region is content after the header (name/contact) and before experience. Horizontal rules in the Doc are preserved as placeholder newlines during text extraction to maintain index consistency.
