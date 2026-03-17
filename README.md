# Resume Tailoring Pipeline

A Python pipeline that tailors your resume to a LinkedIn job posting and exports the result as a PDF. The **original Google Doc is never edited**; a copy is created, edited, and exported.

## Requirements

- Python 3.11+
- Environment variables (see `.env.example`):
  - `OPENAI_API_KEY` – OpenAI API key
  - `RESUME_DOC_ID` – Google Doc ID of your resume (read-only source)
  - `GOOGLE_APPLICATION_CREDENTIALS` – Path to a **Service Account** JSON key (not OAuth client credentials)
  - `GOOGLE_DRIVE_COPY_FOLDER_ID` – **Required for new service accounts (created after Apr 2025).** Folder ID where the tailored copy is created. Use a folder **inside a Shared Drive** (not My Drive); share the Shared Drive or folder with the service account. See [Google's change](https://forum.rclone.org/t/google-drive-service-account-changes-and-rclone/50136).
  - `FIRECRAWL_API_KEY` – (optional) Prefer Firecrawl for scraping; otherwise Playwright is used
  - `ADDITIONAL_SKILLS_PATH` – (optional) Path to a skills file. Supports markdown with `# Section` headers (recommended) or flat bullet lists. Used by the personal manager agent in the discussion.

## Setup

```bash
pip install -r requirements.txt
# If using Playwright fallback (no Firecrawl key):
playwright install chromium
cp .env.example .env
# Edit .env with your keys and RESUME_DOC_ID
```

**Google credentials:** Use a **Service Account** key, not OAuth client ID/secret. In [Google Cloud Console](https://console.cloud.google.com): IAM & Admin → Service Accounts → create or select an account → Keys → Add key → JSON. Download the JSON and set `GOOGLE_APPLICATION_CREDENTIALS` to its path. Share your resume Google Doc with that account's email (e.g. `xxx@project.iam.gserviceaccount.com`) as **Editor** so the pipeline can read it and create a copy.

**New service accounts (April 2025+):** Google [changed behavior](https://forum.rclone.org/t/google-drive-service-account-changes-and-rclone/50136) so new service accounts cannot own Drive items (no 15 GB storage). You must set `GOOGLE_DRIVE_COPY_FOLDER_ID` to a folder **inside a Shared Drive** (not My Drive). Create or use a Shared Drive, create a folder in it, share that Shared Drive or folder with the service account email as **Content manager** (or Editor), and set the folder's ID in `.env`. The pipeline uses `supportsAllDrives=True` so the copy is created in the Shared Drive and does not use the service account's quota.

## How to use

### Interactive TUI

Launch the interactive terminal UI with pipeline runner and built-in skills editor:

```bash
python run.py --tui
```

The TUI provides:
- URL input, dry-run toggle, and output path configuration
- Live pipeline step progress with status indicators
- Scrollable log of LLM outputs (discussion, recommendations, diffs)
- Built-in skills file editor (Ctrl+E to switch, Ctrl+S to save)
- **Skill Refiner** (Ctrl+R in skills editor): write rough notes and the LLM polishes them into properly formatted skill entries, asks clarifying questions when ambiguous, and suggests related skills you might have
- Interactive follow-up question input

### CLI

**Basic usage:** pass the LinkedIn job URL as the first argument. The tailored PDF is written to `output/tailored_resume.pdf` by default.

```bash
python run.py "https://www.linkedin.com/jobs/view/1234567890"
```

**Custom output path:** save the PDF to a specific file or folder. The directory is created if it does not exist.

```bash
python run.py "https://www.linkedin.com/jobs/view/1234567890" --output output/my_tailored_resume.pdf
```

**Dry run:** run the pipeline without creating a Doc copy, applying edits, or exporting a PDF. Useful to check that scraping, extraction, discussion, synthesis, and apply work, and to see which edits would be applied.

```bash
python run.py "https://www.linkedin.com/jobs/view/1234567890" --dry-run
```

**Combined options:**

```bash
python run.py "https://www.linkedin.com/jobs/view/1234567890" --dry-run
python run.py "https://www.linkedin.com/jobs/view/1234567890" --output results/job_abc.pdf
```

**Success output:** when the pipeline finishes without errors you will see a summary of changes and the output path, for example:

```
Summary of changes: 3 bullet(s) modified; 1 bullet(s) reordered.
Pipeline completed successfully.
PDF saved to: output/tailored_resume.pdf
```

Only fatal errors are printed to stderr; normal output is the summary and the success line above.

**Getting the resume Doc ID:** open your resume in Google Docs; the URL is `https://docs.google.com/document/d/DOC_ID/edit`. Use the `DOC_ID` part as `RESUME_DOC_ID` in your `.env` file.

## Custom prompts

Prompts are user-specific and not in the repo (prompts_user.py is gitignored).

- Create `resume_pipeline/llm/prompts_user.py` with the required names below, or set `PROMPTS_FILE` to the path of a `.py` file that defines them. If neither exists, the pipeline exits with an error.

Required names (all must be defined in your prompts file): `EXTRACTION_SYSTEM`, `extraction_user`, `HIRING_MANAGER_SYSTEM`, `hiring_manager_user`, `PERSONAL_MANAGER_SYSTEM`, `personal_manager_user`, `SYNTHESIZE_EDITS_SYSTEM`, `synthesize_edits_user`, `SHORTEN_SYSTEM`, `shorten_user`, `KEYWORD_HIGHLIGHT_SYSTEM`, `keyword_highlight_user`, `SUMMARY_DIFF_SYSTEM`, `summary_diff_user`. (Validation is not used; the discussion is trusted.)

Prompt signatures (for reference):
- `hiring_manager_user(job_description: str, resume_text: str) -> str`
- `personal_manager_user(resume_text: str, additional_skills_text: str, hiring_manager_critique: str) -> str`
- `synthesize_edits_user(conversation_transcript: str, resume_text: str, job_description: str) -> str`
- `keyword_highlight_user(resume_text: str, job_description: str) -> str` (or single-arg for backward compatibility)

## Resume format

Your Google Doc resume should use section markers such as `{{SUMMARY}}`, `{{EXPERIENCE}}`, and `{{EDUCATION}}` (or "EDUCATION & CERTIFICATIONS") so the pipeline can target edits. The pipeline:

- **Discussion:** A **Hiring Manager** agent critiques the resume for the job; a **Personal Manager** agent (knows the candidate from the resume and an optional additional-skills file) says what can and cannot honestly be claimed. The discussion leads to agreed edits, which are then synthesized into concrete edits.
- **Bolds only keywords** in the intro (the section after the header and before PROFESSIONAL EXPERIENCE / EDUCATION & CERTIFICATIONS). No additional bolding in the header, experience, or education sections.
- **Keeps the result to one page** (shorten loop then fallback). Job positions and education lines are never removed.

**Additional skills file:** If `ADDITIONAL_SKILLS_PATH` is set (or `skills.txt` exists in the working directory), the Personal Manager receives the skills and may suggest incorporating relevant items into the resume. The recommended format uses markdown sections with optional proficiency levels and evidence:

```markdown
# Languages & Tools
- Python (expert)
- C++ (proficient)

# ML & Deep Learning
- PyTorch (expert): Designed scalable training pipeline with Lightning, DDP, DeepSpeed
- TensorFlow

# Domain Expertise
- Distributed Training & HPC: Multi-node multi-GPU with DDP, DeepSpeed ZeRO, NCCL tuning
```

Flat bullet lists (the old format) are also supported for backward compatibility.

## Pipeline steps

1. Scrape job posting and job description (Firecrawl or Playwright)
2. Extract structured requirements (OpenAI, JSON) for copy naming and keyword context
3. Copy the resume Doc (Drive API)
4. Load resume content from the copy (Docs API)
5. Load optional additional skills file (if `ADDITIONAL_SKILLS_PATH` is set)
6. **Discussion:** Hiring Manager critiques; Personal Manager responds (resume + additional skills). Plain-text exchange.
7. **Synthesize:** Discussion → ResumeDiff. No separate validation step; the discussion outcome is applied directly.
8. Apply edits to the copy
9. **Keyword highlight:** LLM picks keywords to bold in the intro only. No bold in header, experience, or education
10. Shorten to one page if needed (loop then fallback)
11. Summarize the difference to the original resume for output
12. Export PDF (Drive API) into the chosen output path
