#!/usr/bin/env python3
"""CLI entrypoint: python run.py linkedin-url [--dry-run] [--output output/custom.pdf]"""

import argparse
import logging
import sys

from dotenv import load_dotenv

from resume_pipeline.config import get_config
from resume_pipeline.pipeline import PipelineError, run_pipeline
from resume_pipeline.utils.logging import configure_logging


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Tailor resume to a LinkedIn job posting and export PDF.")
    parser.add_argument("url", nargs="?", metavar="linkedin-url", help="URL of the LinkedIn job posting")
    parser.add_argument("--tui", action="store_true", help="Launch interactive TUI")
    parser.add_argument("--dry-run", action="store_true", help="Compute and log edits without applying or exporting")
    parser.add_argument(
        "--output",
        default="output/tailored_resume.pdf",
        metavar="path",
        help="Output PDF path (default: output/tailored_resume.pdf)",
    )
    args = parser.parse_args()

    # TUI mode
    if args.tui:
        from resume_pipeline.tui.app import ResumAIApp

        app = ResumAIApp()
        app.run()
        return 0

    # CLI mode requires URL
    if not args.url:
        parser.error("url is required (or use --tui for interactive mode)")

    configure_logging(level=logging.ERROR)
    try:
        get_config()
    except Exception as e:
        print(f"Configuration error: {e}", file=sys.stderr)
        return 1

    try:
        result = run_pipeline(args.url, dry_run=args.dry_run, output_path=args.output)
        if args.dry_run:
            print("Pipeline completed successfully (dry-run).")
            print("No PDF written.")
        else:
            print("Pipeline completed successfully.")
            print(f"PDF saved to: {result}")
        return 0
    except PipelineError as e:
        print(f"Pipeline failed: {e}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Pipeline failed: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
