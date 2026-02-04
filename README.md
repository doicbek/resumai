# Resume Tailoring Pipeline

A deterministic Python pipeline that tailors your resume to a LinkedIn job posting and exports the result as a PDF. The **original Google Doc is never edited**; a copy is created, edited, and exported.

## Requirements

- Python 3.11+
- Environment variables (see `.env.example`):
  - `OPENAI_API_KEY` – OpenAI API key
  - `RESUME_DOC_ID` – Google Doc ID of your resume (read-only source)
  - `GOOGLE_APPLICATION_CREDENTIALS` – Path to service account JSON for Docs/Drive
  - `FIRECRAWL_API_KEY` – (optional) Prefer Firecrawl for scraping; otherwise Playwright is used

## Setup

```bash
pip install -r requirements.txt
# If using Playwright fallback (no Firecrawl key):
playwright install chromium
cp .env.example .env
# Edit .env with your keys and RESUME_DOC_ID
```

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

**Success output:** when the pipeline finishes without errors you will see:

```
Pipeline completed successfully.
PDF saved to: output/tailored_resume.pdf
```

**Getting the resume Doc ID:** open your resume in Google Docs; the URL is `https://docs.google.com/document/d/DOC_ID/edit`. Use the `DOC_ID` part as `RESUME_DOC_ID` in your `.env` file.

## Resume format

Your Google Doc resume should use section markers such as `{{SUMMARY}}`, `{{EXPERIENCE}}`, and `{{SKILLS}}` so the pipeline can target edits. Bold formatting is preserved and can be extended by the LLM using `**keyword**` in rewrites.

## Pipeline steps

1. Scrape job posting (Firecrawl or Playwright)
2. Extract structured requirements (OpenAI, JSON)
3. Copy the resume Doc (Drive API)
4. Load resume content from the copy (Docs API, with bold metadata)
5. Generate a non-hallucinating diff (OpenAI)
6. Validate diff (OpenAI safety audit)
7. Apply edits to the copy (range-based, bold preserved/adapted)
8. Export PDF (Drive API) into the chosen output path
