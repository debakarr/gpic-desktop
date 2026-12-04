"""Interactive Textual terminal UI for gpic."""

from __future__ import annotations

import asyncio
import os
import platform
import subprocess
import sys
import threading
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from rich.text import Text
from textual import events, on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.timer import Timer
from textual.widgets import (
    Button,
    Checkbox,
    DataTable,
    DirectoryTree,
    Footer,
    Header,
    Input,
    Label,
    Log,
    ProgressBar,
    Select,
    Static,
    TabbedContent,
    TabPane,
)
from textual.worker import Worker

from gphotos.config import (
    AuthValidationError,
    ConfigManager,
    Credential,
    redact_secrets,
    validate_auth_string,
)
from gphotos.core import (
    BatchSummary,
    CancelToken,
    CoreError,
    DeletePolicy,
    FileProgress as CoreFileProgress,
    FileResult,
    RunResult,
    ScanResult,
    UploadOptions,
    UploadPlan,
    plan as core_plan,
    run as core_run,
    scan as core_scan,
)
from gphotos.rich_display import _format_size
from gphotos.upload import UploadManager


_PANE_IDS: tuple[str, ...] = (
    "tab-queue",
    "tab-plan",
    "tab-run",
    "tab-accounts",
    "tab-history",
)

_RECOVERY_HINTS: dict[str, str] = {
    "auth_scope": "Re-add a photos.native credential (adb logcat | grep photos.native).",
    "auth_invalid": "Re-capture a fresh auth token from your device and update the account.",
    "rate_limited": "Rate limited by Google Photos; wait a few minutes or lower threads.",
    "media_rejected": "File rejected as unsupported or corrupt media; inspect the file.",
    "no_media_key": "Commit returned no media key (unsupported or corrupt media).",
    "upload_expired": "Upload session expired; retry to start a fresh upload session.",
    "network": "Network error; check connection or proxy settings and retry.",
    "cancelled": "Press 'r' to reload unfinished files or re-run to resume from cache.",
    "partial": "Inspect failed files and press 'r' to retry.",
    "AUTH_ERROR": "Re-add a photos.native credential (adb logcat | grep photos.native).",
    "RATE_LIMITED": "Rate limited by Google Photos; wait a few minutes or lower threads.",
    "NETWORK_TIMEOUT": "Network error; check connection or proxy settings and retry.",
    "NETWORK_ERROR": "Network error; check connection or proxy settings and retry.",
    "IO_ERROR": "Verify the file exists and is readable, then retry.",
    "ALBUM_ERROR": "Album assignment failed; uploaded media is still in your library.",
    "DELETE_FAILED": "File kept on disk; check file permissions before deleting.",
}

_STATUS_STYLES: dict[str, str] = {
    "uploaded": "bold green",
    "skipped": "cyan",
    "failed": "bold red",
    "cancelled": "yellow",
    "queued": "dim",
    "completed": "green",
}


@dataclass
class _RunFileState:
    path: str
    name: str
    size_bytes: int
    status: str = "queued"
    bytes_uploaded: int = 0
    total_bytes: int = 0
    resume_offset: int = 0
    newly_transferred: int = 0
    media_key: str = ""
    reason: str = ""
    delete_reason: str = ""
    error: str = ""
    error_code: str = ""
    attempt: int = 1


def _normalize_root_path(raw: str) -> str:
    cleaned = raw.strip().strip('"').strip("'")
    if not cleaned:
        return ""
    return os.path.abspath(os.path.expanduser(cleaned))


def _compact_service_label(service: str) -> str:
    if not service:
        return "-"
    if "photos.native" in service:
        return "photos.native"
    if "userinfo.profile" in service:
        return "userinfo.profile"
    prefix = "oauth2:https://www.googleapis.com/auth/"
    if service.startswith(prefix):
        return service[len(prefix) :]
    return service


def _short_timestamp(ts: str) -> str:
    raw = (ts or "").strip()
    if not raw or raw == "-":
        return "-"
    if len(raw) >= 16 and "T" in raw:
        return raw[:16].replace("T", " ")
    return raw[:16]


def _recovery_hint_for_code(code: str) -> str:
    if not code:
        return ""
    return _RECOVERY_HINTS.get(code) or _RECOVERY_HINTS.get(code.lower(), "")


def _styled_status(status: str) -> Text:
    style = _STATUS_STYLES.get(status, "bold blue")
    return Text(status, style=style)


def _format_eta(seconds: float) -> str:
    if seconds <= 0 or seconds == float("inf"):
        return "--:--"
    total = int(round(seconds))
    mins, secs = divmod(total, 60)
    hours, mins = divmod(mins, 60)
    if hours:
        return f"{hours}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


def _open_folder(path: str) -> tuple[bool, str]:
    target = Path(path)
    if target.is_file():
        target = target.parent
    if not target.exists():
        return False, f"Folder does not exist: {target}"
    system = platform.system()
    try:
        if system == "Darwin":
            subprocess.Popen(["open", str(target)])
        elif system == "Windows":
            os.startfile(str(target))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(target)])
        return True, f"Opened {target}"
    except OSError as e:
        return False, f"Could not open {target}: {e}"


class HelpModal(ModalScreen[None]):
    """Keyboard shortcut reference modal."""

    BINDINGS = [
        Binding("escape", "close", "Close"),
        Binding("question_mark", "close", "Close"),
        Binding("q", "close", "Close"),
    ]

    DEFAULT_CSS = """
    HelpModal {
        align: center middle;
    }
    #help-dialog {
        width: 72;
        max-width: 95%;
        height: auto;
        max-height: 22;
        border: solid $accent;
        background: $surface;
        padding: 1 2;
    }
    #help-title {
        text-style: bold;
        margin-bottom: 1;
    }
    #help-body {
        margin-bottom: 1;
    }
    """

    def compose(self) -> ComposeResult:
        with Vertical(id="help-dialog"):
            yield Static("GPic TUI Shortcuts", id="help-title")
            yield Static(
                "1-5 / [ ]   Switch pane (Queue / Plan / Run / Accounts / History)\n"
                "tab/s-tab   Move focus between fields, buttons, and modals\n"
                "escape      Blur focused input or close modal\n"
                "a           Focus Queue add-path input\n"
                "b           Browse folders (Queue)\n"
                "s           Start upload (from Queue or Plan)\n"
                "c           Cancel active upload (with confirmation)\n"
                "r           Retry failed/cancelled files into Queue\n"
                "?           Toggle this help screen\n"
                "q           Quit (confirms if upload active; never deletes on quit)",
                id="help-body",
            )
            yield Button("Close", id="btn-help-close", variant="primary", compact=True)

    def on_mount(self) -> None:
        self.query_one("#btn-help-close", Button).focus()

    @on(Button.Pressed, "#btn-help-close")
    def _on_close(self) -> None:
        self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)


class ConfirmDeleteModal(ModalScreen[str]):
    """Explicit confirmation modal before running with DELETE_VERIFIED."""

    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
    ]

    DEFAULT_CSS = """
    ConfirmDeleteModal {
        align: center middle;
    }
    #delete-dialog {
        width: 66;
        max-width: 95%;
        height: auto;
        border: solid $error;
        background: $surface;
        padding: 1 2;
    }
    #delete-title {
        text-style: bold;
        color: $error;
        margin-bottom: 1;
    }
    #delete-actions {
        height: auto;
        margin-top: 1;
    }
    """

    def __init__(self, file_count: int) -> None:
        super().__init__()
        self._file_count = file_count

    def compose(self) -> ComposeResult:
        with Vertical(id="delete-dialog"):
            yield Static("Confirm Local File Deletion", id="delete-title")
            yield Static(
                f"Delete policy is DELETE_VERIFIED for {self._file_count} file(s).\n"
                "Each file will be deleted locally ONLY after verified upload commit "
                "or exact SHA-1 match. Nothing is deleted on cancel or quit."
            )
            with Horizontal(id="delete-actions"):
                yield Button("Keep Files", id="btn-del-keep", variant="primary", compact=True)
                yield Button("Cancel", id="btn-del-cancel", compact=True)
                yield Button("Confirm Delete", id="btn-del-confirm", variant="error", compact=True)

    def on_mount(self) -> None:
        self.query_one("#btn-del-cancel", Button).focus()

    @on(Button.Pressed, "#btn-del-confirm")
    def _confirm(self) -> None:
        self.dismiss("delete")

    @on(Button.Pressed, "#btn-del-keep")
    def _keep(self) -> None:
        self.dismiss("keep")

    @on(Button.Pressed, "#btn-del-cancel")
    def _cancel(self) -> None:
        self.dismiss("cancel")

    def action_cancel(self) -> None:
        self.dismiss("cancel")


class ConfirmActionModal(ModalScreen[bool]):
    """Reusable confirmation modal with safe default focus on Cancel."""

    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
    ]

    DEFAULT_CSS = """
    ConfirmActionModal {
        align: center middle;
    }
    #confirm-dialog {
        width: 64;
        max-width: 95%;
        height: auto;
        border: solid $warning;
        background: $surface;
        padding: 1 2;
    }
    #confirm-title {
        text-style: bold;
        color: $warning;
        margin-bottom: 1;
    }
    #confirm-actions {
        height: auto;
        margin-top: 1;
    }
    """

    def __init__(
        self,
        *,
        title: str,
        message: str,
        confirm_label: str = "Confirm",
        cancel_label: str = "Cancel",
        confirm_id: str = "btn-confirm-yes",
        cancel_id: str = "btn-confirm-no",
        danger: bool = True,
    ) -> None:
        super().__init__()
        self._title = title
        self._message = message
        self._confirm_label = confirm_label
        self._cancel_label = cancel_label
        self._confirm_id = confirm_id
        self._cancel_id = cancel_id
        self._danger = danger

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm-dialog"):
            yield Static(self._title, id="confirm-title")
            yield Static(self._message, markup=False)
            with Horizontal(id="confirm-actions"):
                yield Button(self._cancel_label, id=self._cancel_id, variant="primary", compact=True)
                yield Button(
                    self._confirm_label,
                    id=self._confirm_id,
                    variant="error" if self._danger else "default",
                    compact=True,
                )

    def on_mount(self) -> None:
        self.query_one(f"#{self._cancel_id}", Button).focus()

    @on(Button.Pressed)
    def _on_btn_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == self._confirm_id:
            self.dismiss(True)
        elif event.button.id == self._cancel_id:
            self.dismiss(False)

    def action_cancel(self) -> None:
        self.dismiss(False)


class BrowseFolderModal(ModalScreen[Optional[str]]):
    """Lightweight DirectoryTree modal to browse and select a folder."""

    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
    ]

    DEFAULT_CSS = """
    BrowseFolderModal {
        align: center middle;
    }
    #browse-dialog {
        width: 72;
        max-width: 95%;
        height: 20;
        max-height: 92%;
        border: solid $accent;
        background: $surface;
        padding: 1 2;
    }
    #browse-title {
        text-style: bold;
        margin-bottom: 0;
    }
    #browse-selected-path {
        color: $text-muted;
        height: 1;
    }
    #browse-tree {
        height: 1fr;
        min-height: 6;
        border: solid $panel;
        margin: 0 0 1 0;
    }
    #browse-actions {
        height: auto;
    }
    """

    def __init__(self, start_path: Optional[str] = None) -> None:
        super().__init__()
        base = start_path or str(Path.home())
        if not os.path.isdir(base):
            base = str(Path.home())
        self._start_path = os.path.abspath(base)
        self._selected_path = self._start_path

    def compose(self) -> ComposeResult:
        with Vertical(id="browse-dialog"):
            yield Static("Select Folder to Queue", id="browse-title")
            yield Static(self._selected_path, id="browse-selected-path", markup=False)
            yield DirectoryTree(self._start_path, id="browse-tree")
            with Horizontal(id="browse-actions"):
                yield Button("Select Folder", id="btn-browse-select", variant="primary", compact=True)
                yield Button("Cancel", id="btn-browse-cancel", compact=True)

    def on_mount(self) -> None:
        self.query_one("#browse-tree", DirectoryTree).focus()

    def _set_selected(self, path: Path) -> None:
        target = path if path.is_dir() else path.parent
        self._selected_path = os.path.abspath(str(target))
        self.query_one("#browse-selected-path", Static).update(self._selected_path)

    @on(DirectoryTree.DirectorySelected, "#browse-tree")
    def _on_dir_selected(self, event: DirectoryTree.DirectorySelected) -> None:
        self._set_selected(event.path)

    @on(DirectoryTree.FileSelected, "#browse-tree")
    def _on_file_selected(self, event: DirectoryTree.FileSelected) -> None:
        self._set_selected(event.path)

    @on(Button.Pressed, "#btn-browse-select")
    def _on_select(self) -> None:
        self.dismiss(self._selected_path)

    @on(Button.Pressed, "#btn-browse-cancel")
    def _on_cancel(self) -> None:
        self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class GpicTuiApp(App[int]):
    """Interactive Textual UI backed strictly by gphotos.core and ConfigManager."""

    TITLE = "gpic"
    SUB_TITLE = "Google Photos Uploader"
    ENABLE_COMMAND_PALETTE = False

    BINDINGS = [
        Binding("1", "pane_1", "Tabs", key_display="1-5"),
        Binding("2", "pane_2", "Plan", show=False),
        Binding("3", "pane_3", "Run", show=False),
        Binding("4", "pane_4", "Accounts", show=False),
        Binding("5", "pane_5", "History", show=False),
        Binding("left_square_bracket", "prev_pane", "Prev Tab", show=False),
        Binding("right_square_bracket", "next_pane", "Next Tab", show=False),
        Binding("escape", "blur_input", "Blur", show=False),
        Binding("a", "focus_add_path", "Add"),
        Binding("b", "browse_folder", "Browse", show=False),
        Binding("s", "start_from_key", "Start"),
        Binding("c", "cancel_from_key", "Cancel"),
        Binding("r", "retry_failed", "Retry"),
        Binding("question_mark", "show_help", "Help"),
        Binding("q", "quit_app", "Quit"),
    ]

    CSS = """
    Screen {
        layout: vertical;
    }
    Button {
        min-width: 6;
        width: auto;
        padding: 0;
        margin-right: 1;
    }
    #main-tabs {
        height: 1fr;
    }
    TabPane {
        height: 1fr;
        padding: 0 1;
    }
    .row {
        height: auto;
        width: 100%;
        margin: 0;
        padding: 0;
        align: left middle;
    }
    .grow {
        width: 1fr;
    }
    .spacer {
        width: 1;
    }
    .summary-line {
        height: auto;
        width: 100%;
        color: $text-muted;
        padding: 0;
    }
    .warn-line {
        height: auto;
        width: 100%;
        color: $warning;
        padding: 0;
    }
    .error-line {
        height: auto;
        width: 100%;
        color: $error;
        text-style: bold;
        padding: 0;
    }
    .ok-line {
        height: auto;
        width: 100%;
        color: $success;
        padding: 0;
    }
    DataTable {
        height: 1fr;
        min-height: 4;
    }
    #queue-issues-panel {
        height: auto;
        max-height: 4;
        color: $warning;
        padding: 0;
    }
    #plan-scroll {
        height: 1fr;
    }
    #plan-account {
        width: 1fr;
    }
    #plan-album {
        width: 1fr;
    }
    #plan-quality {
        width: 1fr;
    }
    #plan-threads {
        width: 10;
    }
    #plan-summary {
        height: 2;
        text-wrap: nowrap;
        text-overflow: ellipsis;
    }
    #plan-preview-table {
        height: 1fr;
        min-height: 4;
    }
    #run-overall-progress {
        width: 100%;
        height: 1;
    }
    #run-overall-progress Bar {
        width: 1fr;
    }
    #run-log {
        height: 3;
        min-height: 2;
        border-top: solid $panel;
    }
    """

    def __init__(
        self,
        *,
        config: Optional[ConfigManager] = None,
        initial_paths: Sequence[str] = (),
        recursive: Optional[bool] = None,
        threads: Optional[int] = None,
        album: str = "",
        account: str = "",
        saver: Optional[bool] = None,
        quota: Optional[bool] = None,
        force: Optional[bool] = None,
        delete: Optional[bool] = None,
        proxy: Optional[str] = None,
        manager_cls: Optional[type] = None,
        auto_threads_fn: Optional[Callable[[list[str]], int]] = None,
    ) -> None:
        super().__init__()
        self.config = config or ConfigManager()
        self._manager_cls = manager_cls or UploadManager
        self._auto_threads_fn = auto_threads_fn or UploadManager.auto_threads
        self._main_thread_id = threading.get_ident()

        self._roots: list[str] = []
        for raw in initial_paths:
            norm = _normalize_root_path(raw)
            if norm and norm not in self._roots:
                self._roots.append(norm)

        self._recursive = self.config.config.recursive if recursive is None else bool(recursive)
        self._thread_count = self.config.config.upload_threads if threads is None else max(0, int(threads))
        self._album = album or ""
        self._force = self.config.config.force_upload if force is None else bool(force)
        self._delete = self.config.config.delete_after_upload if delete is None else bool(delete)
        self._proxy = self.config.config.proxy if proxy is None else proxy

        if quota:
            self._quality = "quota"
        elif saver:
            self._quality = "saver"
        elif saver is False and quota is False:
            self._quality = "original"
        else:
            self._quality = self.config.quality_value()

        if account:
            matched = self.config.get_credential(account)
            self._selected_account = matched.email if matched else account
        else:
            self._selected_account = self.config.config.selected_email

        self._ext_filter_raw: str = ""
        self._ext_debounce_timer: Optional[Timer] = None
        self._scan_worker: Optional[Worker[Any]] = None
        self._scan_seq: int = 0
        self.scan_result: ScanResult = ScanResult(files=(), roots=(), issues=(), total_bytes=0)
        self.upload_plan: Optional[UploadPlan] = None
        self.last_run_result: Optional[RunResult] = None

        self._run_worker: Optional[Worker[Any]] = None
        self._run_ticker: Optional[Timer] = None
        self._cancel_token: Optional[CancelToken] = None
        self._is_running: bool = False
        self._run_start_mono: float = 0.0
        self._run_filter: str = "all"
        self._run_search: str = ""
        self._run_rows: dict[str, _RunFileState] = {}
        self._run_order: list[str] = []
        self._last_error_text: str = ""
        self._history_entries: list[dict[str, Any]] = []

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        with TabbedContent(id="main-tabs"):
            with TabPane("Queue", id="tab-queue"):
                with Horizontal(classes="row"):
                    yield Input(
                        placeholder="Path to file or folder...",
                        id="queue-path-input",
                        classes="grow",
                        compact=True,
                    )
                    yield Button("Add", id="btn-queue-add", variant="primary", compact=True)
                    yield Button("Browse", id="btn-queue-browse", compact=True)
                    yield Button("Remove", id="btn-queue-remove", compact=True)
                    yield Button("Clear", id="btn-queue-clear", compact=True)
                with Horizontal(classes="row"):
                    yield Checkbox("Recursive", value=self._recursive, id="chk-recursive", compact=True)
                    yield Static(" ", classes="spacer")
                    yield Input(
                        placeholder="Ext filter (.jpg,.mp4 or blank)",
                        id="queue-ext-input",
                        classes="grow",
                        compact=True,
                    )
                    yield Button("Rescan", id="btn-queue-rescan", compact=True)
                yield Static("No paths queued.", id="queue-summary", classes="summary-line", markup=False)
                yield DataTable(id="queue-roots-table")
                yield Static("", id="queue-issues-panel", markup=False)

            with TabPane("Plan", id="tab-plan"):
                with VerticalScroll(id="plan-scroll"):
                    with Horizontal(classes="row"):
                        yield Label("Acct:")
                        yield Select([], prompt="No accounts", allow_blank=True, id="plan-account", classes="grow", compact=True)
                        yield Label(" Album:")
                        yield Input(
                            value=self._album,
                            placeholder="blank=none / AUTO",
                            id="plan-album",
                            classes="grow",
                            compact=True,
                        )
                    with Horizontal(classes="row"):
                        yield Label("Qual:")
                        yield Select(
                            [
                                ("Original (Pixel XL)", "original"),
                                ("Storage saver (Pixel 2)", "saver"),
                                ("Quota (Pixel 8)", "quota"),
                            ],
                            value=self._quality,
                            allow_blank=False,
                            id="plan-quality",
                            classes="grow",
                            compact=True,
                        )
                        yield Label(" Thr:")
                        yield Input(
                            value=str(self._thread_count),
                            placeholder="0=auto",
                            id="plan-threads",
                            compact=True,
                        )
                    with Horizontal(classes="row"):
                        yield Checkbox("Delete verified", value=self._delete, id="chk-delete", compact=True)
                        yield Static(" ", classes="spacer")
                        yield Checkbox("Force", value=self._force, id="chk-force", compact=True)
                        yield Static(" ", classes="spacer")
                        yield Button("Start Upload", id="btn-plan-start", variant="success", compact=True)
                    yield Static("", id="plan-threads-error", classes="error-line", markup=False)
                    yield Static("", id="plan-delete-danger", classes="error-line", markup=False)
                    yield Static("", id="plan-summary", classes="summary-line", markup=False)
                    yield Static("", id="plan-warnings", classes="warn-line", markup=False)
                    yield Static("", id="plan-preview-note", classes="summary-line", markup=False)
                    yield DataTable(id="plan-preview-table")

            with TabPane("Run", id="tab-run"):
                with Horizontal(classes="row"):
                    yield Static("Status: Idle — Queue files and press Start on Plan", id="run-status-header", classes="grow", markup=False)
                    yield Button("Cancel", id="btn-run-cancel", variant="error", disabled=True, compact=True)
                yield ProgressBar(id="run-overall-progress", total=100, show_eta=False)
                with Horizontal(classes="row"):
                    yield Button("All (0)", id="filter-all", variant="primary", compact=True)
                    yield Button("Active (0)", id="filter-active", compact=True)
                    yield Button("Done (0)", id="filter-uploaded", compact=True)
                    yield Button("Skipped (0)", id="filter-skipped", compact=True)
                    yield Button("Failed (0)", id="filter-failed", compact=True)
                    yield Button("Copy Error", id="btn-run-copy-error", compact=True)
                with Horizontal(classes="row"):
                    yield Input(
                        placeholder="Search files by name or path...",
                        id="run-search-input",
                        classes="grow",
                        compact=True,
                    )
                yield DataTable(id="run-files-table")
                yield Static(
                    "Queue files in Queue (1) and press Start on Plan (2).",
                    id="run-error-detail",
                    classes="summary-line",
                    markup=False,
                )
                yield Log(id="run-log", max_lines=200)

            with TabPane("Accounts", id="tab-accounts"):
                yield DataTable(id="accounts-table")
                with Horizontal(classes="row"):
                    yield Button("Set Active", id="btn-acct-activate", variant="primary", compact=True)
                    yield Button("Remove", id="btn-acct-remove", variant="error", compact=True)
                with Horizontal(classes="row"):
                    yield Input(
                        placeholder="Paste photos.native auth string...",
                        password=True,
                        id="acct-auth-input",
                        classes="grow",
                        compact=True,
                    )
                    yield Button("Add Account", id="btn-acct-add", variant="primary", compact=True)
                yield Static("", id="acct-validation-preview", classes="summary-line", markup=False)
                yield Static("", id="accounts-status", classes="summary-line", markup=False)

            with TabPane("History", id="tab-history"):
                yield DataTable(id="history-table")
                with Horizontal(classes="row"):
                    yield Button("Retry Failed", id="btn-hist-retry", variant="primary", compact=True)
                    yield Button("Open Folder", id="btn-hist-open", compact=True)
                    yield Button("Refresh", id="btn-hist-refresh", compact=True)
                yield Static("", id="history-detail", classes="summary-line", markup=False)
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#queue-issues-panel", Static).display = False
        self.query_one("#plan-threads-error", Static).display = False
        self.query_one("#plan-delete-danger", Static).display = False
        self.query_one("#plan-preview-note", Static).display = False

        queue_tbl = self.query_one("#queue-roots-table", DataTable)
        queue_tbl.cursor_type = "row"
        queue_tbl.add_columns("Root", "Files", "Size", "Issues")

        plan_tbl = self.query_one("#plan-preview-table", DataTable)
        plan_tbl.cursor_type = "row"
        plan_tbl.add_columns("File", "Size", "Album", "Delete")

        run_tbl = self.query_one("#run-files-table", DataTable)
        run_tbl.cursor_type = "row"
        run_tbl.add_columns("File", "Status", "Progress", "Media Key", "Reason")

        acct_tbl = self.query_one("#accounts-table", DataTable)
        acct_tbl.cursor_type = "row"
        acct_tbl.add_columns("Email", "Active", "Token", "Service", "Last Used")

        hist_tbl = self.query_one("#history-table", DataTable)
        hist_tbl.cursor_type = "row"
        hist_tbl.add_columns("Timestamp", "Account", "Status", "Result", "Size", "Roots")

        self._refresh_accounts_ui()
        self._refresh_history_ui()
        self._rescan_queue()

    # ------------------------------------------------------------------
    # Global actions / shortcuts
    # ------------------------------------------------------------------

    _APP_SHORTCUT_ACTIONS = frozenset(
        {
            "pane_1",
            "pane_2",
            "pane_3",
            "pane_4",
            "pane_5",
            "prev_pane",
            "next_pane",
            "blur_input",
            "focus_add_path",
            "browse_folder",
            "start_from_key",
            "cancel_from_key",
            "retry_failed",
            "show_help",
            "quit_app",
        }
    )

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action not in self._APP_SHORTCUT_ACTIONS:
            return True
        # Never leak global shortcuts into modals.
        if self.screen is not self.screen_stack[0]:
            return False
        if action == "blur_input":
            return isinstance(self.focused, Input)
        if action == "start_from_key":
            return not self._is_running and not isinstance(self.focused, Input)
        if action == "cancel_from_key":
            return self._is_running and not isinstance(self.focused, Input)
        if isinstance(self.focused, Input):
            return False
        return True

    def _switch_to_pane(self, pane_id: str) -> None:
        tabs = self.query_one("#main-tabs", TabbedContent)
        self.set_focus(None)
        tabs.active = pane_id

    def action_pane_1(self) -> None:
        self._switch_to_pane(_PANE_IDS[0])

    def action_pane_2(self) -> None:
        self._switch_to_pane(_PANE_IDS[1])

    def action_pane_3(self) -> None:
        self._switch_to_pane(_PANE_IDS[2])

    def action_pane_4(self) -> None:
        self._switch_to_pane(_PANE_IDS[3])

    def action_pane_5(self) -> None:
        self._switch_to_pane(_PANE_IDS[4])

    def action_next_pane(self) -> None:
        tabs = self.query_one("#main-tabs", TabbedContent)
        current = tabs.active or _PANE_IDS[0]
        idx = _PANE_IDS.index(current) if current in _PANE_IDS else 0
        self._switch_to_pane(_PANE_IDS[(idx + 1) % len(_PANE_IDS)])

    def action_prev_pane(self) -> None:
        tabs = self.query_one("#main-tabs", TabbedContent)
        current = tabs.active or _PANE_IDS[0]
        idx = _PANE_IDS.index(current) if current in _PANE_IDS else 0
        self._switch_to_pane(_PANE_IDS[(idx - 1) % len(_PANE_IDS)])

    def action_blur_input(self) -> None:
        if isinstance(self.focused, Input):
            self.set_focus(None)

    def action_focus_add_path(self) -> None:
        self._switch_to_pane("tab-queue")
        self.query_one("#queue-path-input", Input).focus()

    def action_browse_folder(self) -> None:
        self._switch_to_pane("tab-queue")
        self._open_browse_modal()

    def action_show_help(self) -> None:
        if isinstance(self.screen, HelpModal):
            self.screen.dismiss(None)
            return
        self.push_screen(HelpModal())

    def action_start_from_key(self) -> None:
        tabs = self.query_one("#main-tabs", TabbedContent)
        if tabs.active not in ("tab-queue", "tab-plan"):
            self.notify("Switch to Queue (1) or Plan (2) to start an upload.", severity="warning")
            return
        self.action_start_run()

    def action_cancel_from_key(self) -> None:
        if not self._is_running:
            return
        self.push_screen(
            ConfirmActionModal(
                title="Cancel Active Upload",
                message="Cancel the active upload?\nCompleted files stay uploaded; nothing will be deleted.",
                confirm_label="Cancel Upload",
                cancel_label="Keep Running",
                confirm_id="btn-cancel-run-confirm",
                cancel_id="btn-cancel-run-keep",
            ),
            callback=lambda confirmed: self.action_cancel_run() if confirmed else None,
        )

    def action_quit_app(self) -> None:
        if self._is_running and self._cancel_token is not None:
            def _on_quit_confirm(confirmed: Optional[bool]) -> None:
                if not confirmed:
                    return
                self._cancel_and_quit()

            self.push_screen(
                ConfirmActionModal(
                    title="Upload In Progress",
                    message=(
                        "An upload is currently running.\n"
                        "Cancel upload, save run history, and quit? Nothing will be deleted."
                    ),
                    confirm_label="Cancel & Quit",
                    cancel_label="Keep Running",
                    confirm_id="btn-quit-confirm",
                    cancel_id="btn-quit-cancel",
                ),
                callback=_on_quit_confirm,
            )
            return
        self.exit(0)

    def _cancel_and_quit(self) -> None:
        if self._cancel_token is not None:
            self._cancel_token.cancel()
        if self._is_running and self._run_worker is not None:
            self.query_one("#btn-run-cancel", Button).disabled = True
            self.query_one("#run-log", Log).write_line("Cancelling upload before quit...")

            async def _wait_then_exit() -> None:
                if self._run_worker is not None:
                    await self._run_worker.wait()
                    await asyncio.sleep(0)
                self.exit(0)

            self.run_worker(_wait_then_exit(), name="gpic-quit-wait")
        else:
            self.exit(0)

    def _retry_paths(self, failed_paths: Sequence[str]) -> None:
        normalized = [p for p in (_normalize_root_path(str(raw)) for raw in failed_paths) if p]
        self._roots = list(dict.fromkeys(normalized))
        self._switch_to_pane("tab-queue")
        self._rescan_queue()
        self.notify(f"Loaded {len(self._roots)} failed/cancelled file(s) into Queue.")

    def action_retry_failed(self) -> None:
        failed_paths: list[str] = []
        if self.last_run_result is not None:
            failed_paths = [
                fr.path
                for fr in self.last_run_result.results
                if fr.status in ("failed", "cancelled")
            ]
        if not failed_paths:
            selected_entry = self._selected_history_entry()
            if selected_entry is not None:
                raw_paths = selected_entry.get("failed_paths") or []
                failed_paths = [str(p) for p in raw_paths if p]
        if not failed_paths:
            for entry in self._history_entries:
                raw_paths = entry.get("failed_paths") or []
                if raw_paths:
                    failed_paths = [str(p) for p in raw_paths if p]
                    break

        if not failed_paths:
            self.notify("No failed or cancelled files to retry.", severity="warning")
            return
        self._retry_paths(failed_paths)

    # ------------------------------------------------------------------
    # Queue pane
    # ------------------------------------------------------------------

    def _parse_extensions(self) -> Optional[set[str]]:
        raw = self._ext_filter_raw.strip()
        if not raw:
            return None
        parts = [p.strip().lower() for p in raw.replace(";", ",").split(",") if p.strip()]
        if not parts:
            return None
        return {p if p.startswith(".") else f".{p}" for p in parts}

    def _add_queue_path(self, raw: str) -> None:
        norm = _normalize_root_path(raw)
        if not norm:
            return
        if norm in self._roots:
            self.notify(f"Already queued: {norm}", severity="warning")
            return
        self._roots.append(norm)
        if not os.path.exists(norm):
            self.notify(f"Path not found: {norm}", severity="warning")
        self._rescan_queue()

    def _add_path_from_input(self) -> None:
        inp = self.query_one("#queue-path-input", Input)
        raw = inp.value
        inp.value = ""
        self._add_queue_path(raw)

    def _open_browse_modal(self) -> None:
        start_dir = self._roots[-1] if self._roots and os.path.isdir(self._roots[-1]) else None
        self.push_screen(
            BrowseFolderModal(start_path=start_dir),
            callback=lambda chosen: self._add_queue_path(chosen) if chosen else None,
        )

    def _remove_selected_root(self) -> None:
        tbl = self.query_one("#queue-roots-table", DataTable)
        if not self._roots or tbl.row_count == 0:
            return
        row_idx = tbl.cursor_row
        if 0 <= row_idx < len(self._roots):
            removed = self._roots.pop(row_idx)
            self._rescan_queue()
            self.notify(f"Removed {removed}")

    def on_key(self, event: events.Key) -> None:
        if self.screen is not self.screen_stack[0]:
            return
        if event.key in ("delete", "backspace"):
            try:
                queue_tbl = self.query_one("#queue-roots-table", DataTable)
            except Exception:
                return
            if self.focused is queue_tbl:
                self._remove_selected_root()
                event.stop()
                event.prevent_default()

    @on(Button.Pressed, "#btn-queue-add")
    def _on_queue_add(self) -> None:
        self._add_path_from_input()

    @on(Button.Pressed, "#btn-queue-browse")
    def _on_queue_browse(self) -> None:
        self._open_browse_modal()

    @on(Input.Submitted, "#queue-path-input")
    def _on_queue_input_submitted(self) -> None:
        self._add_path_from_input()

    @on(Button.Pressed, "#btn-queue-remove")
    def _on_queue_remove(self) -> None:
        self._remove_selected_root()

    @on(Button.Pressed, "#btn-queue-clear")
    def _on_queue_clear(self) -> None:
        self._roots.clear()
        self._rescan_queue()

    @on(Button.Pressed, "#btn-queue-rescan")
    def _on_queue_rescan(self) -> None:
        if self._ext_debounce_timer is not None:
            self._ext_debounce_timer.stop()
            self._ext_debounce_timer = None
        self._ext_filter_raw = self.query_one("#queue-ext-input", Input).value
        self._rescan_queue()

    @on(Input.Changed, "#queue-ext-input")
    def _on_queue_ext_changed(self, event: Input.Changed) -> None:
        self._ext_filter_raw = event.value
        if self._ext_debounce_timer is not None:
            self._ext_debounce_timer.stop()
        self._ext_debounce_timer = self.set_timer(0.2, self._rescan_queue)

    @on(Input.Submitted, "#queue-ext-input")
    def _on_queue_ext_submitted(self) -> None:
        if self._ext_debounce_timer is not None:
            self._ext_debounce_timer.stop()
            self._ext_debounce_timer = None
        self._ext_filter_raw = self.query_one("#queue-ext-input", Input).value
        self._rescan_queue()

    @on(Checkbox.Changed, "#chk-recursive")
    def _on_recursive_changed(self, event: Checkbox.Changed) -> None:
        self._recursive = bool(event.value)
        self._rescan_queue()

    def _rescan_queue(self) -> None:
        if self._ext_debounce_timer is not None:
            self._ext_debounce_timer.stop()
            self._ext_debounce_timer = None

        self._scan_seq += 1
        seq = self._scan_seq
        if not self._roots:
            self._scan_worker = None
            self._apply_scan_result(
                ScanResult(files=(), roots=(), issues=(), total_bytes=0),
                seq,
            )
            return

        roots_snapshot = list(self._roots)
        recursive = self._recursive
        exts = self._parse_extensions()
        self.query_one("#queue-summary", Static).update("Scanning queued paths...")
        self._scan_worker = self.run_worker(
            lambda: self._scan_worker_fn(roots_snapshot, recursive, exts, seq),
            name="gpic-queue-scan",
            group="queue-scan",
            thread=True,
            exclusive=True,
        )

    def _scan_worker_fn(
        self,
        roots: list[str],
        recursive: bool,
        exts: Optional[set[str]],
        seq: int,
    ) -> ScanResult:
        result = core_scan(roots, recursive=recursive, extensions=exts)
        self._dispatch_to_main(lambda: self._apply_scan_result(result, seq))
        return result

    def _apply_scan_result(self, result: ScanResult, seq: int) -> None:
        if seq != self._scan_seq:
            return
        self.scan_result = result

        tbl = self.query_one("#queue-roots-table", DataTable)
        tbl.clear()
        for r in result.roots:
            issue_parts = []
            if r.missing_count:
                issue_parts.append(f"{r.missing_count} missing")
            if r.unreadable_count:
                issue_parts.append(f"{r.unreadable_count} unreadable")
            if r.unsupported_count:
                issue_parts.append(f"{r.unsupported_count} unsupported")
            issue_text = ", ".join(issue_parts) if issue_parts else "ok"
            tbl.add_row(
                r.root,
                str(r.file_count),
                _format_size(r.total_bytes),
                issue_text,
                key=r.root,
            )

        summary = self.query_one("#queue-summary", Static)
        if not self._roots:
            summary.update("No paths queued. Press 'a' to add a file or folder, or 'b' to browse.")
        else:
            summary.update(
                f"Roots: {len(result.roots)} | "
                f"Files: {len(result.files)} | "
                f"Total: {_format_size(result.total_bytes)} | "
                f"Issues: {len(result.issues)}"
            )

        issues_panel = self.query_one("#queue-issues-panel", Static)
        if result.issues:
            lines = [
                f"[{issue.code}] {issue.path or issue.root}: {issue.message}"
                for issue in result.issues[:6]
            ]
            if len(result.issues) > 6:
                lines.append(f"... and {len(result.issues) - 6} more scan issue(s)")
            issues_panel.update("Scan issues:\n" + "\n".join(lines))
            issues_panel.display = True
        else:
            issues_panel.update("")
            issues_panel.display = False

        self._rebuild_plan()

    async def wait_for_scan(self) -> ScanResult:
        """Await the active queue scan worker, if one is running."""
        if self._scan_worker is not None:
            await self._scan_worker.wait()
            await asyncio.sleep(0)
        return self.scan_result

    # ------------------------------------------------------------------
    # Plan pane (strictly offline; zero network calls)
    # ------------------------------------------------------------------

    def _resolve_active_credential(self) -> Optional[Credential]:
        if self._selected_account:
            cred = self.config.get_credential(self._selected_account)
            if cred is not None:
                return cred
        if self.config.config.selected_email:
            return self.config.get_credential(self.config.config.selected_email)
        return None

    def _rebuild_plan(self) -> None:
        cred = self._resolve_active_credential()
        account_arg: Credential | str = cred if cred is not None else (self._selected_account or "")

        threads_val = self._thread_count
        delete_policy = (
            DeletePolicy.DELETE_VERIFIED if self._delete else DeletePolicy.KEEP
        )
        options = UploadOptions(
            threads=threads_val,
            force=self._force,
            recursive=self._recursive,
            delete_policy=delete_policy,
            album=self._album,
            saver=(self._quality == "saver"),
            use_quota=(self._quality == "quota"),
            proxy=self._proxy,
        )
        self.upload_plan = core_plan(
            self.scan_result,
            options,
            account_arg,
            auto_threads_fn=self._auto_threads_fn,
        )

        acct_display = self.upload_plan.account_email or "(none)"
        thr_display = (
            f"{self.upload_plan.threads} (auto)"
            if self.upload_plan.options.threads <= 0
            else str(self.upload_plan.threads)
        )
        if self.upload_plan.album_mode == "auto":
            if self.upload_plan.files:
                counts = Counter(pf.album_name for pf in self.upload_plan.files)
                ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
                top = ", ".join(f"{name} ({cnt})" for name, cnt in ordered[:4])
                extra = f", +{len(ordered) - 4} more" if len(ordered) > 4 else ""
                album_display = f"{len(ordered)} album(s): {top}{extra}"
            else:
                album_display = "AUTO (by folder)"
        elif self.upload_plan.album_mode == "single":
            album_display = self.upload_plan.album_name
        else:
            album_display = "none"

        proxy_part = f" | Proxy: {redact_secrets(self._proxy)}" if self._proxy else ""
        line1 = (
            f"Account: {acct_display} | Files: {self.upload_plan.total_files} "
            f"({_format_size(self.upload_plan.total_bytes)}) | Quality: {self.upload_plan.quality_label}"
        )
        line2 = (
            f"Threads: {thr_display} | Album: {album_display} | "
            f"Delete: {self.upload_plan.delete_policy.value}{proxy_part}"
        )
        self.query_one("#plan-summary", Static).update(f"{line1}\n{line2}")

        danger = self.query_one("#plan-delete-danger", Static)
        if self._delete:
            danger.update("DANGER: Files will be permanently deleted from disk after verified upload!")
            danger.display = True
        else:
            danger.update("")
            danger.display = False

        warnings: list[str] = []
        if cred is None:
            warnings.append("No active account credential selected (manage in Accounts tab).")
        missing_n = sum(1 for i in self.scan_result.issues if i.kind == "missing")
        unreadable_n = sum(1 for i in self.scan_result.issues if i.kind == "unreadable")
        unsupported_n = sum(1 for i in self.scan_result.issues if i.kind == "unsupported")
        if missing_n:
            warnings.append(f"{missing_n} missing path(s)")
        if unreadable_n:
            warnings.append(f"{unreadable_n} unreadable path(s)")
        if unsupported_n:
            warnings.append(f"{unsupported_n} unsupported file(s)")
        name_counts = Counter(Path(pf.path).name for pf in self.upload_plan.files)
        dup_names = [name for name, count in name_counts.items() if count > 1]
        if dup_names:
            warnings.append(f"{len(dup_names)} duplicate filename(s) across folders")
        if not self._force and self.upload_plan.files:
            warnings.append("Existing library matches will be skipped (Force is OFF)")

        warn_widget = self.query_one("#plan-warnings", Static)
        warn_widget.update("Warnings: " + "; ".join(warnings) if warnings else "No plan warnings.")

        preview_note = self.query_one("#plan-preview-note", Static)
        if len(self.upload_plan.files) > 200:
            preview_note.update(f"Showing first 200 of {len(self.upload_plan.files)} files.")
            preview_note.display = True
        else:
            preview_note.update("")
            preview_note.display = False

        tbl = self.query_one("#plan-preview-table", DataTable)
        tbl.clear()
        for pf in self.upload_plan.files[:200]:
            tbl.add_row(
                Path(pf.path).name,
                _format_size(pf.size_bytes),
                pf.album_name or "-",
                "delete" if pf.delete_policy == DeletePolicy.DELETE_VERIFIED else "keep",
                key=pf.path,
            )

    @on(Select.Changed, "#plan-account")
    def _on_plan_account_changed(self, event: Select.Changed) -> None:
        if event.value is Select.NULL or not event.value:
            self._selected_account = ""
        else:
            self._selected_account = str(event.value)
        self._rebuild_plan()

    @on(Select.Changed, "#plan-quality")
    def _on_plan_quality_changed(self, event: Select.Changed) -> None:
        if event.value is not Select.NULL and event.value:
            self._quality = str(event.value)
        self._rebuild_plan()

    @on(Input.Changed, "#plan-album")
    def _on_plan_album_changed(self, event: Input.Changed) -> None:
        self._album = event.value
        self._rebuild_plan()

    @on(Input.Changed, "#plan-threads")
    def _on_plan_threads_changed(self, event: Input.Changed) -> None:
        raw = event.value.strip()
        err_widget = self.query_one("#plan-threads-error", Static)
        if not raw:
            self._thread_count = 0
            err_widget.update("")
            err_widget.display = False
            self._rebuild_plan()
            return
        try:
            val = int(raw)
        except ValueError:
            err_widget.update(f"Invalid threads '{raw}': enter an integer 0..32 (0 = auto).")
            err_widget.display = True
            return
        if val < 0 or val > 32:
            err_widget.update(f"Threads '{val}' out of range: must be 0..32 (0 = auto).")
            err_widget.display = True
            return
        self._thread_count = val
        err_widget.update("")
        err_widget.display = False
        self._rebuild_plan()

    @on(Checkbox.Changed, "#chk-delete")
    def _on_plan_delete_changed(self, event: Checkbox.Changed) -> None:
        self._delete = bool(event.value)
        self._rebuild_plan()

    @on(Checkbox.Changed, "#chk-force")
    def _on_plan_force_changed(self, event: Checkbox.Changed) -> None:
        self._force = bool(event.value)
        self._rebuild_plan()

    @on(Button.Pressed, "#btn-plan-start")
    def _on_plan_start(self) -> None:
        self.action_start_run()

    # ------------------------------------------------------------------
    # Run execution & live events
    # ------------------------------------------------------------------

    def _format_run_error_detail(self, state: _RunFileState) -> str:
        code_tag = f"[{state.error_code}] " if state.error_code else ""
        hint = _recovery_hint_for_code(state.error_code)
        hint_part = f" | Hint: {hint}" if hint else ""
        return f"{code_tag}{state.path}: {state.error or state.reason}{hint_part}"

    def _set_run_detail(self, text: str, *, is_error: bool = False) -> None:
        widget = self.query_one("#run-error-detail", Static)
        widget.update(text)
        if is_error:
            widget.remove_class("summary-line")
            widget.add_class("error-line")
        else:
            widget.remove_class("error-line")
            widget.add_class("summary-line")

    def _update_filter_buttons(self) -> None:
        counts = Counter(s.status for s in self._run_rows.values())
        n_all = len(self._run_rows)
        n_uploaded = counts.get("uploaded", 0)
        n_skipped = counts.get("skipped", 0)
        n_failed = counts.get("failed", 0) + counts.get("cancelled", 0)
        n_active = n_all - n_uploaded - n_skipped - n_failed

        mapping = (
            ("#filter-all", "all", f"All ({n_all})"),
            ("#filter-active", "active", f"Active ({n_active})"),
            ("#filter-uploaded", "uploaded", f"Done ({n_uploaded})"),
            ("#filter-skipped", "skipped", f"Skipped ({n_skipped})"),
            ("#filter-failed", "failed", f"Failed ({n_failed})"),
        )
        for btn_id, f_name, label in mapping:
            btn = self.query_one(btn_id, Button)
            btn.label = label
            btn.variant = "primary" if self._run_filter == f_name else "default"

    def action_start_run(self) -> None:
        if self._is_running:
            self.notify("Upload already running.", severity="warning")
            return

        self._rebuild_plan()
        if self.upload_plan is None or not self.upload_plan.files:
            self._switch_to_pane("tab-queue")
            self.notify("Queue has no runnable media files.", severity="warning")
            return

        cred = self._resolve_active_credential()
        if cred is None:
            self._switch_to_pane("tab-accounts")
            self.notify("Add or select an account before starting.", severity="error")
            return

        if self.upload_plan.delete_policy == DeletePolicy.DELETE_VERIFIED:
            def _handle_delete_choice(choice: Optional[str]) -> None:
                if choice == "delete":
                    self._begin_run()
                elif choice == "keep":
                    self._delete = False
                    self.query_one("#chk-delete", Checkbox).value = False
                    self._rebuild_plan()
                    self._begin_run()

            self.push_screen(
                ConfirmDeleteModal(self.upload_plan.total_files),
                callback=_handle_delete_choice,
            )
            return

        self._begin_run()

    def _begin_run(self) -> None:
        if self.upload_plan is None:
            return
        plan_to_run = self.upload_plan

        self._is_running = True
        self._cancel_token = CancelToken()
        self._run_start_mono = time.monotonic()
        self._last_error_text = ""
        self._run_filter = "all"
        self._run_search = ""
        self.query_one("#run-search-input", Input).value = ""
        self._run_rows.clear()
        self._run_order.clear()

        for pf in plan_to_run.files:
            self._run_order.append(pf.path)
            self._run_rows[pf.path] = _RunFileState(
                path=pf.path,
                name=Path(pf.path).name,
                size_bytes=pf.size_bytes,
                total_bytes=pf.size_bytes,
                status="queued",
            )

        self._switch_to_pane("tab-run")
        self.query_one("#btn-run-cancel", Button).disabled = False
        pbar = self.query_one("#run-overall-progress", ProgressBar)
        pbar.update(total=max(1, plan_to_run.total_bytes), progress=0)
        self._set_run_detail("Running...", is_error=False)
        log_widget = self.query_one("#run-log", Log)
        log_widget.write_line(
            f"Starting upload of {plan_to_run.total_files} file(s) "
            f"({_format_size(plan_to_run.total_bytes)}) as {plan_to_run.account_email}"
        )
        if plan_to_run.album_mode == "auto":
            log_widget.write_line("Album mode: AUTO (by folder)")
        elif plan_to_run.album_mode == "single":
            log_widget.write_line(f"Target album: {plan_to_run.album_name}")

        self._update_filter_buttons()
        self._rebuild_run_table()
        self._update_run_header()
        self.refresh_bindings()

        if self._run_ticker is not None:
            self._run_ticker.stop()
        self._run_ticker = self.set_interval(0.5, self._on_run_tick)

        if self.config.get_credential(plan_to_run.account_email) is not None:
            self.config.mark_used(plan_to_run.account_email)

        cancel_token = self._cancel_token
        self._run_worker = self.run_worker(
            lambda: self._run_worker_fn(plan_to_run, cancel_token),
            name="gpic-upload-run",
            thread=True,
            exclusive=True,
        )

    def _on_run_tick(self) -> None:
        if self._is_running:
            self._update_run_header()

    def _run_worker_fn(self, upload_plan: UploadPlan, cancel_token: CancelToken) -> RunResult:
        def _observer(event: object) -> None:
            self._dispatch_core_event(event)

        result = core_run(
            upload_plan,
            observer=_observer,
            cancel_token=cancel_token,
            manager_cls=self._manager_cls,
        )
        self._dispatch_to_main(lambda: self._on_run_finished(result, upload_plan))
        return result

    def _dispatch_to_main(self, fn: Callable[[], None]) -> None:
        if threading.get_ident() == self._main_thread_id:
            fn()
        else:
            try:
                self.call_from_thread(fn)
            except RuntimeError:
                pass

    def _dispatch_core_event(self, event: object) -> None:
        self._dispatch_to_main(lambda: self._handle_core_event(event))

    def _handle_core_event(self, event: object) -> None:
        cred = self.upload_plan.credential if self.upload_plan else None
        log_widget = self.query_one("#run-log", Log)

        if isinstance(event, CoreFileProgress):
            state = self._run_rows.get(event.file_path)
            if state is None:
                for candidate in self._run_rows.values():
                    if candidate.name == event.file_name:
                        state = candidate
                        break
            if state is not None:
                prev_status = state.status
                state.status = event.status
                state.bytes_uploaded = event.bytes_uploaded
                if event.total_bytes > 0:
                    state.total_bytes = event.total_bytes
                    if state.size_bytes <= 0:
                        state.size_bytes = event.total_bytes
                state.attempt = event.attempt
                total = state.total_bytes or state.size_bytes
                if event.status == "skipped":
                    state.resume_offset = 0
                    state.newly_transferred = 0
                elif event.status in ("uploading", "resuming", "committing", "completed"):
                    raw_resumed = max(0, int(event.resume_offset or 0))
                    if total > 0:
                        raw_resumed = min(raw_resumed, total)
                    state.resume_offset = max(state.resume_offset, raw_resumed)
                    bytes_up = max(0, int(event.bytes_uploaded or 0))
                    newly = max(0, bytes_up - state.resume_offset)
                    if event.status == "completed" and total > 0:
                        newly = max(newly, max(0, total - state.resume_offset))
                    if total > 0:
                        newly = min(newly, max(0, total - state.resume_offset))
                    state.newly_transferred = max(state.newly_transferred, newly)
                if event.message:
                    state.reason = redact_secrets(event.message, cred=cred)
                if prev_status != event.status:
                    log_widget.write_line(f"{state.name}: {event.status}")
                self._sync_run_row(state)
                self._update_filter_buttons()
                self._update_run_header()
            return

        if isinstance(event, FileResult):
            state = self._run_rows.get(event.path)
            if state is None:
                state = _RunFileState(
                    path=event.path,
                    name=Path(event.path).name,
                    size_bytes=event.size_bytes,
                    total_bytes=event.size_bytes,
                )
                self._run_rows[event.path] = state
                self._run_order.append(event.path)
            state.status = event.status
            total = state.total_bytes or state.size_bytes
            if event.status == "skipped":
                state.bytes_uploaded = total
                state.resume_offset = 0
                state.newly_transferred = 0
            elif event.status == "uploaded":
                state.bytes_uploaded = total
                state.newly_transferred = max(
                    state.newly_transferred,
                    max(0, total - state.resume_offset),
                )
            state.media_key = event.media_key
            state.reason = redact_secrets(event.reason or event.error or event.status, cred=cred)
            state.delete_reason = redact_secrets(event.delete_reason, cred=cred)
            state.error = redact_secrets(event.error, cred=cred)
            state.error_code = event.error_code
            if state.error:
                self._last_error_text = self._format_run_error_detail(state)
                self._set_run_detail(self._last_error_text, is_error=True)
            log_widget.write_line(
                f"{state.name}: {state.status}"
                + (f" [{state.media_key}]" if state.media_key else "")
                + (f" - {state.reason}" if state.reason else "")
            )
            self._sync_run_row(state)
            self._update_filter_buttons()
            self._update_run_header()
            return

        if isinstance(event, CoreError):
            msg = redact_secrets(event.message, cred=cred)
            prefix = f"[{event.code}] {event.path}: " if event.path else f"[{event.code}] "
            self._last_error_text = f"{prefix}{msg}"
            self._set_run_detail(self._last_error_text, is_error=True)
            log_widget.write_line(f"ERROR {self._last_error_text}")

    def _on_run_finished(self, run_result: RunResult, upload_plan: UploadPlan) -> None:
        self._is_running = False
        if self._run_ticker is not None:
            self._run_ticker.stop()
            self._run_ticker = None
        self.last_run_result = run_result
        cred = upload_plan.credential
        self.query_one("#btn-run-cancel", Button).disabled = True
        self.refresh_bindings()

        for fr in run_result.results:
            state = self._run_rows.get(fr.path)
            if state is None:
                state = _RunFileState(
                    path=fr.path,
                    name=Path(fr.path).name,
                    size_bytes=fr.size_bytes,
                    total_bytes=fr.size_bytes,
                )
                self._run_rows[fr.path] = state
                self._run_order.append(fr.path)
            state.status = fr.status
            total = state.total_bytes or state.size_bytes
            if fr.status == "skipped":
                state.bytes_uploaded = total
                state.resume_offset = 0
                state.newly_transferred = 0
            elif fr.status == "uploaded":
                state.bytes_uploaded = total
                state.newly_transferred = max(
                    state.newly_transferred,
                    max(0, total - state.resume_offset),
                )
            state.media_key = fr.media_key
            reason_parts = [redact_secrets(fr.reason, cred=cred)] if fr.reason else []
            if fr.delete_reason and fr.delete_reason not in reason_parts:
                reason_parts.append(redact_secrets(fr.delete_reason, cred=cred))
            state.reason = "; ".join(p for p in reason_parts if p) or fr.status
            state.delete_reason = redact_secrets(fr.delete_reason, cred=cred)
            state.error = redact_secrets(fr.error, cred=cred)
            state.error_code = fr.error_code
            if state.error and not self._last_error_text:
                self._last_error_text = self._format_run_error_detail(state)

        self._update_filter_buttons()
        self._rebuild_run_table()
        self._update_run_header(
            final_summary=run_result.summary,
            cancelled=run_result.cancelled,
            album_results=run_result.album_results,
        )

        log_widget = self.query_one("#run-log", Log)
        for ar in run_result.album_results:
            alb_name = ar.get("album") or ar.get("name") or "(album)"
            added = ar.get("added", ar.get("count", 0))
            log_widget.write_line(f"Album '{alb_name}': {added} item(s) added")
        for alb_err in run_result.summary.album_errors:
            log_widget.write_line(f"Album warning: {redact_secrets(alb_err, cred=cred)}")

        if self._last_error_text:
            self._set_run_detail(self._last_error_text, is_error=True)
        elif run_result.cancelled:
            self._set_run_detail(
                "Run cancelled. Press 'r' to reload unfinished files into Queue, "
                "or re-run to resume from cached progress.",
                is_error=False,
            )
            log_widget.write_line(
                "Cancelled: press 'r' to retry unfinished files or re-run to resume."
            )
        else:
            self._set_run_detail("Run finished cleanly.", is_error=False)

        s = run_result.summary
        log_widget.write_line(
            f"Done: {s.uploaded} uploaded, {s.skipped} skipped, {s.failed} failed, "
            f"{s.cancelled} cancelled, {s.deleted} deleted ({s.elapsed_seconds:.2f}s)"
        )

        self._persist_run_history(run_result, upload_plan)
        self._refresh_history_ui()

    def _persist_run_history(self, run_result: RunResult, upload_plan: UploadPlan) -> None:
        s = run_result.summary
        if run_result.cancelled:
            run_status = "cancelled"
        elif s.failed > 0:
            run_status = "completed_with_errors"
        else:
            run_status = "completed"
        ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
        summary_dict = {
            "timestamp": ts,
            "account_email": run_result.account_email,
            "total_files": s.total_files,
            "uploaded": s.uploaded,
            "skipped": s.skipped,
            "failed": s.failed,
            "cancelled": s.cancelled,
            "deleted": s.deleted,
            "total_bytes": s.total_bytes,
            "elapsed_seconds": round(s.elapsed_seconds, 3),
            "status": run_status,
        }
        self.config.save_last_run(summary_dict)

        roots = [r.root for r in upload_plan.roots]
        failed_paths = [
            fr.path for fr in run_result.results if fr.status in ("failed", "cancelled")
        ]
        output_dir = ""
        if roots:
            first_root = Path(roots[0])
            output_dir = str(first_root if first_root.is_dir() else first_root.parent)
        self.config.append_run_history(
            {
                **summary_dict,
                "roots": roots,
                "failed_paths": failed_paths,
                "output_dir": output_dir,
            }
        )

    def _matches_run_filter(self, state: _RunFileState) -> bool:
        if self._run_filter == "active":
            if state.status in ("uploaded", "skipped", "failed", "cancelled"):
                return False
        elif self._run_filter == "uploaded":
            if state.status != "uploaded":
                return False
        elif self._run_filter == "skipped":
            if state.status != "skipped":
                return False
        elif self._run_filter == "failed":
            if state.status not in ("failed", "cancelled"):
                return False

        q = self._run_search.strip().lower()
        if q and q not in state.name.lower() and q not in state.path.lower():
            return False
        return True

    def _format_run_row(self, state: _RunFileState) -> tuple[str, Text, str, str, str]:
        if state.status in ("uploaded", "skipped"):
            prog = _format_size(state.size_bytes)
        elif state.total_bytes > 0 and state.bytes_uploaded > 0:
            pct = min(100.0, (state.bytes_uploaded / state.total_bytes) * 100.0)
            prog = f"{pct:.0f}% ({_format_size(state.bytes_uploaded)}/{_format_size(state.total_bytes)})"
        else:
            prog = _format_size(state.size_bytes)
        return (
            state.name,
            _styled_status(state.status),
            prog,
            state.media_key or "-",
            state.reason or "-",
        )

    def _rebuild_run_table(self) -> None:
        tbl = self.query_one("#run-files-table", DataTable)
        tbl.clear()
        for path in self._run_order:
            state = self._run_rows[path]
            if self._matches_run_filter(state):
                tbl.add_row(*self._format_run_row(state), key=path)

    def _sync_run_row(self, state: _RunFileState) -> None:
        tbl = self.query_one("#run-files-table", DataTable)
        should_show = self._matches_run_filter(state)
        row_exists = state.path in tbl.rows
        if should_show and not row_exists:
            tbl.add_row(*self._format_run_row(state), key=state.path)
            return
        if not should_show and row_exists:
            tbl.remove_row(state.path)
            return
        if should_show and row_exists:
            col_keys = list(tbl.columns.keys())
            for idx, val in enumerate(self._format_run_row(state)):
                tbl.update_cell(state.path, col_keys[idx], val)

    def _overall_byte_progress(self) -> tuple[int, int]:
        total_bytes = sum(s.size_bytes for s in self._run_rows.values())
        skipped_bytes = sum(s.size_bytes for s in self._run_rows.values() if s.status == "skipped")
        resumed_bytes = sum(
            min(s.resume_offset, s.size_bytes)
            for s in self._run_rows.values()
            if s.status != "skipped"
        )
        effective_total = max(0, total_bytes - skipped_bytes - resumed_bytes)
        transferred = sum(
            s.newly_transferred
            for s in self._run_rows.values()
            if s.status != "skipped"
        )
        if effective_total <= 0:
            done_count = sum(
                1
                for s in self._run_rows.values()
                if s.status in ("uploaded", "skipped", "failed", "cancelled")
            )
            failed_count = sum(1 for s in self._run_rows.values() if s.status == "failed")
            if self._run_order and done_count >= len(self._run_order) and failed_count == 0:
                return (1, 1)
            return (0, max(total_bytes, 1))
        return (min(transferred, effective_total), effective_total)

    def _update_run_header(
        self,
        *,
        final_summary: Optional[BatchSummary] = None,
        cancelled: bool = False,
        album_results: tuple[dict[str, Any], ...] = (),
    ) -> None:
        total = len(self._run_order)
        done = sum(
            1
            for s in self._run_rows.values()
            if s.status in ("uploaded", "skipped", "failed", "cancelled")
        )
        transferred, effective_total = self._overall_byte_progress()
        elapsed = max(0.001, time.monotonic() - self._run_start_mono) if self._run_start_mono else 0.001
        raw_transferred = sum(
            s.newly_transferred for s in self._run_rows.values() if s.status != "skipped"
        )
        speed = (raw_transferred / elapsed) if self._is_running else 0.0
        remaining_bytes = max(0, effective_total - transferred)
        eta = (remaining_bytes / speed) if speed > 0 else 0.0

        pbar = self.query_one("#run-overall-progress", ProgressBar)
        pbar.update(total=max(1, effective_total), progress=transferred)

        if final_summary is not None:
            label = (
                "Cancelled"
                if cancelled
                else ("Completed with errors" if final_summary.failed else "Completed")
            )
            alb_part = f" | {len(album_results)} album(s)" if album_results else ""
            header_text = (
                f"{label}: {final_summary.uploaded} ok, {final_summary.skipped} skip, "
                f"{final_summary.failed} fail, {final_summary.cancelled} cancel | "
                f"{_format_size(final_summary.total_bytes)} | {final_summary.elapsed_seconds:.2f}s{alb_part}"
            )
        elif self._is_running:
            pct = (transferred / effective_total * 100.0) if effective_total > 0 else 0.0
            header_text = (
                f"Running {done}/{total} files ({pct:.0f}%) | "
                f"{_format_size(raw_transferred)}/{_format_size(effective_total)} | "
                f"{_format_size(int(speed))}/s | ETA {_format_eta(eta)}"
            )
        else:
            header_text = "Status: Idle — Queue files and press Start on Plan"
        self.query_one("#run-status-header", Static).update(header_text)

    def action_cancel_run(self) -> None:
        if self._is_running and self._cancel_token is not None:
            self._cancel_token.cancel()
            self.query_one("#btn-run-cancel", Button).disabled = True
            self.query_one("#run-log", Log).write_line("Cancellation requested...")

    @on(Button.Pressed, "#btn-run-cancel")
    def _on_run_cancel_pressed(self) -> None:
        self.action_cancel_run()

    def _set_run_filter(self, name: str) -> None:
        self._run_filter = name
        self._update_filter_buttons()
        self._rebuild_run_table()

    @on(Button.Pressed, "#filter-all")
    def _filter_all(self) -> None:
        self._set_run_filter("all")

    @on(Button.Pressed, "#filter-active")
    def _filter_active(self) -> None:
        self._set_run_filter("active")

    @on(Button.Pressed, "#filter-uploaded")
    def _filter_uploaded(self) -> None:
        self._set_run_filter("uploaded")

    @on(Button.Pressed, "#filter-skipped")
    def _filter_skipped(self) -> None:
        self._set_run_filter("skipped")

    @on(Button.Pressed, "#filter-failed")
    def _filter_failed(self) -> None:
        self._set_run_filter("failed")

    @on(Input.Changed, "#run-search-input")
    def _on_run_search_changed(self, event: Input.Changed) -> None:
        self._run_search = event.value
        self._rebuild_run_table()

    @on(DataTable.RowHighlighted, "#run-files-table")
    def _on_run_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        key = str(event.row_key.value) if event.row_key is not None else ""
        state = self._run_rows.get(key)
        if state is None:
            return
        if state.status == "failed" or state.error:
            detail = self._format_run_error_detail(state)
            self._set_run_detail(detail, is_error=True)
        else:
            key_part = f" [{state.media_key}]" if state.media_key else ""
            detail = f"{state.path}: {state.reason or state.status}{key_part}"
            self._set_run_detail(detail, is_error=False)

    @on(Button.Pressed, "#btn-run-copy-error")
    def _on_copy_error(self) -> None:
        tbl = self.query_one("#run-files-table", DataTable)
        detail = ""
        if tbl.row_count > 0:
            visible_keys = list(tbl.rows.keys())
            if 0 <= tbl.cursor_row < len(visible_keys):
                row_key = str(visible_keys[tbl.cursor_row].value)
                state = self._run_rows.get(row_key)
                if state and (state.error or state.reason):
                    code_tag = f"[{state.error_code}] " if state.error_code else ""
                    detail = f"{code_tag}{state.path}: {state.error or state.reason}"
        if not detail:
            detail = self._last_error_text
        if not detail:
            self.notify("No error message to copy.", severity="warning")
            return
        self.copy_to_clipboard(detail)
        self._set_run_detail(f"Copied: {detail}", is_error=False)
        self.notify("Error copied to clipboard.")

    async def wait_for_run(self) -> Optional[RunResult]:
        """Await the active upload worker, if one is running."""
        if self._run_worker is not None:
            await self._run_worker.wait()
            await asyncio.sleep(0)
        return self.last_run_result

    # ------------------------------------------------------------------
    # Accounts pane (NEVER display Token or androidId)
    # ------------------------------------------------------------------

    def _set_accounts_status(self, message: str, *, is_error: bool = False) -> None:
        widget = self.query_one("#accounts-status", Static)
        widget.update(message)
        if is_error:
            widget.remove_class("summary-line")
            widget.add_class("error-line")
        else:
            widget.remove_class("error-line")
            widget.add_class("summary-line")

    def _refresh_accounts_ui(self) -> None:
        tbl = self.query_one("#accounts-table", DataTable)
        tbl.clear()
        active_email = self.config.config.selected_email.lower()

        select_options: list[tuple[str, str]] = []
        for cred in self.config.config.credentials:
            is_active = cred.email.lower() == active_email
            tbl.add_row(
                cred.email,
                "active" if is_active else "",
                "present" if cred.has_token() else "missing",
                _compact_service_label(cred.effective_service()),
                _short_timestamp(cred.last_used) if cred.last_used else "never",
                key=cred.email,
            )
            select_options.append((cred.email, cred.email))

        has_creds = bool(select_options)
        self.query_one("#btn-acct-activate", Button).disabled = not has_creds
        self.query_one("#btn-acct-remove", Button).disabled = not has_creds
        if not has_creds:
            self._set_accounts_status(
                "No accounts stored. Capture auth string: adb logcat | grep photos.native",
                is_error=False,
            )

        acct_select = self.query_one("#plan-account", Select)
        acct_select._allow_blank = not has_creds
        acct_select.set_options(select_options)
        if select_options:
            emails = [opt[1] for opt in select_options]
            if self._selected_account in emails:
                acct_select.value = self._selected_account
            elif self.config.config.selected_email in emails:
                self._selected_account = self.config.config.selected_email
                acct_select.value = self._selected_account
            else:
                self._selected_account = emails[0]
                acct_select.value = emails[0]
        else:
            self._selected_account = ""
            acct_select.value = Select.NULL

    def _selected_account_email(self) -> Optional[str]:
        tbl = self.query_one("#accounts-table", DataTable)
        creds = self.config.config.credentials
        if not creds or tbl.row_count == 0:
            return None
        idx = tbl.cursor_row
        if 0 <= idx < len(creds):
            return creds[idx].email
        return None

    @on(Button.Pressed, "#btn-acct-activate")
    def _on_acct_activate(self) -> None:
        tbl = self.query_one("#accounts-table", DataTable)
        prev_row = tbl.cursor_row
        email = self._selected_account_email()
        if not email:
            return
        if self.config.set_active(email):
            self._selected_account = email
            self._refresh_accounts_ui()
            if tbl.row_count > 0:
                tbl.move_cursor(row=min(max(0, prev_row), tbl.row_count - 1))
            self._rebuild_plan()
            self._set_accounts_status(f"Active account: {email}", is_error=False)
            self.notify(f"Active account: {email}")

    @on(Button.Pressed, "#btn-acct-remove")
    def _on_acct_remove(self) -> None:
        email = self._selected_account_email()
        if not email:
            return

        def _on_confirm(confirmed: Optional[bool]) -> None:
            if not confirmed:
                return
            if self.config.remove_credential(email):
                self._selected_account = self.config.config.selected_email
                self._refresh_accounts_ui()
                self._rebuild_plan()
                if self.config.config.credentials:
                    self._set_accounts_status(f"Removed account: {email}", is_error=False)
                self.notify(f"Removed account: {email}")

        self.push_screen(
            ConfirmActionModal(
                title="Remove Account",
                message=f"Remove stored credentials for '{email}'?\nYou will need to re-add the auth string to use this account again.",
                confirm_label="Remove",
                cancel_label="Cancel",
                confirm_id="btn-remove-acct-confirm",
                cancel_id="btn-remove-acct-cancel",
            ),
            callback=_on_confirm,
        )

    @on(Input.Changed, "#acct-auth-input")
    def _on_acct_input_changed(self, event: Input.Changed) -> None:
        raw = event.value.strip()
        preview = self.query_one("#acct-validation-preview", Static)
        if not raw:
            preview.update("")
            preview.remove_class("error-line", "ok-line")
            preview.add_class("summary-line")
            return
        try:
            params = validate_auth_string(raw)
        except AuthValidationError as e:
            msg = redact_secrets(str(e))
            preview.update(f"Invalid: {msg}")
            preview.remove_class("summary-line", "ok-line")
            preview.add_class("error-line")
            return
        email = params.get("Email", "").strip()
        svc = _compact_service_label(params.get("service", ""))
        preview.update(f"Valid: {email} ({svc} OK)")
        preview.remove_class("summary-line", "error-line")
        preview.add_class("ok-line")

    @on(Button.Pressed, "#btn-acct-add")
    def _on_acct_add(self) -> None:
        self._add_account_from_input()

    @on(Input.Submitted, "#acct-auth-input")
    def _on_acct_input_submitted(self) -> None:
        self._add_account_from_input()

    def _add_account_from_input(self) -> None:
        inp = self.query_one("#acct-auth-input", Input)
        raw = inp.value.strip()
        inp.value = ""
        if not raw:
            self._set_accounts_status(
                "Paste a photos.native auth string first (adb logcat | grep photos.native).",
                is_error=True,
            )
            return
        try:
            cred = self.config.add_credential(raw)
        except ValueError as e:
            msg = redact_secrets(str(e))
            self._set_accounts_status(f"Invalid auth string: {msg}", is_error=True)
            self.notify("Invalid auth string.", severity="error")
            return
        if not self.config.config.selected_email:
            self.config.set_active(cred.email)
        self._selected_account = self.config.config.selected_email or cred.email
        self._refresh_accounts_ui()
        self._rebuild_plan()
        self._set_accounts_status(f"Added account: {cred.email}", is_error=False)
        self.notify(f"Added account: {cred.email}")

    # ------------------------------------------------------------------
    # History pane
    # ------------------------------------------------------------------

    def _refresh_history_ui(self) -> None:
        self._history_entries = self.config.load_run_history()
        tbl = self.query_one("#history-table", DataTable)
        tbl.clear()
        for idx, entry in enumerate(self._history_entries):
            result_str = (
                f"{entry.get('uploaded', 0)}up/"
                f"{entry.get('skipped', 0)}sk/"
                f"{entry.get('failed', 0)}fl/"
                f"{entry.get('cancelled', 0)}cn/"
                f"{entry.get('deleted', 0)}dl"
            )
            roots = entry.get("roots") or []
            roots_str = ", ".join(str(r) for r in roots) if isinstance(roots, list) else str(roots)
            tbl.add_row(
                _short_timestamp(str(entry.get("timestamp", "-"))),
                str(entry.get("account_email", "-")),
                str(entry.get("status", "-")),
                result_str,
                _format_size(int(entry.get("total_bytes", 0))),
                roots_str or "-",
                key=str(idx),
            )
        detail = self.query_one("#history-detail", Static)
        if not self._history_entries:
            detail.update("No run history yet.")
        else:
            self._show_history_detail(self._history_entries[0])

    def _selected_history_entry(self) -> Optional[dict[str, Any]]:
        tbl = self.query_one("#history-table", DataTable)
        if not self._history_entries or tbl.row_count == 0:
            return None
        idx = tbl.cursor_row
        if 0 <= idx < len(self._history_entries):
            return self._history_entries[idx]
        return None

    def _show_history_detail(self, entry: dict[str, Any]) -> None:
        ts = _short_timestamp(str(entry.get("timestamp", "-")))
        elapsed = float(entry.get("elapsed_seconds", 0.0) or 0.0)
        deleted = int(entry.get("deleted", 0) or 0)
        failed_paths = entry.get("failed_paths") or []
        if failed_paths:
            names = [Path(str(p)).name for p in failed_paths[:3]]
            more = f" (+{len(failed_paths) - 3} more)" if len(failed_paths) > 3 else ""
            failed_summary = f"{len(failed_paths)} [{', '.join(names)}{more}]"
        else:
            failed_summary = "0"
        folder = entry.get("output_dir") or ((entry.get("roots") or [""])[0] if entry.get("roots") else "")
        self.query_one("#history-detail", Static).update(
            f"Run {ts} | Duration: {elapsed:.2f}s | Deleted: {deleted} | "
            f"Failed/Cancelled: {failed_summary} | Folder: {folder or '-'}"
        )

    @on(DataTable.RowHighlighted, "#history-table")
    def _on_history_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        if event.row_key is None:
            return
        try:
            idx = int(str(event.row_key.value))
        except ValueError:
            return
        if 0 <= idx < len(self._history_entries):
            self._show_history_detail(self._history_entries[idx])

    @on(Button.Pressed, "#btn-hist-retry")
    def _on_hist_retry(self) -> None:
        entry = self._selected_history_entry()
        if entry is None:
            self.notify("No history entry selected.", severity="warning")
            return
        failed_paths = [str(p) for p in (entry.get("failed_paths") or []) if p]
        if not failed_paths:
            self.notify("Selected history run has no failed or cancelled files.", severity="warning")
            return
        self._retry_paths(failed_paths)

    @on(Button.Pressed, "#btn-hist-refresh")
    def _on_hist_refresh(self) -> None:
        self._refresh_history_ui()

    @on(Button.Pressed, "#btn-hist-open")
    def _on_hist_open(self) -> None:
        entry = self._selected_history_entry()
        if entry is None:
            self.notify("No history entry selected.", severity="warning")
            return
        folder = entry.get("output_dir") or ""
        if not folder:
            roots = entry.get("roots") or []
            if roots:
                folder = str(roots[0])
        if not folder:
            self.notify("No folder recorded for this run.", severity="warning")
            return
        ok, msg = _open_folder(str(folder))
        self.notify(msg, severity="information" if ok else "warning")


def run_tui(
    *,
    config: Optional[ConfigManager] = None,
    paths: Sequence[str] = (),
    recursive: Optional[bool] = None,
    threads: Optional[int] = None,
    album: str = "",
    account: str = "",
    saver: Optional[bool] = None,
    quota: Optional[bool] = None,
    force: Optional[bool] = None,
    delete: Optional[bool] = None,
    proxy: Optional[str] = None,
) -> int:
    """Launch the interactive Textual TUI, verifying textual is installed."""
    try:
        import textual  # noqa: F401
    except ImportError:
        sys.stderr.write(
            "Textual is required for 'gpic tui'. Install it with: pip install 'gpic-desktop[tui]'\n"
        )
        sys.stderr.flush()
        return 2

    app = GpicTuiApp(
        config=config,
        initial_paths=paths,
        recursive=recursive,
        threads=threads,
        album=album,
        account=account,
        saver=saver,
        quota=quota,
        force=force,
        delete=delete,
        proxy=proxy,
    )
    result = app.run()
    return int(result) if isinstance(result, int) else 0
