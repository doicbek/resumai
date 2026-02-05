"""Scrape job posting from URL. Prefer Firecrawl; fallback to Playwright. Return clean markdown."""

import re
from typing import Any


class ScrapeError(Exception):
    """Raised when scraping fails (login wall, timeout, etc.)."""

    pass


def scrape_job_posting(
    url: str,
    *,
    firecrawl_api_key: str | None = None,
    timeout_seconds: int = 30,
) -> str:
    """
    Scrape the job posting at url and return clean markdown text.
    Tries Firecrawl first if FIRECRAWL_API_KEY is set; on failure (e.g. site not
    supported, as with LinkedIn) falls back to Playwright.
    """
    if firecrawl_api_key:
        try:
            return _scrape_firecrawl(url, firecrawl_api_key, timeout_seconds)
        except Exception:
            # Firecrawl often rejects LinkedIn; fall through to Playwright
            pass
    return _scrape_playwright(url, timeout_seconds)


def _scrape_firecrawl(url: str, api_key: str, timeout_seconds: int) -> str:
    try:
        from firecrawl import Firecrawl
    except ImportError as e:
        raise ScrapeError("Firecrawl not installed or unavailable") from e

    client = Firecrawl(api_key=api_key)
    try:
        result: Any = client.scrape(url, formats=["markdown"])
        if result is None:
            raise ScrapeError("Firecrawl returned no result")
        # SDK may return dict or object with markdown attribute
        markdown = ""
        if isinstance(result, dict):
            markdown = result.get("markdown") or result.get("content") or ""
        else:
            markdown = getattr(result, "markdown", None) or getattr(result, "content", None) or ""
        if not markdown or not isinstance(markdown, str):
            raise ScrapeError("Firecrawl result had no markdown/content")
        # Login wall detection
        if re.search(r"sign\s*in|log\s*in|login\s+required", markdown, re.I):
            raise ScrapeError("Job page requires login; could not scrape content")
        return _clean_markdown(markdown)
    except ScrapeError:
        raise
    except Exception as e:
        raise ScrapeError(f"Firecrawl failed: {e}") from e


def _scrape_playwright(url: str, timeout_seconds: int) -> str:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise ScrapeError("Playwright not installed; install with: pip install playwright && playwright install") from e

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_default_timeout(timeout_seconds * 1000)
            for attempt in range(2):
                try:
                    page.goto(url, wait_until="domcontentloaded")
                    page.wait_for_timeout(2000)
                    # LinkedIn: job description is in a section with id like JobDetails_AboutTheJob or similar
                    text = None
                    for sel in [
                        "[id*='JobDetails']",
                        "[id*='AboutTheJob']",
                        "[id*='job-details']",
                        ".jobs-description__content",
                        ".jobs-description",
                        "[data-test-id='job-description']",
                        ".job-view-layout",
                        "main",
                        "article",
                        "body",
                    ]:
                        el = page.locator(sel).first
                        if el.count() > 0:
                            raw = el.inner_text()
                            if raw and len(raw.strip()) > 100:
                                text = raw
                                break
                    if not text or len(text.strip()) < 50:
                        text = page.locator("body").inner_text() or ""
                    if not text or len(text.strip()) < 50:
                        raise ScrapeError("Page had insufficient job content")
                    # Only treat as login wall when content is short and clearly a login prompt
                    # (LinkedIn often has "Sign in" in nav but still shows job description)
                    has_login_phrase = bool(re.search(r"sign\s*in|log\s*in|login\s+to\s+view", text, re.I))
                    if has_login_phrase and len(text.strip()) < 400:
                        raise ScrapeError("Job page requires login; could not scrape content")
                    # Convert plain text to simple markdown (paragraphs)
                    markdown = "\n\n".join(p.strip() for p in text.split("\n") if p.strip())
                    return _clean_markdown(markdown)
                except Exception as e:
                    if attempt == 0 and ("timeout" in str(e).lower() or "Timeout" in str(type(e).__name__)):
                        continue
                    raise ScrapeError(f"Playwright scrape failed: {e}") from e
        finally:
            browser.close()

    raise ScrapeError("Playwright could not extract job content")


def _clean_markdown(md: str) -> str:
    """Strip heavy nav/footer and normalize whitespace."""
    lines = md.strip().split("\n")
    # Drop very short lines that look like nav (e.g. "Home", "Jobs")
    filtered = [ln for ln in lines if len(ln.strip()) > 2 or ln.strip() == ""]
    return "\n".join(filtered).strip()
