"""ResumAI TUI — Textual app with pipeline runner and skills editor."""

from __future__ import annotations

from pathlib import Path

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import (
    Button,
    Footer,
    Header,
    Input,
    Label,
    RichLog,
    Static,
    Switch,
    TextArea,
)

from resume_pipeline.tui.handler import (
    AskQuestionsMessage,
    BulletListMessage,
    DiffLineMessage,
    DiscussionMessage,
    InfoMessage,
    PathSavedMessage,
    PipelineDoneMessage,
    PipelineErrorMessage,
    StepMessage,
    SuccessMessage,
    SummaryBlockMessage,
    TUIOutputHandler,
)

# ── Pipeline step names (for progress tracking) ─────────────────────

PIPELINE_STEPS = [
    "Scrape",
    "Extract",
    "Copy",
    "Load",
    "Skills",
    "Discussion",
    "Follow-up",
    "Recommendations",
    "Apply edits",
    "Shorten",
    "Highlight",
    "Summarize",
    "Export",
]


# ── Run Screen ───────────────────────────────────────────────────────


class RunScreen(Screen):
    BINDINGS = [
        Binding("ctrl+e", "switch_skills", "Skills Editor"),
    ]

    CSS = """
    #config-bar {
        height: 3;
        dock: top;
        layout: horizontal;
        padding: 0 1;
        background: $surface;
    }
    #config-bar > Label {
        padding: 1 1 0 0;
        width: auto;
    }
    #url-input {
        width: 1fr;
    }
    #output-input {
        width: 30;
    }
    #dry-run-label {
        padding: 1 0 0 1;
    }
    #dry-run-switch {
        padding: 0 1 0 0;
    }
    #run-btn {
        min-width: 10;
    }
    #main-content {
        layout: horizontal;
        height: 1fr;
    }
    #step-panel {
        width: 32;
        border-right: solid $primary-background;
        padding: 1;
    }
    #step-panel > .step-item {
        height: 1;
    }
    #log-panel {
        width: 1fr;
        padding: 0 1;
    }
    #question-panel {
        dock: bottom;
        height: auto;
        max-height: 50%;
        display: none;
        background: $surface;
        padding: 1;
        border-top: solid $accent;
    }
    #question-panel.visible {
        display: block;
    }
    #question-submit {
        margin-top: 1;
    }
    """

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="config-bar"):
            yield Label("URL:")
            yield Input(placeholder="LinkedIn job URL...", id="url-input")
            yield Label("Output:", id="output-label")
            yield Input(value="output/tailored_resume.pdf", id="output-input")
            yield Label("Dry run", id="dry-run-label")
            yield Switch(value=False, id="dry-run-switch")
            yield Button("Run", variant="primary", id="run-btn")
        with Horizontal(id="main-content"):
            with VerticalScroll(id="step-panel"):
                for step_name in PIPELINE_STEPS:
                    yield Static(f"  {step_name}", classes="step-item", id=f"step-{step_name.lower().replace(' ', '-')}")
            yield RichLog(id="log-panel", highlight=True, markup=True, wrap=True)
        with Vertical(id="question-panel"):
            yield Label("Follow-up Questions", id="question-title")
            yield VerticalScroll(id="question-inputs")
            yield Button("Submit Answers", variant="primary", id="question-submit")
        yield Footer()

    def _log(self, text: str) -> None:
        self.query_one("#log-panel", RichLog).write(text)

    def _update_step(self, name: str, status: str = "running") -> None:
        icons = {"pending": "  ", "running": "▸ ", "done": "✓ ", "failed": "✗ "}
        icon = icons.get(status, "  ")
        step_id = f"step-{name.lower().replace(' ', '-')}"
        try:
            widget = self.query_one(f"#{step_id}", Static)
            widget.update(f"{icon}{name}")
        except Exception:
            pass

    def _mark_current_step(self, name: str) -> None:
        """Mark previous steps as done, current as running."""
        found = False
        for step_name in PIPELINE_STEPS:
            if step_name == name:
                found = True
                self._update_step(step_name, "running")
            elif not found:
                self._update_step(step_name, "done")

    # ── Button handlers ──

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "run-btn":
            self._start_pipeline()
        elif event.button.id == "question-submit":
            self._submit_answers()

    def _start_pipeline(self) -> None:
        url = self.query_one("#url-input", Input).value.strip()
        if not url:
            self._log("[bold red]Please enter a job URL.[/]")
            return
        self.query_one("#run-btn", Button).disabled = True
        # Reset step indicators
        for step_name in PIPELINE_STEPS:
            self._update_step(step_name, "pending")
        self._log(f"[bold cyan]Starting pipeline for:[/] {url}\n")
        self._run_pipeline(url)

    @work(thread=True)
    def _run_pipeline(self, url: str) -> None:
        from dotenv import load_dotenv

        load_dotenv()

        from resume_pipeline.pipeline import PipelineError, run_pipeline

        handler = TUIOutputHandler(self.app)
        dry_run = self.query_one("#dry-run-switch", Switch).value
        output_path = self.query_one("#output-input", Input).value.strip() or None

        try:
            result = run_pipeline(
                url,
                dry_run=dry_run,
                output_path=output_path,
                output_handler=handler,
            )
            self.app.post_message(PipelineDoneMessage(result))
        except PipelineError as e:
            self.app.post_message(PipelineErrorMessage(f"[{e.step}] {e.message}"))
        except Exception as e:
            self.app.post_message(PipelineErrorMessage(str(e)))

    # ── Pipeline message handlers ──

    def on_step_message(self, message: StepMessage) -> None:
        self._mark_current_step(message.name)
        detail = f" [dim]{message.detail}[/]" if message.detail else ""
        self._log(f"\n[bold cyan]▸ {message.name}[/]{detail}")

    def on_info_message(self, message: InfoMessage) -> None:
        self._log(f"[dim]  {message.text}[/]")

    def on_success_message(self, message: SuccessMessage) -> None:
        self._log(f"[green]  ✓ {message.text}[/]")

    def on_bullet_list_message(self, message: BulletListMessage) -> None:
        self._log(f"[bold]{message.title}[/]")
        for i, item in enumerate(message.items, 1):
            self._log(f"  [magenta]{i}.[/] {item}")

    def on_diff_line_message(self, message: DiffLineMessage) -> None:
        if message.dry_run:
            self._log(f"[dim]  [{message.index}] Would apply:[/] {message.summary}")
        else:
            self._log(f"[yellow]  [{message.index}/{message.total}][/] {message.summary}")

    def on_summary_block_message(self, message: SummaryBlockMessage) -> None:
        self._log("")
        self._log("[bold blue]Summary[/]")
        self._log(f"[dim]{'─' * 50}[/]")
        for line in (message.text or "").strip().split("\n"):
            self._log(f"  {line}")

    def on_discussion_message(self, message: DiscussionMessage) -> None:
        self._log("")
        self._log(f"[bold magenta]  ╭─ {message.role}[/]")
        self._log("[dim]  │[/]")
        for line in (message.content or "").strip().split("\n"):
            self._log(f"  [dim]│[/] {line}")
        self._log("[dim]  ╰─[/]")

    def on_path_saved_message(self, message: PathSavedMessage) -> None:
        self._log(f"[bold green]  ✓ Saved: {message.path}[/]")

    def on_pipeline_done_message(self, message: PipelineDoneMessage) -> None:
        # Mark all steps done
        for step_name in PIPELINE_STEPS:
            self._update_step(step_name, "done")
        self._log(f"\n[bold green]Pipeline complete![/] {message.result}")
        self.query_one("#run-btn", Button).disabled = False

    def on_pipeline_error_message(self, message: PipelineErrorMessage) -> None:
        self._log(f"\n[bold red]Pipeline failed:[/] {message.error}")
        self.query_one("#run-btn", Button).disabled = False

    # ── Follow-up questions ──

    _question_event = None
    _question_container = None

    def on_ask_questions_message(self, message: AskQuestionsMessage) -> None:
        self._question_event = message.response_event
        self._question_container = message.response_container

        container = self.query_one("#question-inputs", VerticalScroll)
        container.remove_children()
        for i, q in enumerate(message.questions):
            container.mount(Label(f"{i + 1}. {q}"))
            container.mount(Input(placeholder="Your answer (Enter to skip)...", id=f"qa-{i}"))

        panel = self.query_one("#question-panel")
        panel.add_class("visible")
        self._log("\n[bold cyan]▸ Follow-up questions[/] (answer below)")

    def _submit_answers(self) -> None:
        if not self._question_event or self._question_container is None:
            return

        container = self.query_one("#question-inputs", VerticalScroll)
        inputs = container.query(Input)
        labels = container.query(Label)

        answers: list[tuple[str, str]] = []
        for label, inp in zip(labels, inputs):
            q_text = str(label.renderable).split(". ", 1)[-1] if hasattr(label, "renderable") else ""
            answers.append((q_text, inp.value.strip()))

        self._question_container.clear()
        self._question_container.extend(answers)

        panel = self.query_one("#question-panel")
        panel.remove_class("visible")

        self._question_event.set()
        self._question_event = None
        self._question_container = None

    # ── Navigation ──

    def action_switch_skills(self) -> None:
        self.app.push_screen(SkillsScreen())


# ── Skills Editor Screen ─────────────────────────────────────────────


class SkillsScreen(Screen):
    BINDINGS = [
        Binding("ctrl+s", "save", "Save"),
        Binding("escape", "cancel", "Back"),
    ]

    CSS = """
    #skills-header {
        dock: top;
        height: 3;
        padding: 1;
        background: $surface;
    }
    #skills-editor {
        height: 1fr;
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self._skills_path = self._find_skills_path()

    def _find_skills_path(self) -> Path:
        """Resolve skills file path using same logic as the pipeline."""
        import os

        env_path = os.environ.get("ADDITIONAL_SKILLS_PATH", "").strip()
        if env_path:
            return Path(env_path)
        for name in ("skills.txt", "skills.md", "additional_skills.txt"):
            p = Path(name)
            if p.is_file():
                return p
        return Path("skills.txt")

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(
            f"[bold]Skills Editor[/] — {self._skills_path}  |  Ctrl+S to save, Esc to go back",
            id="skills-header",
        )
        content = ""
        if self._skills_path.is_file():
            content = self._skills_path.read_text(encoding="utf-8")
        yield TextArea(content, language="markdown", id="skills-editor")
        yield Footer()

    def action_save(self) -> None:
        editor = self.query_one("#skills-editor", TextArea)
        self._skills_path.write_text(editor.text, encoding="utf-8")
        self.notify(f"Saved to {self._skills_path}")

    def action_cancel(self) -> None:
        self.app.pop_screen()


# ── Main App ─────────────────────────────────────────────────────────


class ResumAIApp(App):
    TITLE = "ResumAI"
    SUB_TITLE = "Resume Tailoring Pipeline"

    BINDINGS = [
        Binding("ctrl+q", "quit", "Quit"),
    ]

    CSS = """
    Screen {
        background: $background;
    }
    """

    def on_mount(self) -> None:
        self.push_screen(RunScreen())
