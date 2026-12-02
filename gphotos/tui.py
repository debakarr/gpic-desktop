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

from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import (
    Button,
    Checkbox,
    DataTable,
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

from gphotos.api import GooglePhotosAPI
from gphotos.config import ConfigManager, Credential, redact_secrets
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


@dataclass
class _RunFileState:
    path: str
    name: str
    size_bytes: int
    status: str = "queued"
    bytes_uploaded: int = 0
    total_bytes: int = 0
    media_key: str = ""
    reason: str = ""
    delete_reason: str = ""
    error: str = ""
    error_code: str = ""
    attempt: int = 1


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
        width: 68;
        max-width: 95%;
        height: auto;
        max-height: 20;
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
                "tab         Switch pane (Queue / Plan / Run / Accounts / History)\n"
                "shift+tab   Move focus within current pane\n"
                "a           Focus Queue add-path input\n"
                "space       Start upload (Plan/Queue) or Cancel active run\n"
                "r           Retry failed/cancelled files into Queue\n"
                "?           Toggle this help screen\n"
                "q           Quit (cancels active run; never deletes on quit)",
                id="help-body",
            )
            yield Button("Close", id="btn-help-close", variant="primary", compact=True)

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
                yield Button("Confirm Delete", id="btn-del-confirm", variant="error", compact=True)
                yield Button("Keep Files", id="btn-del-keep", variant="primary", compact=True)
                yield Button("Cancel", id="btn-del-cancel", compact=True)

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


class GpicTuiApp(App[int]):
    """Interactive Textual UI backed strictly by gphotos.core and ConfigManager."""

    TITLE = "gpic"
    SUB_TITLE = "Google Photos Uploader"

    BINDINGS = [
        Binding("tab", "switch_pane", "Pane", priority=True),
        Binding("shift+tab", "focus_next", "Next Field", priority=True, show=False),
        Binding("a", "focus_add_path", "Add Path"),
        Binding("space", "toggle_start_cancel", "Start/Cancel"),
        Binding("r", "retry_failed", "Retry Failed"),
        Binding("question_mark", "show_help", "Help"),
        Binding("q", "quit_app", "Quit"),
    ]

    CSS = """
    Screen {
        layout: vertical;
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
        padding: 0;
    }
    DataTable {
        height: 1fr;
        min-height: 4;
    }
    #plan-scroll {
        height: 1fr;
    }
    #plan-preview-table {
        height: 1fr;
        min-height: 5;
    }
    #run-overall-progress {
        width: 100%;
        height: 1;
    }
    #run-log {
        height: 4;
        min-height: 3;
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
            cleaned = raw.strip()
            if cleaned and cleaned not in self._roots:
                self._roots.append(cleaned)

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
        self.scan_result: ScanResult = ScanResult(files=(), roots=(), issues=(), total_bytes=0)
        self.upload_plan: Optional[UploadPlan] = None
        self.last_run_result: Optional[RunResult] = None

        self._run_worker: Optional[Worker[Any]] = None
        self._cancel_token: Optional[CancelToken] = None
        self._is_running: bool = False
        self._run_start_mono: float = 0.0
        self._run_filter: str = "all"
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
                yield Static("No paths queued.", id="queue-summary", classes="summary-line")
                yield DataTable(id="queue-roots-table")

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
                    yield Static("", id="plan-summary", classes="summary-line")
                    yield Static("", id="plan-warnings", classes="warn-line")
                    yield DataTable(id="plan-preview-table")

            with TabPane("Run", id="tab-run"):
                with Horizontal(classes="row"):
                    yield Static("Status: Idle", id="run-status-header", classes="grow")
                    yield Button("Cancel", id="btn-run-cancel", variant="error", disabled=True, compact=True)
                yield ProgressBar(id="run-overall-progress", total=100, show_eta=False)
                with Horizontal(classes="row"):
                    yield Button("All", id="filter-all", variant="primary", compact=True)
                    yield Button("Active", id="filter-active", compact=True)
                    yield Button("Completed", id="filter-uploaded", compact=True)
                    yield Button("Skipped", id="filter-skipped", compact=True)
                    yield Button("Failed", id="filter-failed", compact=True)
                    yield Button("Copy Error", id="btn-run-copy-error", compact=True)
                yield DataTable(id="run-files-table")
                yield Static("", id="run-error-detail", classes="error-line")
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
                yield Static("", id="accounts-status", classes="summary-line")

            with TabPane("History", id="tab-history"):
                yield DataTable(id="history-table")
                with Horizontal(classes="row"):
                    yield Button("Retry Failed", id="btn-hist-retry", variant="primary", compact=True)
                    yield Button("Open Folder", id="btn-hist-open", compact=True)
                    yield Button("Refresh", id="btn-hist-refresh", compact=True)
                yield Static("", id="history-detail", classes="summary-line")
        yield Footer()

    def on_mount(self) -> None:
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

    def _switch_to_pane(self, pane_id: str) -> None:
        tabs = self.query_one("#main-tabs", TabbedContent)
        self.set_focus(None)
        tabs.active = pane_id

    def action_switch_pane(self) -> None:
        tabs = self.query_one("#main-tabs", TabbedContent)
        current = tabs.active or _PANE_IDS[0]
        idx = _PANE_IDS.index(current) if current in _PANE_IDS else 0
        self._switch_to_pane(_PANE_IDS[(idx + 1) % len(_PANE_IDS)])

    def action_focus_add_path(self) -> None:
        self._switch_to_pane("tab-queue")
        self.query_one("#queue-path-input", Input).focus()

    def action_show_help(self) -> None:
        if isinstance(self.screen, HelpModal):
            self.screen.dismiss(None)
            return
        self.push_screen(HelpModal())

    def action_toggle_start_cancel(self) -> None:
        if self._is_running:
            self.action_cancel_run()
        else:
            self.action_start_run()

    def action_quit_app(self) -> None:
        if self._is_running and self._cancel_token is not None:
            self._cancel_token.cancel()
        self.exit(0)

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

        self._roots = list(dict.fromkeys(failed_paths))
        self._switch_to_pane("tab-queue")
        self._rescan_queue()
        self.notify(f"Loaded {len(self._roots)} failed/cancelled file(s) into Queue.")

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

    def _add_path_from_input(self) -> None:
        inp = self.query_one("#queue-path-input", Input)
        raw = inp.value.strip().strip('"').strip("'")
        if not raw:
            return
        if raw not in self._roots:
            self._roots.append(raw)
        inp.value = ""
        self._rescan_queue()

    @on(Button.Pressed, "#btn-queue-add")
    def _on_queue_add(self) -> None:
        self._add_path_from_input()

    @on(Input.Submitted, "#queue-path-input")
    def _on_queue_input_submitted(self) -> None:
        self._add_path_from_input()

    @on(Button.Pressed, "#btn-queue-remove")
    def _on_queue_remove(self) -> None:
        tbl = self.query_one("#queue-roots-table", DataTable)
        if not self._roots or tbl.row_count == 0:
            return
        row_idx = tbl.cursor_row
        if 0 <= row_idx < len(self._roots):
            removed = self._roots.pop(row_idx)
            self._rescan_queue()
            self.notify(f"Removed {removed}")

    @on(Button.Pressed, "#btn-queue-clear")
    def _on_queue_clear(self) -> None:
        self._roots.clear()
        self._rescan_queue()

    @on(Button.Pressed, "#btn-queue-rescan")
    def _on_queue_rescan(self) -> None:
        self._ext_filter_raw = self.query_one("#queue-ext-input", Input).value
        self._rescan_queue()

    @on(Input.Submitted, "#queue-ext-input")
    def _on_queue_ext_submitted(self) -> None:
        self._ext_filter_raw = self.query_one("#queue-ext-input", Input).value
        self._rescan_queue()

    @on(Checkbox.Changed, "#chk-recursive")
    def _on_recursive_changed(self, event: Checkbox.Changed) -> None:
        self._recursive = bool(event.value)
        self._rescan_queue()

    def _rescan_queue(self) -> None:
        exts = self._parse_extensions()
        if self._roots:
            self.scan_result = core_scan(
                self._roots,
                recursive=self._recursive,
                extensions=exts,
            )
        else:
            self.scan_result = ScanResult(files=(), roots=(), issues=(), total_bytes=0)

        tbl = self.query_one("#queue-roots-table", DataTable)
        tbl.clear()
        for r in self.scan_result.roots:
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
            summary.update("No paths queued. Press 'a' to add a file or folder.")
        else:
            summary.update(
                f"Roots: {len(self.scan_result.roots)} | "
                f"Files: {len(self.scan_result.files)} | "
                f"Total: {_format_size(self.scan_result.total_bytes)} | "
                f"Issues: {len(self.scan_result.issues)}"
            )

        self._rebuild_plan()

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

        # Update summary & warnings
        acct_display = self.upload_plan.account_email or "(none)"
        thr_display = (
            f"{self.upload_plan.threads} (auto)"
            if self.upload_plan.options.threads <= 0
            else str(self.upload_plan.threads)
        )
        if self.upload_plan.album_mode == "auto":
            album_display = "AUTO (by folder)"
        elif self.upload_plan.album_mode == "single":
            album_display = self.upload_plan.album_name
        else:
            album_display = "none"

        self.query_one("#plan-summary", Static).update(
            f"Account: {acct_display} | Files: {self.upload_plan.total_files} "
            f"({_format_size(self.upload_plan.total_bytes)}) | "
            f"Threads: {thr_display} | Quality: {self.upload_plan.quality_label} | "
            f"Album: {album_display} | Delete: {self.upload_plan.delete_policy.value}"
        )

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
        if event.value is not Select.NULL and event.value:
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
        if not raw:
            self._thread_count = 0
        else:
            try:
                self._thread_count = max(0, min(32, int(raw)))
            except ValueError:
                return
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
        pbar.update(total=max(1, plan_to_run.total_files), progress=0)
        self.query_one("#run-error-detail", Static).update("")
        log_widget = self.query_one("#run-log", Log)
        log_widget.write_line(
            f"Starting upload of {plan_to_run.total_files} file(s) "
            f"({_format_size(plan_to_run.total_bytes)}) as {plan_to_run.account_email}"
        )
        self._rebuild_run_table()
        self._update_run_header()

        if self.config.get_credential(plan_to_run.account_email) is not None:
            self.config.mark_used(plan_to_run.account_email)

        cancel_token = self._cancel_token
        self._run_worker = self.run_worker(
            lambda: self._run_worker_fn(plan_to_run, cancel_token),
            name="gpic-upload-run",
            thread=True,
            exclusive=True,
        )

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
                state.attempt = event.attempt
                if event.message:
                    state.reason = redact_secrets(event.message, cred=cred)
                if prev_status != event.status:
                    log_widget.write_line(f"{state.name}: {event.status}")
                self._sync_run_row(state)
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
            state.bytes_uploaded = state.total_bytes if event.status in ("uploaded", "skipped") else state.bytes_uploaded
            state.media_key = event.media_key
            state.reason = redact_secrets(event.reason or event.error or event.status, cred=cred)
            state.delete_reason = redact_secrets(event.delete_reason, cred=cred)
            state.error = redact_secrets(event.error, cred=cred)
            state.error_code = event.error_code
            if state.error:
                self._last_error_text = f"{state.name}: {state.error}"
                self.query_one("#run-error-detail", Static).update(self._last_error_text)
            log_widget.write_line(
                f"{state.name}: {state.status}"
                + (f" [{state.media_key}]" if state.media_key else "")
                + (f" - {state.reason}" if state.reason else "")
            )
            self._sync_run_row(state)
            self._update_run_header()
            return

        if isinstance(event, CoreError):
            msg = redact_secrets(event.message, cred=cred)
            prefix = f"[{event.code}] {Path(event.path).name}: " if event.path else f"[{event.code}] "
            self._last_error_text = f"{prefix}{msg}"
            self.query_one("#run-error-detail", Static).update(self._last_error_text)
            log_widget.write_line(f"ERROR {self._last_error_text}")

    def _on_run_finished(self, run_result: RunResult, upload_plan: UploadPlan) -> None:
        self._is_running = False
        self.last_run_result = run_result
        cred = upload_plan.credential
        self.query_one("#btn-run-cancel", Button).disabled = True

        # Reconcile canonical FileResult objects from RunResult so UI matches core identically.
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
            if fr.status in ("uploaded", "skipped"):
                state.bytes_uploaded = state.total_bytes
            state.media_key = fr.media_key
            reason_parts = [redact_secrets(fr.reason, cred=cred)] if fr.reason else []
            if fr.delete_reason and fr.delete_reason not in reason_parts:
                reason_parts.append(redact_secrets(fr.delete_reason, cred=cred))
            state.reason = "; ".join(p for p in reason_parts if p) or fr.status
            state.delete_reason = redact_secrets(fr.delete_reason, cred=cred)
            state.error = redact_secrets(fr.error, cred=cred)
            state.error_code = fr.error_code
            if state.error and not self._last_error_text:
                self._last_error_text = f"{state.name}: {state.error}"

        self._rebuild_run_table()
        self._update_run_header(final_summary=run_result.summary, cancelled=run_result.cancelled)

        if self._last_error_text:
            self.query_one("#run-error-detail", Static).update(self._last_error_text)

        s = run_result.summary
        self.query_one("#run-log", Log).write_line(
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
        if self._run_filter == "all":
            return True
        if self._run_filter == "active":
            return state.status not in ("uploaded", "skipped", "failed", "cancelled")
        if self._run_filter == "uploaded":
            return state.status == "uploaded"
        if self._run_filter == "skipped":
            return state.status == "skipped"
        if self._run_filter == "failed":
            return state.status in ("failed", "cancelled")
        return True

    def _format_run_row(self, state: _RunFileState) -> tuple[str, str, str, str, str]:
        if state.status in ("uploaded", "skipped"):
            prog = _format_size(state.size_bytes)
        elif state.total_bytes > 0 and state.bytes_uploaded > 0:
            pct = min(100.0, (state.bytes_uploaded / state.total_bytes) * 100.0)
            prog = f"{pct:.0f}% ({_format_size(state.bytes_uploaded)}/{_format_size(state.total_bytes)})"
        else:
            prog = _format_size(state.size_bytes)
        return (
            state.name,
            state.status,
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
            self._rebuild_run_table()
            return
        if not should_show and row_exists:
            tbl.remove_row(state.path)
            return
        if should_show and row_exists:
            col_keys = list(tbl.columns.keys())
            for idx, val in enumerate(self._format_run_row(state)):
                tbl.update_cell(state.path, col_keys[idx], val)

    def _update_run_header(
        self,
        *,
        final_summary: Optional[BatchSummary] = None,
        cancelled: bool = False,
    ) -> None:
        total = len(self._run_order)
        done = sum(
            1
            for s in self._run_rows.values()
            if s.status in ("uploaded", "skipped", "failed", "cancelled")
        )
        total_bytes = sum(s.size_bytes for s in self._run_rows.values())
        done_bytes = sum(
            s.size_bytes if s.status in ("uploaded", "skipped") else min(s.bytes_uploaded, s.size_bytes)
            for s in self._run_rows.values()
        )
        elapsed = max(0.001, time.monotonic() - self._run_start_mono) if self._run_start_mono else 0.001
        speed = done_bytes / elapsed if self._is_running else 0.0
        remaining_bytes = max(0, total_bytes - done_bytes)
        eta = (remaining_bytes / speed) if speed > 0 else 0.0

        pbar = self.query_one("#run-overall-progress", ProgressBar)
        pbar.update(total=max(1, total), progress=done)

        if final_summary is not None:
            label = "Cancelled" if cancelled else ("Completed with errors" if final_summary.failed else "Completed")
            header_text = (
                f"{label}: {final_summary.uploaded} ok, {final_summary.skipped} skip, "
                f"{final_summary.failed} fail, {final_summary.cancelled} cancel | "
                f"{_format_size(final_summary.total_bytes)} | {final_summary.elapsed_seconds:.2f}s"
            )
        elif self._is_running:
            header_text = (
                f"Running {done}/{total} | "
                f"{_format_size(done_bytes)}/{_format_size(total_bytes)} | "
                f"{_format_size(int(speed))}/s | ETA {_format_eta(eta)}"
            )
        else:
            header_text = "Status: Idle"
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
        for btn_id, f_name in (
            ("#filter-all", "all"),
            ("#filter-active", "active"),
            ("#filter-uploaded", "uploaded"),
            ("#filter-skipped", "skipped"),
            ("#filter-failed", "failed"),
        ):
            self.query_one(btn_id, Button).variant = "primary" if f_name == name else "default"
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

    @on(DataTable.RowHighlighted, "#run-files-table")
    def _on_run_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        key = str(event.row_key.value) if event.row_key is not None else ""
        state = self._run_rows.get(key)
        if state is None:
            return
        detail = state.error or state.reason
        if detail:
            self.query_one("#run-error-detail", Static).update(f"{state.name}: {detail}")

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
                    detail = f"{state.name}: {state.error or state.reason}"
        if not detail:
            detail = self._last_error_text
        if not detail:
            self.notify("No error message to copy.", severity="warning")
            return
        self.copy_to_clipboard(detail)
        self.query_one("#run-error-detail", Static).update(f"Copied: {detail}")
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
                cred.effective_service() or "-",
                cred.last_used or "never",
                key=cred.email,
            )
            select_options.append((cred.email, cred.email))

        acct_select = self.query_one("#plan-account", Select)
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
        email = self._selected_account_email()
        if not email:
            return
        if self.config.set_active(email):
            self._selected_account = email
            self._refresh_accounts_ui()
            self._rebuild_plan()
            self.query_one("#accounts-status", Static).update(f"Active account: {email}")

    @on(Button.Pressed, "#btn-acct-remove")
    def _on_acct_remove(self) -> None:
        email = self._selected_account_email()
        if not email:
            return
        if self.config.remove_credential(email):
            self._selected_account = self.config.config.selected_email
            self._refresh_accounts_ui()
            self._rebuild_plan()
            self.query_one("#accounts-status", Static).update(f"Removed account: {email}")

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
            self.query_one("#accounts-status", Static).update("Paste a photos.native auth string first.")
            return
        try:
            cred = self.config.add_credential(raw)
        except ValueError as e:
            self.query_one("#accounts-status", Static).update(f"Invalid auth string: {redact_secrets(str(e))}")
            return
        if not self.config.config.selected_email:
            self.config.set_active(cred.email)
        self._selected_account = self.config.config.selected_email or cred.email
        self._refresh_accounts_ui()
        self._rebuild_plan()
        self.query_one("#accounts-status", Static).update(f"Added account: {cred.email}")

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
                f"{entry.get('failed', 0)}fl"
            )
            roots = entry.get("roots") or []
            roots_str = ", ".join(str(r) for r in roots) if isinstance(roots, list) else str(roots)
            tbl.add_row(
                str(entry.get("timestamp", "-")),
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
        failed_paths = entry.get("failed_paths") or []
        folder = entry.get("output_dir") or ((entry.get("roots") or [""])[0] if entry.get("roots") else "")
        self.query_one("#history-detail", Static).update(
            f"Run {entry.get('timestamp', '-')} | Failed/Cancelled: {len(failed_paths)} | "
            f"Folder: {folder or '-'}"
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
        self.action_retry_failed()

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
        self.query_one("#history-detail", Static).update(msg)
        if not ok:
            self.notify(msg, severity="warning")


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
