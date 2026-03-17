"""Streamlined, beautiful terminal output for the pipeline. Uses ANSI colors when stdout is a TTY."""

import os
import sys

# ANSI codes (widely supported: Windows 10+, PowerShell, WT, Unix)
RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
CYAN = "\033[36m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
MAGENTA = "\033[35m"
BLUE = "\033[34m"

# Use colors only when stdout is a TTY and NO_COLOR is not set
def _use_color() -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()


def _wrap(code: str, text: str) -> str:
    return f"{code}{text}{RESET}" if _use_color() else text


def step(name: str, detail: str = "") -> None:
    """Print a pipeline step header."""
    label = _wrap(CYAN + BOLD, f"▸ {name}")
    if detail:
        label += " " + _wrap(DIM, detail)
    print(label, flush=True)


def info(msg: str) -> None:
    """Print an informational line."""
    print(_wrap(DIM, f"  {msg}"), flush=True)


def success(msg: str) -> None:
    """Print a success line."""
    print(_wrap(GREEN, f"  ✓ {msg}"), flush=True)


def bullet_list(title: str, items: list[str], indent: str = "  ") -> None:
    """Print a title followed by numbered bullet items."""
    print(_wrap(BOLD, title), flush=True)
    for i, item in enumerate(items, 1):
        print(f"{indent}{_wrap(MAGENTA, str(i) + '.')} {item}", flush=True)


def diff_line(index: int, total: int, summary: str, dry_run: bool = False) -> None:
    """Print a single applied (or would-apply) edit line."""
    prefix = _wrap(YELLOW, f"  [{index}/{total}]")
    if dry_run:
        prefix = _wrap(DIM, f"  [{index}] Would apply:")
    print(f"{prefix} {summary}", flush=True)


def summary_block(text: str) -> None:
    """Print a final summary block (e.g. resume diff summary)."""
    lines = (text or "").strip().split("\n")
    if not lines:
        return
    print(flush=True)
    print(_wrap(BLUE + BOLD, "Summary"), flush=True)
    print(_wrap(DIM, "─" * 50), flush=True)
    for line in lines:
        print(f"  {line}", flush=True)
    print(flush=True)


def discussion_output(role: str, content: str) -> None:
    """Print an agent's discussion output (HM or PM) in a readable block."""
    print(flush=True)
    print(_wrap(MAGENTA + BOLD, f"  ╭─ {role}"), flush=True)
    print(_wrap(DIM, "  │"), flush=True)
    for line in (content or "").strip().split("\n"):
        print(f"  {_wrap(DIM, '│')} {line}", flush=True)
    print(_wrap(DIM, "  ╰─"), flush=True)
    print(flush=True)


def path_saved(path: str) -> None:
    """Print where the output was saved."""
    print(_wrap(GREEN + BOLD, f"  ✓ Saved: {path}"), flush=True)


def ask_questions(questions: list[str]) -> list[tuple[str, str]]:
    """Display follow-up questions and collect user answers via stdin. Returns list of (question, answer) tuples. Empty answer means the user skipped."""
    print(flush=True)
    print(_wrap(CYAN + BOLD, "▸ Follow-up questions"), flush=True)
    print(_wrap(DIM, "  (Press Enter to skip a question)"), flush=True)
    print(flush=True)
    results: list[tuple[str, str]] = []
    for i, question in enumerate(questions, 1):
        print(f"  {_wrap(MAGENTA, str(i) + '.')} {question}", flush=True)
        answer = input(_wrap(DIM, "     → ")).strip()
        results.append((question, answer))
        print(flush=True)
    return results


class CLIOutputHandler:
    """OutputHandler implementation that delegates to module-level console functions."""

    def step(self, name: str, detail: str = "") -> None:
        step(name, detail)

    def info(self, msg: str) -> None:
        info(msg)

    def success(self, msg: str) -> None:
        success(msg)

    def bullet_list(self, title: str, items: list[str]) -> None:
        bullet_list(title, items)

    def diff_line(self, index: int, total: int, summary: str, dry_run: bool = False) -> None:
        diff_line(index, total, summary, dry_run)

    def summary_block(self, text: str) -> None:
        summary_block(text)

    def discussion_output(self, role: str, content: str) -> None:
        discussion_output(role, content)

    def path_saved(self, path: str) -> None:
        path_saved(path)

    def ask_questions(self, questions: list[str]) -> list[tuple[str, str]]:
        return ask_questions(questions)
