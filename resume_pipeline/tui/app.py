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
        Binding("ctrl+r", "toggle_refiner", "Refiner"),
        Binding("escape", "cancel", "Back"),
    ]

    CSS = """
    #skills-header {
        dock: top;
        height: 3;
        padding: 1;
        background: $surface;
    }
    #skills-main {
        layout: horizontal;
        height: 1fr;
    }
    #skills-editor {
        width: 1fr;
    }
    #refiner-panel {
        width: 45;
        display: none;
        border-left: solid $primary-background;
        padding: 0 1;
    }
    #refiner-panel.visible {
        display: block;
    }
    #refiner-header {
        height: 1;
        margin-bottom: 1;
    }
    #refiner-input {
        height: 8;
    }
    #refiner-buttons {
        height: 3;
        layout: horizontal;
    }
    #refiner-buttons > Button {
        margin-right: 1;
    }
    #refiner-conversation {
        height: 1fr;
        margin-top: 1;
    }
    #refiner-reply-bar {
        height: 3;
        layout: horizontal;
        display: none;
    }
    #refiner-reply-bar.visible {
        display: block;
    }
    #refiner-reply-input {
        width: 1fr;
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self._skills_path = self._find_skills_path()
        self._pending_skills: str = ""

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
            f"[bold]Skills Editor[/] — {self._skills_path}  |  Ctrl+S save, Ctrl+R refiner, Esc back",
            id="skills-header",
        )
        with Horizontal(id="skills-main"):
            content = ""
            if self._skills_path.is_file():
                content = self._skills_path.read_text(encoding="utf-8")
            yield TextArea(content, language="markdown", id="skills-editor")
            with Vertical(id="refiner-panel"):
                yield Static("[bold magenta]Skill Refiner[/]", id="refiner-header")
                yield TextArea(
                    "",
                    id="refiner-input",
                )
                with Horizontal(id="refiner-buttons"):
                    yield Button("Refine", variant="primary", id="refine-btn")
                    yield Button("Accept", variant="success", id="accept-btn", disabled=True)
                    yield Button("Clear", id="clear-refiner-btn")
                yield RichLog(id="refiner-conversation", highlight=True, markup=True, wrap=True)
                with Horizontal(id="refiner-reply-bar"):
                    yield Input(placeholder="Answer...", id="refiner-reply-input")
                    yield Button("Send", variant="primary", id="reply-btn")
        yield Footer()

    def _refiner_log(self, text: str) -> None:
        self.query_one("#refiner-conversation", RichLog).write(text)

    def action_save(self) -> None:
        editor = self.query_one("#skills-editor", TextArea)
        self._skills_path.write_text(editor.text, encoding="utf-8")
        self.notify(f"Saved to {self._skills_path}")

    def action_cancel(self) -> None:
        self.app.pop_screen()

    def action_toggle_refiner(self) -> None:
        panel = self.query_one("#refiner-panel")
        if panel.has_class("visible"):
            panel.remove_class("visible")
        else:
            panel.add_class("visible")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "refine-btn":
            self._refine_skills()
        elif event.button.id == "accept-btn":
            self._accept_skills()
        elif event.button.id == "clear-refiner-btn":
            self._clear_refiner()
        elif event.button.id == "reply-btn":
            self._send_reply()

    def _refine_skills(self) -> None:
        raw_input = self.query_one("#refiner-input", TextArea).text.strip()
        if not raw_input:
            self.notify("Write some rough notes first!", severity="warning")
            return
        existing = self.query_one("#skills-editor", TextArea).text
        self.query_one("#refine-btn", Button).disabled = True
        self._refiner_log(f"[dim]You:[/] {raw_input[:200]}{'...' if len(raw_input) > 200 else ''}")
        self._refiner_log("[dim]Refining...[/]")
        self._call_refiner(raw_input, existing)

    @work(thread=True)
    def _call_refiner(self, raw_input: str, existing_skills: str) -> None:
        from dotenv import load_dotenv

        load_dotenv()

        from resume_pipeline.config import get_config
        from resume_pipeline.llm.client import completion_text

        config = get_config()

        system = (
            "You are a skill-writing assistant for a resume skills file. "
            "The user will give you rough notes, bullet points, or incoherent descriptions of things they can do. "
            "Your job is to polish these into well-structured skill entries in this markdown format:\n\n"
            "- Skill Name (proficiency): Evidence or description\n\n"
            "Where (proficiency) is optional (use: expert, proficient, familiar) and the evidence after ':' is optional.\n\n"
            "Rules:\n"
            "- Be concise but specific — quantify where possible\n"
            "- Use technical language appropriate for a resume\n"
            "- Group related items if they fit a single skill entry\n"
            "- If the user's input is ambiguous or you need more detail, ask 1-3 short clarifying questions "
            "prefixed with 'QUESTION:' (one per line). Only ask when genuinely needed.\n"
            "- If you can reasonably infer additional related skills the user likely has, suggest them "
            "prefixed with 'SUGGESTION:' (one per line)\n"
            "- Output polished skills as lines starting with '- ' (the actual entries)\n"
            "- If you suggest a section header, prefix with '# '\n"
            "- Do NOT repeat skills already in the existing file\n"
        )

        existing_block = (
            f"\n\nExisting skills file (do not duplicate these):\n{existing_skills[:3000]}"
            if existing_skills.strip()
            else ""
        )

        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": f"Polish these rough notes into skill entries:\n\n{raw_input}{existing_block}"},
        ]

        try:
            response = completion_text(
                messages,
                model=config.OPENAI_MODEL,
                timeout_seconds=config.OPENAI_TIMEOUT_SECONDS,
                max_retries=config.OPENAI_MAX_RETRIES,
            )
            self.app.call_from_thread(self._handle_refiner_response, response, messages)
        except Exception as e:
            self.app.call_from_thread(self._refiner_log, f"[bold red]Error:[/] {e}")
            self.app.call_from_thread(
                lambda: self.query_one("#refine-btn", Button).__setattr__("disabled", False)
            )

    def _handle_refiner_response(self, response: str, messages: list) -> None:
        self.query_one("#refine-btn", Button).disabled = False
        self._refiner_messages = messages + [{"role": "assistant", "content": response}]

        lines = response.strip().split("\n")
        questions = [l for l in lines if l.strip().startswith("QUESTION:")]
        suggestions = [l for l in lines if l.strip().startswith("SUGGESTION:")]
        skill_lines = [l for l in lines if l.strip().startswith("- ") or l.strip().startswith("# ")]

        # Display the response
        if skill_lines:
            self._refiner_log("\n[bold green]Polished skills:[/]")
            for line in skill_lines:
                self._refiner_log(f"  {line}")
            self._pending_skills = "\n".join(skill_lines)
            self.query_one("#accept-btn", Button).disabled = False

        if suggestions:
            self._refiner_log("\n[bold blue]Suggestions:[/]")
            for s in suggestions:
                text = s.strip().removeprefix("SUGGESTION:").strip()
                self._refiner_log(f"  [blue]+ {text}[/]")

        if questions:
            self._refiner_log("\n[bold yellow]Questions:[/]")
            for q in questions:
                text = q.strip().removeprefix("QUESTION:").strip()
                self._refiner_log(f"  [yellow]? {text}[/]")
            # Show reply bar
            reply_bar = self.query_one("#refiner-reply-bar")
            reply_bar.add_class("visible")
            self.query_one("#refiner-reply-input", Input).focus()

    def _send_reply(self) -> None:
        reply_input = self.query_one("#refiner-reply-input", Input)
        reply = reply_input.value.strip()
        if not reply:
            return
        reply_input.value = ""

        if not hasattr(self, "_refiner_messages"):
            return

        self._refiner_log(f"\n[dim]You:[/] {reply}")
        self._refiner_log("[dim]Refining...[/]")

        self._refiner_messages.append({"role": "user", "content": reply})
        existing = self.query_one("#skills-editor", TextArea).text
        self._continue_refiner(list(self._refiner_messages), existing)

    @work(thread=True)
    def _continue_refiner(self, messages: list, existing_skills: str) -> None:
        from dotenv import load_dotenv

        load_dotenv()

        from resume_pipeline.config import get_config
        from resume_pipeline.llm.client import completion_text

        config = get_config()

        try:
            response = completion_text(
                messages,
                model=config.OPENAI_MODEL,
                timeout_seconds=config.OPENAI_TIMEOUT_SECONDS,
                max_retries=config.OPENAI_MAX_RETRIES,
            )
            self.app.call_from_thread(self._handle_refiner_response, response, messages)
        except Exception as e:
            self.app.call_from_thread(self._refiner_log, f"[bold red]Error:[/] {e}")

    def _accept_skills(self) -> None:
        if not self._pending_skills:
            return
        editor = self.query_one("#skills-editor", TextArea)
        current = editor.text
        if current and not current.endswith("\n"):
            current += "\n"
        editor.text = current + self._pending_skills + "\n"
        self._refiner_log("\n[bold green]✓ Skills added to editor.[/] Don't forget to Ctrl+S to save.")
        self._pending_skills = ""
        self.query_one("#accept-btn", Button).disabled = True

    def _clear_refiner(self) -> None:
        self.query_one("#refiner-input", TextArea).text = ""
        self.query_one("#refiner-conversation", RichLog).clear()
        self.query_one("#refiner-reply-bar").remove_class("visible")
        self.query_one("#accept-btn", Button).disabled = True
        self._pending_skills = ""
        if hasattr(self, "_refiner_messages"):
            del self._refiner_messages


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
