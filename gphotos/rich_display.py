"""Rich-powered upload progress display with speed, ETA, and per-file bars."""

from __future__ import annotations

import os
import re
import sys
from typing import Any, Optional

from rich.console import Console, Group, RenderableType
from rich.live import Live
from rich.progress import (
    BarColumn,
    Progress,
    TaskID,
    TextColumn,
    TimeRemainingColumn,
    TransferSpeedColumn,
)
from rich.text import Text

from gphotos.progress import FileProgress, ProgressTracker

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


def _format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024:
            return f"{value:.1f}{unit}"
        value /= 1024
    return f"{value:.1f}TB"


def _stdout_is_tty() -> bool:
    try:
        return sys.stdout.isatty()
    except Exception:
        return False


class RichUploadDisplay:
    """Live-updating rich terminal display (or plain line updates on non-TTY/--no-color)."""

    def __init__(
        self,
        tracker: ProgressTracker,
        total_files: int,
        total_bytes: int,
        console: Optional[Console] = None,
        *,
        no_color: bool = False,
        use_live: Optional[bool] = None,
        quiet: bool = False,
        err: Optional[bool] = None,
    ):
        self._tracker = tracker
        self._total_files = total_files
        self._total_bytes = total_bytes
        self._console = console
        self._quiet = quiet
        self._err = bool(err if err is not None else (console.stderr if console is not None else False))
        self._task_id: Optional[TaskID] = None
        self._file_tasks: dict[str, TaskID] = {}
        self._live: Optional[Live] = None
        self._last_line_state: dict[str, tuple[str, int]] = {}
        self._terminal_emitted: set[str] = set()

        env_no_color = bool(os.environ.get("NO_COLOR"))
        stdout_tty = _stdout_is_tty()
        if quiet:
            self._use_live = False
        elif use_live is not None:
            self._use_live = bool(use_live)
        else:
            console_tty = True if console is None else bool(console.is_terminal)
            self._use_live = stdout_tty and console_tty and not no_color and not env_no_color

        # Overall progress bar
        self._overall = Progress(
            TextColumn("{task.description}"),
            BarColumn(bar_width=None),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            TextColumn(" "),
            TransferSpeedColumn(),
            TextColumn(" "),
            TimeRemainingColumn(),
        )

        # Per-file progress bar
        self._files = Progress(
            TextColumn("  {task.fields[name]:<40.40s}"),
            BarColumn(bar_width=None),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            TextColumn(" "),
            TransferSpeedColumn(),
            TextColumn(" "),
            TimeRemainingColumn(),
            TextColumn("{task.fields[status]}"),
        )

        # Summary line
        self._summary = Text("")

    def _write_plain_line(self, message: str) -> None:
        if self._quiet:
            return
        clean = _ANSI_RE.sub("", message)
        stream = None
        if self._console is not None and getattr(self._console, "file", None) is not None:
            stream = self._console.file
        if stream is None:
            stream = sys.stderr if self._err else sys.stdout
        stream.write(clean + "\n")
        stream.flush()

    def __enter__(self):
        if self._quiet:
            return self

        if not self._use_live:
            self._write_plain_line(
                f"Uploading {self._total_files} files ({_format_size(self._total_bytes)})"
            )
            return self

        self._task_id = self._overall.add_task(
            "Files",
            total=self._total_files,
            completed=0,
        )

        self._live = Live(
            self._build_renderable(),
            refresh_per_second=8,
            transient=False,
            console=self._console,
        )
        self._live.__enter__()
        return self

    def __exit__(self, *args):
        if self._live:
            self._live.__exit__(*args)
            self._live = None

    def _build_renderable(self) -> RenderableType:
        done = self._tracker.done_count
        completed = self._tracker.completed
        failed = self._tracker.failed
        skipped = self._tracker.skipped
        remaining = self._total_files - done

        # Update overall task
        if self._task_id is not None:
            self._overall.update(self._task_id, completed=done)

        # Build summary
        parts = []
        if completed:
            parts.append(f"[green]{completed} ok[/green]")
        if failed:
            parts.append(f"[red]{failed} failed[/red]")
        if skipped:
            parts.append(f"[yellow]{skipped} skipped[/yellow]")
        if remaining:
            parts.append(f"{remaining} remaining")
        summary_text = "  |  ".join(parts) if parts else ""

        return Group(
            Text(f"Uploading {self._total_files} files ({_format_size(self._total_bytes)})"),
            self._overall,
            Text.from_markup(summary_text) if summary_text else Text(""),
            Text(""),
            self._files,
        )

    def _plain_status_line(self, fp: FileProgress) -> None:
        key = getattr(fp, "file_path", "") or fp.file_name
        state = (fp.status, fp.attempt)
        if self._last_line_state.get(key) == state:
            return
        self._last_line_state[key] = state

        if fp.status in ("completed", "error", "skipped", "cancelled"):
            self._terminal_emitted.add(key)

        if fp.status == "completed":
            desc = "uploaded"
        elif fp.status == "error":
            desc = f"failed ({fp.message})" if fp.message else "failed"
        elif fp.status == "resuming" and fp.resumed_percentage > 0:
            desc = f"resuming from {fp.resumed_percentage:.1f}%"
        elif fp.attempt > 1:
            desc = f"{fp.status} (retry {fp.attempt})"
        else:
            desc = fp.status

        done = self._tracker.done_count
        self._write_plain_line(f"[{done}/{self._total_files}] {fp.file_name}: {desc}")

    def note_result(self, result: Any) -> None:
        """Emit a terminal plain-line update for a FileResult if not already logged."""
        if self._quiet or self._use_live:
            return
        path = getattr(result, "path", "") or ""
        name = path.split("/")[-1].split("\\")[-1] if path else ""
        if path in self._terminal_emitted or name in self._terminal_emitted:
            return
        self._terminal_emitted.add(path or name)
        status = getattr(result, "status", "unknown")
        media_key = getattr(result, "media_key", "")
        error = getattr(result, "error", "")
        detail = ""
        if status in ("uploaded", "skipped") and media_key:
            detail = f" ({media_key})"
        elif status == "failed" and error:
            detail = f" ({error})"
        done = self._tracker.done_count
        self._write_plain_line(f"[{done}/{self._total_files}] {name}: {status}{detail}")

    def update_file(self, fp: FileProgress):
        """Update or create a per-file progress bar (or emit plain line update)."""
        if self._quiet:
            return

        if not self._use_live:
            self._plain_status_line(fp)
            return

        task_id = self._file_tasks.get(fp.file_name)

        if fp.status in ("completed", "error", "skipped", "cancelled"):
            if task_id is not None:
                try:
                    self._files.remove_task(task_id)
                except Exception:
                    pass
                self._file_tasks.pop(fp.file_name, None)
            return

        total = fp.total_bytes
        completed = fp.bytes_uploaded

        status = fp.status.capitalize()
        if fp.attempt > 1:
            status += f" [retry {fp.attempt}]"
        elif fp.status == "resuming" and fp.resumed_percentage > 0:
            status = f"[blue]Resuming from {fp.resumed_percentage:.1f}%[/blue]"

        if task_id is None:
            task_id = self._files.add_task(
                "",
                name=fp.file_name,
                total=total,
                completed=completed,
                status=status,
            )
            self._file_tasks[fp.file_name] = task_id
        else:
            self._files.update(
                task_id,
                total=total,
                completed=completed,
                status=status,
            )

        if self._live:
            self._live.update(self._build_renderable())
