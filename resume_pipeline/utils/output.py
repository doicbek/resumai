"""OutputHandler protocol: abstraction for pipeline-to-UI communication."""

from __future__ import annotations

from typing import Protocol


class OutputHandler(Protocol):
    """Interface for pipeline output. Implemented by CLIOutputHandler (console) and TUIOutputHandler."""

    def step(self, name: str, detail: str = "") -> None:
        """Pipeline step header."""
        ...

    def info(self, msg: str) -> None:
        """Informational line."""
        ...

    def success(self, msg: str) -> None:
        """Success line."""
        ...

    def bullet_list(self, title: str, items: list[str]) -> None:
        """Title followed by numbered items."""
        ...

    def diff_line(self, index: int, total: int, summary: str, dry_run: bool = False) -> None:
        """Single applied (or would-apply) edit line."""
        ...

    def summary_block(self, text: str) -> None:
        """Final summary block."""
        ...

    def discussion_output(self, role: str, content: str) -> None:
        """Agent discussion output (HM or PM)."""
        ...

    def path_saved(self, path: str) -> None:
        """Where the output was saved."""
        ...

    def ask_questions(self, questions: list[str]) -> list[tuple[str, str]]:
        """Display follow-up questions, collect answers. Returns (question, answer) pairs."""
        ...
