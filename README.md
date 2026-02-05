# Resume Tailoring Pipeline

A deterministic Python pipeline that tailors your resume to a LinkedIn job posting and exports the result as a PDF. The **original Google Doc is never edited**; a copy is created, edited, and exported.

## Requirements

- Python 3.11+
- Environment variables (see `.env.example`):
  - `OPENAI_API_KEY` – OpenAI API key
  - `RESUME_DOC_ID` – Google Doc ID of your resume (read-only source)
  - `GOOGLE_APPLICATION_CREDENTIALS` – Path to a **Service Account** JSON key (not OAuth client credentials)
  - `GOOGLE_DRIVE_COPY_FOLDER_ID` – **Required for new service accounts (created after Apr 2025).** Folder ID where the tailored copy is created. Use a folder **inside a Shared Drive** (not My Drive); share the Shared Drive or folder with the service account. See [Google’s change](https://forum.rclone.org/t/google-drive-service-account-changes-and-rclone/50136).
  - `FIRECRAWL_API_KEY` – (optional) Prefer Firecrawl for scraping; otherwise Playwright is used

## Setup

```bash
pip install -r requirements.txt
# If using Playwright fallback (no Firecrawl key):
playwright install chromium
cp .env.example .env
# Edit .env with your keys and RESUME_DOC_ID
```

**Google credentials:** Use a **Service Account** key, not an OAuth client ID/secret. In [Google Cloud Console](https://console.cloud.google.com): IAM & Admin → Service Accounts → create or select an account → Keys → Add key → JSON. Download the JSON and set `GOOGLE_APPLICATION_CREDENTIALS` to its path. Share your resume Google Doc with that account’s email (e.g. `xxx@project.iam.gserviceaccount.com`) as **Editor** so the pipeline can read it and create a copy.

**New service accounts (April 2025+):** Google [changed behavior](https://forum.rclone.org/t/google-drive-service-account-changes-and-rclone/50136) so new service accounts cannot own Drive items (no 15 GB storage). You must set `GOOGLE_DRIVE_COPY_FOLDER_ID` to a folder **inside a Shared Drive** (not My Drive). Create or use a Shared Drive, create a folder in it, share that Shared Drive or folder with the service account email as **Content manager** (or Editor), and set the folder’s ID in `.env`. The pipeline uses `supportsAllDrives=True` so the copy is created in the Shared Drive and does not use the service account’s quota.

## How to use

**Basic usage:** pass the LinkedIn job URL as the first argument. The tailored PDF is written to `output/tailored_resume.pdf` by default.

```bash
python run.py "https://www.linkedin.com/jobs/view/1234567890"
```

**Custom output path:** save the PDF to a specific file or folder. The directory is created if it does not exist.

```bash
python run.py "https://www.linkedin.com/jobs/view/1234567890" --output output/my_tailored_resume.pdf
```

**Dry run:** run the pipeline without creating a Doc copy, applying edits, or exporting a PDF. Useful to check that scraping, extraction, diff generation, and validation work, and to see which edits would be applied.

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

Prompts are user-specific and not committed to the repo by default.

- **Default:** The repo ships with `resume_pipeline/llm/prompts_example.py` — generic, less specific prompts used when no user file is present.
- **Your prompts:** Copy the example to `resume_pipeline/llm/prompts_user.py` (this file is gitignored) and edit. The pipeline will use it instead of the example.
- **Or** set `PROMPTS_FILE` in your environment to the full path of a `.py` file (e.g. outside the repo) that defines the same prompt names (e.g. `EXTRACTION_SYSTEM`, `diff_user`, `KEYWORD_HIGHLIGHT_SYSTEM`, etc.). Any name you don’t define falls back to the example.

Required names: `EXTRACTION_SYSTEM`, `extraction_user`, `DIFF_SYSTEM`, `diff_user`, `SHORTEN_SYSTEM`, `shorten_user`, `KEYWORD_HIGHLIGHT_SYSTEM`, `keyword_highlight_user`, `SUMMARY_DIFF_SYSTEM`, `summary_diff_user`, `VALIDATION_SYSTEM`, `validation_user`.

## Resume format

Your Google Doc resume should use section markers such as `{{SUMMARY}}`, `{{EXPERIENCE}}`, and `{{SKILLS}}` so the pipeline can target edits. The pipeline:

- **Integrates job keywords** into the beginning of the resume (the section before "PROFESSIONAL EXPERIENCE") by modifying existing bullets; it does not append keywords at the end.
- **Bolds only keywords** in that intro section (e.g. **Python**, **AWS**), not whole sentences.
- **Keeps the result to one page:** if the tailored doc would exceed one page when exported to PDF, it shortens by removing the line "Machine Learning Specialization, Coursera (2022)" (if present) and/or blank lines until the PDF fits one page.

Bold formatting in your source doc is preserved; the LLM may add bold only around individual keywords in rewrites, never around full sentences.

## Pipeline steps

1. Scrape job posting (Firecrawl or Playwright)
2. Extract structured requirements (OpenAI, JSON)
3. Copy the resume Doc (Drive API)
4. Load resume content from the copy (Docs API, with bold metadata)
5. Generate a non-hallucinating diff (OpenAI): rephrases and weaves in keywords in the intro only
6. Validate diff (OpenAI safety audit)
7. Apply edits to the copy (range-based, bold for keywords only in first section)
8. Shorten to one page if needed (remove specified line and/or blank lines, re-export and re-check)
9. Export PDF (Drive API) into the chosen output path
