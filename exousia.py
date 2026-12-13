"""
EXOUSIA — Creator Brain Terminal
Full TUI control center for the Creator Brain pipeline.
"""

import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from datetime import datetime

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, ScrollableContainer
from textual.reactive import reactive
from textual.screen import Screen, ModalScreen
from textual.widgets import (
    Button, DataTable, Footer, Header, Input, Label,
    Log, ProgressBar, RichLog, Rule, Static, TabbedContent, TabPane,
)
from textual import work, on
from rich.text import Text
from rich.panel import Panel
from rich.table import Table
from rich import box

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

BRAND_GREEN   = "#00FFB2"
BRAND_DARK    = "#0A0A0A"
BRAND_NAVY    = "#1A1A2E"
BRAND_LIGHT   = "#F0F0F0"
BRAND_MUTED   = "#888888"
BRAND_ORANGE  = "#FF6B35"

EXOUSIA_CSS = """
Screen {
    background: #0A0A0A;
    color: #F0F0F0;
}

Header {
    background: #1A1A2E;
    color: #00FFB2;
    text-style: bold;
}

Footer {
    background: #1A1A2E;
    color: #888888;
}

TabbedContent {
    background: #0A0A0A;
}

TabPane {
    background: #0A0A0A;
    padding: 1 2;
}

.tab-active {
    color: #00FFB2;
}

/* ── Dashboard ── */
#dashboard {
    layout: grid;
    grid-size: 2 2;
    grid-gutter: 1;
    padding: 1;
}

.stat-box {
    border: solid #1A1A2E;
    padding: 1 2;
    background: #0D0D1A;
    height: 7;
}

.stat-title {
    color: #888888;
    text-style: bold;
}

.stat-value {
    color: #00FFB2;
    text-style: bold;
}

/* ── Run Panel ── */
#run-panel {
    layout: vertical;
    padding: 1;
}

#video-input {
    margin: 1 0;
    border: solid #1A1A2E;
    background: #0D0D1A;
    color: #F0F0F0;
    width: 100%;
}

#video-input:focus {
    border: solid #00FFB2;
}

#run-controls {
    layout: horizontal;
    height: 5;
    margin: 1 0;
}

#btn-run {
    background: #00FFB2;
    color: #0A0A0A;
    margin-right: 1;
    text-style: bold;
}

#btn-run:hover {
    background: #00CC8E;
}

#btn-skip-telegram {
    background: #1A1A2E;
    color: #F0F0F0;
    margin-right: 1;
    border: solid #888888;
}

#btn-skip-telegram.active {
    background: #FF6B35;
    color: #0A0A0A;
    border: solid #FF6B35;
}

#btn-clear-log {
    background: #1A1A2E;
    color: #888888;
    border: solid #333;
}

#pipeline-log {
    border: solid #1A1A2E;
    background: #050510;
    height: 1fr;
    margin-top: 1;
}

#progress-bar {
    margin: 1 0;
}

/* ── Clips Panel ── */
#clips-panel {
    padding: 1;
}

#clips-table {
    height: 1fr;
    border: solid #1A1A2E;
}

/* ── Corpus Panel ── */
#corpus-panel {
    padding: 1;
}

#corpus-input {
    margin: 1 0;
    border: solid #1A1A2E;
    background: #0D0D1A;
    color: #F0F0F0;
    width: 100%;
}

#corpus-input:focus {
    border: solid #00FFB2;
}

.section-title {
    color: #00FFB2;
    text-style: bold;
    margin-bottom: 1;
}

.muted {
    color: #888888;
}

.error-text {
    color: #FF6B35;
}

.success-text {
    color: #00FFB2;
}

/* ── Status bar ── */
#status-bar {
    height: 1;
    background: #1A1A2E;
    padding: 0 2;
    color: #888888;
    dock: bottom;
}

/* ── Faceless Panel ── */
#faceless-panel {
    layout: vertical;
    padding: 1;
}

#faceless-topic-input {
    margin: 1 0;
    border: solid #1A1A2E;
    background: #0D0D1A;
    color: #F0F0F0;
    width: 100%;
}

#faceless-topic-input:focus {
    border: solid #00FFB2;
}

#faceless-controls {
    layout: horizontal;
    height: 5;
    margin: 1 0;
}

#btn-run-faceless {
    background: #FF6B35;
    color: #0A0A0A;
    margin-right: 1;
    text-style: bold;
}

#btn-run-faceless:hover {
    background: #E05020;
}

#btn-clear-faceless-log {
    background: #1A1A2E;
    color: #888888;
    border: solid #333;
}

#faceless-log {
    border: solid #1A1A2E;
    background: #050510;
    height: 1fr;
    margin-top: 1;
}

.toggle-btn {
    background: #1A1A2E;
    color: #888888;
    border: solid #333;
    margin-right: 1;
    min-width: 10;
}

.toggle-btn.selected {
    background: #1A1A2E;
    color: #00FFB2;
    border: solid #00FFB2;
}

.platform-btn {
    background: #1A1A2E;
    color: #888888;
    border: solid #333;
    margin-right: 1;
    min-width: 12;
}

.platform-btn.selected {
    background: #1A1A2E;
    color: #00FFB2;
    border: solid #00FFB2;
}
"""


# ---------------------------------------------------------------------------
# Confirm Modal
# ---------------------------------------------------------------------------

class ConfirmModal(ModalScreen):
    """Simple yes/no confirmation dialog."""

    def __init__(self, message: str, **kwargs):
        super().__init__(**kwargs)
        self.message = message

    def compose(self) -> ComposeResult:
        with Container(id="confirm-dialog"):
            yield Static(self.message, id="confirm-msg")
            with Horizontal(id="confirm-buttons"):
                yield Button("Yes", id="btn-yes", variant="primary")
                yield Button("No", id="btn-no", variant="default")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "btn-yes")


# ---------------------------------------------------------------------------
# Dashboard Tab
# ---------------------------------------------------------------------------

class DashboardTab(Static):
    def compose(self) -> ComposeResult:
        with Container(id="dashboard"):
            with Container(classes="stat-box"):
                yield Label("PIPELINE RUNS", classes="stat-title")
                yield Label("0", id="stat-runs", classes="stat-value")
                yield Label("total since launch", classes="muted")
            with Container(classes="stat-box"):
                yield Label("CLIPS PRODUCED", classes="stat-title")
                yield Label("0", id="stat-clips", classes="stat-value")
                yield Label("passed gate + rendered", classes="muted")
            with Container(classes="stat-box"):
                yield Label("CORPUS DOCS", classes="stat-title")
                yield Label("0", id="stat-docs", classes="stat-value")
                yield Label("chunks in ChromaDB", classes="muted")
            with Container(classes="stat-box"):
                yield Label("LAST RUN", classes="stat-title")
                yield Label("—", id="stat-last-run", classes="stat-value")
                yield Label("", id="stat-last-status", classes="muted")

    def update_stats(self, runs: int, clips: int, docs: int, last_run: str, last_status: str):
        self.query_one("#stat-runs").update(str(runs))
        self.query_one("#stat-clips").update(str(clips))
        self.query_one("#stat-docs").update(str(docs))
        self.query_one("#stat-last-run").update(last_run)
        self.query_one("#stat-last-status").update(last_status)


# ---------------------------------------------------------------------------
# Run Tab
# ---------------------------------------------------------------------------

class RunTab(Static):
    skip_telegram: reactive[bool] = reactive(True)

    def compose(self) -> ComposeResult:
        with Vertical(id="run-panel"):
            yield Label("VIDEO PATH", classes="section-title")
            yield Input(
                placeholder="  /path/to/video.mp4  or  drag & drop path here",
                id="video-input",
            )
            yield Label("WHISPER MODEL", classes="section-title")
            with Horizontal():
                for m in ["tiny", "base", "small", "medium"]:
                    cls = "model-btn-active" if m == "base" else "model-btn"
                    yield Button(m, id=f"model-{m}", classes=cls)
            yield Label("", id="model-label", classes="muted")

            with Horizontal(id="run-controls"):
                yield Button("▶  RUN PIPELINE", id="btn-run")
                yield Button("⚡ AUTO-APPROVE: ON", id="btn-skip-telegram", classes="active")
                yield Button("✕ CLEAR LOG", id="btn-clear-log")

            yield Label("", id="run-status", classes="muted")
            yield RichLog(id="pipeline-log", highlight=True, markup=True, wrap=True)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn_id = event.button.id
        if btn_id == "btn-skip-telegram":
            self.skip_telegram = not self.skip_telegram
            btn = self.query_one("#btn-skip-telegram")
            if self.skip_telegram:
                btn.label = "⚡ AUTO-APPROVE: ON"
                btn.add_class("active")
            else:
                btn.label = "✉  TELEGRAM GATE"
                btn.remove_class("active")
        elif btn_id and btn_id.startswith("model-"):
            # highlight selected model
            for m in ["tiny", "base", "small", "medium"]:
                b = self.query_one(f"#model-{m}")
                if btn_id == f"model-{m}":
                    b.styles.background = BRAND_GREEN
                    b.styles.color = BRAND_DARK
                else:
                    b.styles.background = BRAND_NAVY
                    b.styles.color = BRAND_LIGHT
        elif btn_id == "btn-clear-log":
            self.query_one("#pipeline-log").clear()

    def get_selected_model(self) -> str:
        for m in ["tiny", "base", "small", "medium"]:
            b = self.query_one(f"#model-{m}")
            if str(b.styles.background) == BRAND_GREEN or b.has_class("model-btn-active"):
                return m
        return "base"

    def log(self, msg: str):
        self.query_one("#pipeline-log").write(msg)

    def set_status(self, msg: str, style: str = "muted"):
        label = self.query_one("#run-status")
        label.update(msg)
        label.set_class(style == "error", "error-text")
        label.set_class(style == "success", "success-text")
        label.set_class(style == "muted", "muted")


# ---------------------------------------------------------------------------
# Clips Tab
# ---------------------------------------------------------------------------

class ClipsTab(Static):
    def compose(self) -> ComposeResult:
        with Vertical(id="clips-panel"):
            yield Label("PRODUCED CLIPS", classes="section-title")
            yield DataTable(id="clips-table", cursor_type="row")

    def on_mount(self):
        table = self.query_one(DataTable)
        table.add_columns("#", "Time", "Score", "Brand", "Approval", "Hotspot", "Status", "Output")
        table.zebra_stripes = True

    def load_clips(self, clips: list[dict]):
        table = self.query_one(DataTable)
        table.clear()
        for i, c in enumerate(clips):
            start = c.get("start", 0)
            end = c.get("end", 0)
            score = c.get("score", 0)
            brand = c.get("brand_check_score", "-")
            approval = c.get("approval", "-")
            hotspot = c.get("hotspot_quadrant", "-")
            status = c.get("pipeline_status", "-")
            out = Path(c.get("output_path") or "").name or "-"

            score_text = Text(f"{score:.3f}", style=BRAND_GREEN if score >= 0.72 else BRAND_ORANGE)
            status_text = Text(status, style=BRAND_GREEN if status == "produced" else BRAND_ORANGE)

            table.add_row(
                str(i + 1),
                f"{start:.1f}→{end:.1f}s",
                score_text,
                f"{brand:.2f}" if isinstance(brand, float) else str(brand),
                approval,
                hotspot,
                status_text,
                out,
            )


# ---------------------------------------------------------------------------
# Corpus Tab
# ---------------------------------------------------------------------------

class CorpusTab(Static):
    def compose(self) -> ComposeResult:
        with Vertical(id="corpus-panel"):
            yield Label("CORPUS DIRECTORY", classes="section-title")
            yield Input(
                placeholder="  ./corpus/  — directory of .txt files to index",
                id="corpus-input",
                value="corpus",
            )
            with Horizontal():
                yield Button("⟳  INGEST CORPUS", id="btn-ingest")
                yield Button("✕  CLEAR BRAIN", id="btn-clear-brain")
            yield Rule()
            yield Label("INDEXED DOCUMENTS", classes="section-title")
            yield DataTable(id="corpus-table", cursor_type="row")
            yield Label("", id="corpus-status", classes="muted")

    def on_mount(self):
        table = self.query_one(DataTable)
        table.add_columns("Source File", "Chunks", "Status")
        table.zebra_stripes = True

    def set_status(self, msg: str, style: str = "muted"):
        label = self.query_one("#corpus-status")
        label.update(msg)
        label.set_class(style == "error", "error-text")
        label.set_class(style == "success", "success-text")

    def show_docs(self, files: list[dict]):
        table = self.query_one(DataTable)
        table.clear()
        for f in files:
            table.add_row(
                f.get("name", "-"),
                str(f.get("chunks", "-")),
                Text("indexed", style=BRAND_GREEN),
            )


# ---------------------------------------------------------------------------
# Faceless Tab
# ---------------------------------------------------------------------------

class FacelessTab(Static):
    """⑤ FACELESS — topic-to-video pipeline control."""

    _selected_voice: str       = "male_us"
    _selected_duration: int    = 60
    _selected_orientation: str = "vertical"
    _selected_platforms: set   = None

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._selected_platforms = {"youtube"}

    def compose(self) -> ComposeResult:
        with Vertical(id="faceless-panel"):
            yield Label("TOPIC", classes="section-title")
            yield Input(
                placeholder="  e.g. how AI is replacing manual workflows",
                id="faceless-topic-input",
            )

            yield Label("NICHE", classes="section-title")
            with Horizontal():
                for n in ["technology", "finance", "health", "business", "productivity"]:
                    cls = "toggle-btn selected" if n == "technology" else "toggle-btn"
                    yield Button(n, id=f"niche-{n}", classes=cls)

            yield Label("VOICE", classes="section-title")
            with Horizontal():
                for v, label in [("male_us","♂ US"), ("female_us","♀ US"),
                                  ("male_uk","♂ UK"), ("female_uk","♀ UK")]:
                    cls = "toggle-btn selected" if v == "male_us" else "toggle-btn"
                    yield Button(label, id=f"voice-{v}", classes=cls)

            yield Label("DURATION", classes="section-title")
            with Horizontal():
                for d in [30, 60, 90]:
                    cls = "toggle-btn selected" if d == 60 else "toggle-btn"
                    yield Button(f"{d}s", id=f"dur-{d}", classes=cls)

            yield Label("ORIENTATION", classes="section-title")
            with Horizontal():
                yield Button("⬜ Vertical 9:16",   id="orient-vertical",   classes="toggle-btn selected")
                yield Button("▬ Horizontal 16:9", id="orient-horizontal", classes="toggle-btn")

            yield Label("PLATFORMS", classes="section-title")
            with Horizontal():
                for pid, plabel in [("youtube","▶ YouTube"), ("tiktok","♪ TikTok"),
                                     ("instagram","📷 Instagram"), ("facebook","👥 Facebook")]:
                    cls = "platform-btn selected" if pid == "youtube" else "platform-btn"
                    yield Button(plabel, id=f"plat-{pid}", classes=cls)

            with Horizontal(id="faceless-controls"):
                yield Button("⚡ RUN FACELESS", id="btn-run-faceless")
                yield Button("✕ CLEAR",         id="btn-clear-faceless-log")

            yield Label("", id="faceless-status", classes="muted")
            yield RichLog(id="faceless-log", highlight=True, markup=True, wrap=True)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn_id = event.button.id or ""

        if btn_id.startswith("niche-"):
            self._toggle_group("niche-", btn_id)

        elif btn_id.startswith("voice-"):
            self._selected_voice = btn_id.replace("voice-", "")
            self._toggle_group("voice-", btn_id)

        elif btn_id.startswith("dur-"):
            self._selected_duration = int(btn_id.replace("dur-", ""))
            self._toggle_group("dur-", btn_id)

        elif btn_id.startswith("orient-"):
            self._selected_orientation = btn_id.replace("orient-", "")
            self._toggle_group("orient-", btn_id)

        elif btn_id.startswith("plat-"):
            pid = btn_id.replace("plat-", "")
            btn = self.query_one(f"#{btn_id}")
            if pid in self._selected_platforms and len(self._selected_platforms) > 1:
                self._selected_platforms.discard(pid)
                btn.remove_class("selected")
            else:
                self._selected_platforms.add(pid)
                btn.add_class("selected")

        elif btn_id == "btn-clear-faceless-log":
            self.query_one("#faceless-log").clear()

    def _toggle_group(self, prefix: str, active_id: str):
        """Single-select toggle for a button group."""
        for btn in self.query(Button):
            if (btn.id or "").startswith(prefix):
                if btn.id == active_id:
                    btn.add_class("selected")
                else:
                    btn.remove_class("selected")

    def get_topic(self) -> str:
        return self.query_one("#faceless-topic-input").value.strip()

    def get_niche(self) -> str:
        for btn in self.query(Button):
            if (btn.id or "").startswith("niche-") and btn.has_class("selected"):
                return btn.id.replace("niche-", "")
        return "technology"

    def log(self, msg: str):
        self.query_one("#faceless-log").write(msg)

    def set_status(self, msg: str, style: str = "muted"):
        label = self.query_one("#faceless-status")
        label.update(msg)
        label.set_class(style == "error",   "error-text")
        label.set_class(style == "success", "success-text")
        label.set_class(style == "muted",   "muted")


# ---------------------------------------------------------------------------
# Main Exousia App
# ---------------------------------------------------------------------------

class ExousiaApp(App):
    """EXOUSIA — Creator Brain Terminal"""

    TITLE = "EXOUSIA"
    SUB_TITLE = "Creator Brain Terminal"
    CSS = EXOUSIA_CSS

    BINDINGS = [
        Binding("ctrl+q", "quit", "Quit"),
        Binding("ctrl+r", "run_pipeline", "Run", show=True),
        Binding("1", "switch_tab('dashboard')", "Dashboard"),
        Binding("2", "switch_tab('run')", "Run"),
        Binding("3", "switch_tab('clips')", "Clips"),
        Binding("4", "switch_tab('corpus')", "Corpus"),
        Binding("f5", "refresh_stats", "Refresh"),
        Binding("5", "switch_tab('faceless')", "Faceless"),
    ]

    # App state
    _run_count: int = 0
    _total_clips: int = 0
    _last_run_time: str = "—"
    _last_run_status: str = ""
    _pipeline_running: bool = False
    _brain = None

    def compose(self) -> ComposeResult:
        yield Header()
        with TabbedContent(initial="dashboard"):
            with TabPane("① DASHBOARD", id="dashboard"):
                yield DashboardTab(id="dash-widget")
            with TabPane("② RUN", id="run"):
                yield RunTab(id="run-widget")
            with TabPane("③ CLIPS", id="clips"):
                yield ClipsTab(id="clips-widget")
            with TabPane("④ CORPUS", id="corpus"):
                yield CorpusTab(id="corpus-widget")
            with TabPane("⑤ FACELESS", id="faceless"):
                yield FacelessTab(id="faceless-widget")
        yield Footer()

    def on_mount(self):
        self.title = "EXOUSIA  ·  Creator Brain Terminal"
        self._refresh_dashboard()
        self._init_brain_worker()

    @work(thread=True)
    def _init_brain_worker(self):
        self._init_brain()
        self.call_from_thread(self._refresh_dashboard)

    def _init_brain(self):
        try:
            sys.path.insert(0, str(Path(__file__).parent))
            from brain import CreatorBrain
            self._brain = CreatorBrain(db_path="chroma_db")
        except Exception as e:
            self._brain = None

    def _refresh_dashboard(self):
        docs = self._brain.count() if self._brain else 0
        dash = self.query_one("#dash-widget", DashboardTab)
        dash.update_stats(
            runs=self._run_count,
            clips=self._total_clips,
            docs=docs,
            last_run=self._last_run_time,
            last_status=self._last_run_status,
        )

    def action_switch_tab(self, tab_id: str):
        self.query_one(TabbedContent).active = tab_id

    def action_refresh_stats(self):
        self._init_brain()
        self._refresh_dashboard()

    def action_run_pipeline(self):
        self._start_run()

    # -----------------------------------------------------------------------
    # Pipeline execution
    # -----------------------------------------------------------------------

    def _start_run(self):
        if self._pipeline_running:
            self.query_one("#run-widget", RunTab).set_status("Pipeline already running…", "muted")
            return
        self.action_switch_tab("run")
        run_tab = self.query_one("#run-widget", RunTab)
        video_path = run_tab.query_one("#video-input").value.strip()
        if not video_path:
            run_tab.set_status("Enter a video path first.", "error")
            return
        if not Path(video_path).exists():
            run_tab.set_status(f"File not found: {video_path}", "error")
            return
        self._run_pipeline_worker(video_path, run_tab.skip_telegram, run_tab.get_selected_model())

    @work(exclusive=True, thread=True)
    def _run_pipeline_worker(self, video_path: str, skip_telegram: bool, whisper_model: str):
        self._pipeline_running = True
        run_tab = self.query_one("#run-widget", RunTab)
        self.call_from_thread(run_tab.set_status, "Pipeline starting…", "muted")

        # Build command
        cmd = [
            sys.executable, str(Path(__file__).parent / "orchestrator.py"),
            video_path,
            "--corpus", "corpus",
            "--output", "output",
            "--chroma-db", "chroma_db",
            "--whisper-model", whisper_model,
            "--device", "cpu",
        ]
        if skip_telegram:
            cmd.append("--skip-telegram")

        self.call_from_thread(run_tab.log, f"[bold {BRAND_GREEN}]▶ EXOUSIA[/] Starting pipeline")
        self.call_from_thread(run_tab.log, f"[{BRAND_MUTED}]Video: {video_path}[/]")
        self.call_from_thread(run_tab.log, f"[{BRAND_MUTED}]Model: {whisper_model} | Auto-approve: {skip_telegram}[/]")
        self.call_from_thread(run_tab.log, f"[{BRAND_MUTED}]{'─' * 60}[/]")

        t_start = time.time()
        manifest_path = None

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                cwd=str(Path(__file__).parent),
            )

            for line in proc.stdout:
                line = line.rstrip()
                if not line:
                    continue
                # Colorize output lines
                if "[ClipHunter]" in line:
                    styled = f"[{BRAND_GREEN}]{line}[/]"
                elif "[VisualProducer]" in line:
                    styled = f"[cyan]{line}[/]"
                elif "[TelegramGate]" in line:
                    styled = f"[yellow]{line}[/]"
                elif "[HeatmapEngine]" in line:
                    styled = f"[magenta]{line}[/]"
                elif "[Orchestrator]" in line:
                    styled = f"[bold {BRAND_LIGHT}]{line}[/]"
                elif "ERROR" in line or "error" in line:
                    styled = f"[{BRAND_ORANGE}]{line}[/]"
                elif "PIPELINE SUMMARY" in line or "=" * 10 in line:
                    styled = f"[bold {BRAND_GREEN}]{line}[/]"
                else:
                    styled = f"[{BRAND_MUTED}]{line}[/]"
                self.call_from_thread(run_tab.log, styled)

            proc.wait()
            elapsed = time.time() - t_start

            if proc.returncode == 0:
                self.call_from_thread(run_tab.set_status, f"✓ Done in {elapsed:.1f}s", "success")
                self._run_count += 1
                self._last_run_time = datetime.now().strftime("%H:%M:%S")
                self._last_run_status = f"✓ {elapsed:.1f}s"

                # Load manifest
                manifest_path = Path(__file__).parent / "output" / "pipeline_manifest.json"
                if manifest_path.exists():
                    with open(manifest_path) as f:
                        manifest = json.load(f)
                    clips = manifest.get("clips", [])
                    produced = [c for c in clips if c.get("pipeline_status") == "produced"]
                    self._total_clips += len(produced)

                    # Update clips tab
                    clips_tab = self.query_one("#clips-widget", ClipsTab)
                    self.call_from_thread(clips_tab.load_clips, clips)
            else:
                self.call_from_thread(run_tab.set_status, f"✗ Pipeline exited with code {proc.returncode}", "error")
                self._last_run_status = "✗ failed"
                self._last_run_time = datetime.now().strftime("%H:%M:%S")

        except Exception as e:
            self.call_from_thread(run_tab.log, f"[{BRAND_ORANGE}]FATAL: {e}[/]")
            self.call_from_thread(run_tab.set_status, f"Fatal error: {e}", "error")
        finally:
            self._pipeline_running = False
            self._init_brain()
            self.call_from_thread(self._refresh_dashboard)

    # -----------------------------------------------------------------------
    # Corpus ingest
    # -----------------------------------------------------------------------

    @on(Button.Pressed, "#btn-ingest")
    def _ingest_corpus(self):
        corpus_tab = self.query_one("#corpus-widget", CorpusTab)
        corpus_dir = corpus_tab.query_one("#corpus-input").value.strip() or "corpus"
        self._ingest_worker(corpus_dir)

    @work(exclusive=False, thread=True)
    def _ingest_worker(self, corpus_dir: str):
        corpus_tab = self.query_one("#corpus-widget", CorpusTab)
        self.call_from_thread(corpus_tab.set_status, "Ingesting corpus…", "muted")

        try:
            if self._brain is None:
                self._init_brain()
            n = self._brain.ingest_corpus(corpus_dir)
            self.call_from_thread(corpus_tab.set_status, f"✓ {n} chunks ingested", "success")

            # Show indexed files
            files = []
            corpus_path = Path(corpus_dir)
            if corpus_path.exists():
                for f in sorted(corpus_path.rglob("*.txt")):
                    text = f.read_text(errors="ignore")
                    chunk_size, overlap = 400, 80
                    chunks = max(1, (len(text) - overlap) // (chunk_size - overlap))
                    files.append({"name": f.name, "chunks": chunks})
            self.call_from_thread(corpus_tab.show_docs, files)
            self._init_brain()
            self.call_from_thread(self._refresh_dashboard)
        except Exception as e:
            self.call_from_thread(corpus_tab.set_status, f"Error: {e}", "error")

    @on(Button.Pressed, "#btn-clear-brain")
    def _clear_brain(self):
        corpus_tab = self.query_one("#corpus-widget", CorpusTab)
        try:
            if self._brain:
                self._brain.clear()
                corpus_tab.set_status("Brain cleared.", "muted")
                corpus_tab.query_one(DataTable).clear()
                self._refresh_dashboard()
        except Exception as e:
            corpus_tab.set_status(f"Error: {e}", "error")

    # -----------------------------------------------------------------------
    # Run button
    # -----------------------------------------------------------------------

    @on(Button.Pressed, "#btn-run")
    def _on_run_pressed(self, event: Button.Pressed):
        self._start_run()

    # -----------------------------------------------------------------------
    # Faceless pipeline
    # -----------------------------------------------------------------------

    @on(Button.Pressed, "#btn-run-faceless")
    def _on_faceless_run_pressed(self, event: Button.Pressed):
        self._start_faceless()

    def _start_faceless(self):
        if self._pipeline_running:
            ft = self.query_one("#faceless-widget", FacelessTab)
            ft.set_status("Pipeline already running…", "muted")
            return

        self.action_switch_tab("faceless")
        ft = self.query_one("#faceless-widget", FacelessTab)
        topic = ft.get_topic()
        if not topic:
            ft.set_status("Enter a topic first.", "error")
            return

        self._run_faceless_worker(
            topic       = topic,
            niche       = ft.get_niche(),
            voice       = ft._selected_voice,
            duration    = ft._selected_duration,
            orientation = ft._selected_orientation,
            platforms   = list(ft._selected_platforms),
        )

    @work(exclusive=True, thread=True)
    def _run_faceless_worker(
        self,
        topic: str,
        niche: str,
        voice: str,
        duration: int,
        orientation: str,
        platforms: list,
    ):
        import asyncio

        self._pipeline_running = True
        ft = self.query_one("#faceless-widget", FacelessTab)
        self.call_from_thread(ft.set_status, "Faceless pipeline starting…", "muted")

        cmd = [
            sys.executable,
            str(Path(__file__).parent / "faceless_orchestrator.py"),
            topic,
            "--niche",       niche,
            "--platforms",   *platforms,
            "--output",      "output/faceless",
            "--voice",       voice,
            "--duration",    str(duration),
            "--orientation", orientation,
            "--skip-telegram",
        ]

        self.call_from_thread(ft.log, f"[bold {BRAND_ORANGE}]⚡ FACELESS[/] Starting")
        self.call_from_thread(ft.log, f"[{BRAND_MUTED}]Topic: {topic}[/]")
        self.call_from_thread(ft.log, f"[{BRAND_MUTED}]Niche: {niche} | Voice: {voice} | {duration}s | {orientation}[/]")
        self.call_from_thread(ft.log, f"[{BRAND_MUTED}]Platforms: {', '.join(platforms)}[/]")
        self.call_from_thread(ft.log, f"[{BRAND_MUTED}]{'─' * 60}[/]")

        t_start = time.time()

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                cwd=str(Path(__file__).parent),
            )

            for line in proc.stdout:
                line = line.rstrip()
                if not line:
                    continue
                if "[ScriptGen]"       in line: styled = f"[{BRAND_GREEN}]{line}[/]"
                elif "[Voiceover]"     in line: styled = f"[cyan]{line}[/]"
                elif "[BrollFetcher]"  in line: styled = f"[magenta]{line}[/]"
                elif "[VideoAssembler]" in line: styled = f"[yellow]{line}[/]"
                elif "[ThumbnailGen]"  in line: styled = f"[blue]{line}[/]"
                elif "[Uploader]"      in line: styled = f"[bold {BRAND_GREEN}]{line}[/]"
                elif "[Faceless]"      in line: styled = f"[bold {BRAND_LIGHT}]{line}[/]"
                elif "ERROR" in line or "error" in line.lower():
                    styled = f"[{BRAND_ORANGE}]{line}[/]"
                elif "DONE" in line or "===" in line:
                    styled = f"[bold {BRAND_ORANGE}]{line}[/]"
                else:
                    styled = f"[{BRAND_MUTED}]{line}[/]"
                self.call_from_thread(ft.log, styled)

            proc.wait()
            elapsed = time.time() - t_start

            if proc.returncode == 0:
                self.call_from_thread(ft.set_status, f"✓ Done in {elapsed:.1f}s", "success")
                self._run_count += 1
                self._last_run_time   = datetime.now().strftime("%H:%M:%S")
                self._last_run_status = f"✓ faceless {elapsed:.1f}s"
            else:
                self.call_from_thread(ft.set_status, f"✗ Exit {proc.returncode}", "error")
                self._last_run_status = "✗ faceless failed"

        except Exception as e:
            self.call_from_thread(ft.log, f"[{BRAND_ORANGE}]FATAL: {e}[/]")
            self.call_from_thread(ft.set_status, f"Fatal: {e}", "error")
        finally:
            self._pipeline_running = False
            self.call_from_thread(self._refresh_dashboard)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    import argparse
    parser = argparse.ArgumentParser(description="EXOUSIA — Creator Brain Terminal")
    parser.add_argument("--chroma-db", default="chroma_db")
    args = parser.parse_args()

    app = ExousiaApp()
    app.run()


if __name__ == "__main__":
    main()
