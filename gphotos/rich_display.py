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
        self._file_sizes: dict[str, int] = {
            path: max(0, getattr(fp, "total_bytes", 0) or 0)
            for path, fp in getattr(tracker, "files", {}).items()
        }
        self._file_resumed: dict[str, int] = {}
        self._file_transferred: dict[str, int] = {}
        self._skipped_keys: set[str] = set()

        env_no_color = bool(os.environ.get("NO_COLOR"))
        stdout_tty = _stdout_is_tty()
        if quiet:
            self._use_live = False
        elif use_live is not None:
            self._use_live = bool(use_live)
        else:
            console_tty = True if console is None else bool(console.is_terminal)
            self._use_live = stdout_tty and console_tty and not no_color and not env_no_color

        console_width = getattr(console, "width", 80) if console is not None else 80
        if not isinstance(console_width, int) or console_width <= 0:
            console_width = 80
        self._name_width = max(14, min(40, console_width - 58))

        # Overall progress bar (tracks newly transferred bytes, shows N/M files in description)
        self._overall = Progress(
            TextColumn("{task.description}", markup=False),
            BarColumn(bar_width=None),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            TextColumn(" "),
            TransferSpeedColumn(),
            TextColumn(" "),
            TimeRemainingColumn(),
        )

        # Per-file progress bar
        name_col_fmt = f"  {{task.fields[name]:<{self._name_width}.{self._name_width}s}}"
        self._files = Progress(
            TextColumn(name_col_fmt, markup=False),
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

    def _overall_byte_progress(self) -> tuple[int, int]:
        skipped_bytes = sum(self._file_sizes.get(k, 0) for k in self._skipped_keys)
        resumed_bytes = sum(
            self._file_resumed.get(k, 0)
            for k in self._file_resumed
            if k not in self._skipped_keys
        )
        effective_total = max(0, self._total_bytes - skipped_bytes - resumed_bytes)
        transferred = sum(
            v for k, v in self._file_transferred.items() if k not in self._skipped_keys
        )
        if effective_total <= 0:
            if (
                self._total_files > 0
                and self._tracker.done_count >= self._total_files
                and self._tracker.failed == 0
            ):
                return (1, 1)
            return (0, max(self._total_bytes, 1))
        return (min(transferred, effective_total), effective_total)

    def _record_file_progress(self, key: str, fp: FileProgress) -> None:
        total = max(0, int(getattr(fp, "total_bytes", 0) or 0))
        if total > 0:
            self._file_sizes[key] = total
        else:
            total = self._file_sizes.get(key, 0)

        if fp.status == "skipped":
            self._skipped_keys.add(key)
            self._file_resumed[key] = 0
            self._file_transferred[key] = 0
            return

        if fp.status in ("uploading", "resuming", "committing", "completed"):
            raw_resumed = max(0, int(getattr(fp, "resume_offset", 0) or 0))
            if total > 0:
                raw_resumed = min(raw_resumed, total)
            resumed = max(self._file_resumed.get(key, 0), raw_resumed)
            self._file_resumed[key] = resumed

            bytes_up = max(0, int(getattr(fp, "bytes_uploaded", 0) or 0))
            newly = max(0, bytes_up - resumed)
            if fp.status == "completed" and total > 0:
                newly = max(newly, max(0, total - resumed))
            if total > 0:
                newly = min(newly, max(0, total - resumed))
            self._file_transferred[key] = max(self._file_transferred.get(key, 0), newly)

    def _record_file_result(self, path: str, name: str, result: Any) -> None:
        if path and (
            path in self._file_sizes
            or path in self._file_transferred
            or path in self._file_resumed
            or path in self._file_tasks
        ):
            key = path
        elif name and name in self._file_sizes:
            key = name
        else:
            key = path or name

        size = self._file_sizes.get(key, 0)
        if size <= 0 and path and path in getattr(self._tracker, "files", {}):
            size = max(0, int(getattr(self._tracker.files[path], "total_bytes", 0) or 0))
        if size <= 0:
            size = max(0, int(getattr(result, "size_bytes", 0) or 0))
        if size > 0:
            self._file_sizes[key] = size

        status = getattr(result, "status", "unknown")
        if status == "skipped":
            self._skipped_keys.add(key)
            self._file_resumed[key] = 0
            self._file_transferred[key] = 0
        elif status == "uploaded":
            resumed = self._file_resumed.get(key, 0)
            if size > 0:
                self._file_transferred[key] = max(
                    self._file_transferred.get(key, 0),
                    max(0, size - resumed),
                )

    def __enter__(self):
        if self._quiet:
            return self

        if not self._use_live:
            self._write_plain_line(
                f"Uploading {self._total_files} files ({_format_size(self._total_bytes)})"
            )
            return self

        self._task_id = self._overall.add_task(
            f"0/{self._total_files} files",
            total=max(self._total_bytes, 1),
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
            try:
                self._live.update(self._build_renderable(), refresh=True)
            except Exception:
                pass
            self._live.__exit__(*args)
            self._live = None

    def _build_renderable(self) -> RenderableType:
        done = self._tracker.done_count
        completed = self._tracker.completed
        failed = self._tracker.failed
        skipped = self._tracker.skipped
        remaining = max(0, self._total_files - done)

        completed_bytes, effective_total_bytes = self._overall_byte_progress()

        # Update overall task
        if self._task_id is not None:
            self._overall.update(
                self._task_id,
                description=f"{done}/{self._total_files} files",
                total=effective_total_bytes,
                completed=completed_bytes,
            )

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
        """Update overall progress for a FileResult (or emit a plain-line update)."""
        if self._quiet:
            return
        path = getattr(result, "path", "") or ""
        name = path.split("/")[-1].split("\\")[-1] if path else ""
        self._record_file_result(path, name, result)

        if self._use_live:
            if self._live:
                self._live.update(self._build_renderable())
            return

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

        key = getattr(fp, "file_path", "") or fp.file_name
        self._record_file_progress(key, fp)

        if not self._use_live:
            self._plain_status_line(fp)
            return

        task_id = self._file_tasks.get(key)

        if fp.status in ("completed", "error", "skipped", "cancelled"):
            if task_id is not None:
                try:
                    self._files.remove_task(task_id)
                except Exception:
                    pass
                self._file_tasks.pop(key, None)
            if self._live:
                self._live.update(self._build_renderable())
            return

        total = fp.total_bytes
        completed = fp.bytes_uploaded

        status = fp.status.capitalize()
        if fp.attempt > 1:
            status += f" \\[retry {fp.attempt}]"
        elif fp.status == "resuming" and fp.resumed_percentage > 0:
            status = f"[blue]Resuming from {fp.resumed_percentage:.1f}%[/blue]"
        elif fp.status == "staging":
            status = "[cyan]Staging[/cyan]"

        if task_id is None:
            task_id = self._files.add_task(
                "",
                name=fp.file_name,
                total=total,
                completed=completed,
                status=status,
            )
            self._file_tasks[key] = task_id
        else:
            if fp.status == "resuming" and getattr(fp, "resume_offset", 0) > 0:
                task_obj = next(
                    (t for t in self._files.tasks if t.id == task_id),
                    None,
                )
                if task_obj is not None and (task_obj.completed or 0) == 0:
                    self._files.reset(
                        task_id,
                        start=True,
                        total=total,
                        completed=completed,
                    )
            self._files.update(
                task_id,
                total=total,
                completed=completed,
                status=status,
            )

        if self._live:
            self._live.update(self._build_renderable())
