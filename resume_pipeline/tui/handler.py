"""TUI OutputHandler: bridges pipeline events to Textual messages."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from textual.message import Message

if TYPE_CHECKING:
    from textual.app import App


# ── Textual Messages posted by the handler ──────────────────────────


class StepMessage(Message):
    def __init__(self, name: str, detail: str = "") -> None:
        super().__init__()
        self.name = name
        self.detail = detail


class InfoMessage(Message):
    def __init__(self, text: str) -> None:
        super().__init__()
        self.text = text


class SuccessMessage(Message):
    def __init__(self, text: str) -> None:
        super().__init__()
        self.text = text


class BulletListMessage(Message):
    def __init__(self, title: str, items: list[str]) -> None:
        super().__init__()
        self.title = title
        self.items = items


class DiffLineMessage(Message):
    def __init__(self, index: int, total: int, summary: str, dry_run: bool = False) -> None:
        super().__init__()
        self.index = index
        self.total = total
        self.summary = summary
        self.dry_run = dry_run


class SummaryBlockMessage(Message):
    def __init__(self, text: str) -> None:
        super().__init__()
        self.text = text


class DiscussionMessage(Message):
    def __init__(self, role: str, content: str) -> None:
        super().__init__()
        self.role = role
        self.content = content


class PathSavedMessage(Message):
    def __init__(self, path: str) -> None:
        super().__init__()
        self.path = path


class AskQuestionsMessage(Message):
    def __init__(
        self,
        questions: list[str],
        response_event: threading.Event,
        response_container: list,
    ) -> None:
        super().__init__()
        self.questions = questions
        self.response_event = response_event
        self.response_container = response_container


class PipelineDoneMessage(Message):
    def __init__(self, result: str) -> None:
        super().__init__()
        self.result = result


class PipelineErrorMessage(Message):
    def __init__(self, error: str) -> None:
        super().__init__()
        self.error = error


# ── OutputHandler implementation ────────────────────────────────────


class TUIOutputHandler:
    """OutputHandler that posts Textual Messages. Thread-safe via app.post_message()."""

    def __init__(self, app: App) -> None:
        self._app = app

    def step(self, name: str, detail: str = "") -> None:
        self._app.post_message(StepMessage(name, detail))

    def info(self, msg: str) -> None:
        self._app.post_message(InfoMessage(msg))

    def success(self, msg: str) -> None:
        self._app.post_message(SuccessMessage(msg))

    def bullet_list(self, title: str, items: list[str]) -> None:
        self._app.post_message(BulletListMessage(title, items))

    def diff_line(self, index: int, total: int, summary: str, dry_run: bool = False) -> None:
        self._app.post_message(DiffLineMessage(index, total, summary, dry_run))

    def summary_block(self, text: str) -> None:
        self._app.post_message(SummaryBlockMessage(text))

    def discussion_output(self, role: str, content: str) -> None:
        self._app.post_message(DiscussionMessage(role, content))

    def path_saved(self, path: str) -> None:
        self._app.post_message(PathSavedMessage(path))

    def ask_questions(self, questions: list[str]) -> list[tuple[str, str]]:
        event = threading.Event()
        container: list[tuple[str, str]] = []
        self._app.post_message(AskQuestionsMessage(questions, event, container))
        event.wait()  # blocks worker thread until TUI collects answers
        return container
