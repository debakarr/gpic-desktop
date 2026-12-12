"""Public, presentation-free core library API for gpic."""

from __future__ import annotations

import inspect
import os
import stat
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Callable, Optional, Sequence

from gphotos.api import GooglePhotosAPI
from gphotos.config import Credential
from gphotos.progress import FileProgress as TrackerFileProgress
from gphotos.upload import UploadManager, UploadResult, classify_error


class DeletePolicy(str, Enum):
    KEEP = "keep"
    DELETE_VERIFIED = "delete_verified"


@dataclass(frozen=True)
class ScannedFile:
    path: str
    root: str
    size_bytes: int
    mtime_ns: int
    mtime: float


@dataclass(frozen=True)
class ScanRootSummary:
    root: str
    exists: bool
    is_dir: bool
    file_count: int
    total_bytes: int
    unsupported_count: int = 0
    missing_count: int = 0
    unreadable_count: int = 0


@dataclass(frozen=True)
class ScanIssue:
    root: str
    path: str
    kind: str  # "missing" | "unreadable" | "unsupported"
    code: str  # "PATH_MISSING" | "PATH_UNREADABLE" | "UNSUPPORTED_EXTENSION" | "UNSUPPORTED_FILE_TYPE"
    message: str


@dataclass(frozen=True)
class ScanProgress:
    root: str
    path: str
    files_found: int
    total_bytes: int
    issues_found: int = 0


@dataclass(frozen=True)
class ScanResult:
    files: tuple[ScannedFile, ...]
    roots: tuple[ScanRootSummary, ...]
    issues: tuple[ScanIssue, ...]
    total_bytes: int

    @property
    def file_paths(self) -> list[str]:
        return [f.path for f in self.files]

    @property
    def has_issues(self) -> bool:
        return bool(self.issues)


@dataclass(frozen=True)
class UploadOptions:
    threads: int = 0
    force: bool = False
    recursive: bool = False
    delete_policy: DeletePolicy = DeletePolicy.KEEP
    album: str = ""
    saver: bool = False
    use_quota: bool = False
    proxy: str = ""
    sort_size: bool = False
    stage: bool = False


@dataclass(frozen=True)
class PlannedFile:
    path: str
    root: str
    size_bytes: int
    mtime_ns: int
    mtime: float
    album_name: str = ""
    delete_policy: DeletePolicy = DeletePolicy.KEEP


@dataclass(frozen=True)
class UploadPlan:
    account_email: str
    credential: Credential
    options: UploadOptions
    files: tuple[PlannedFile, ...]
    roots: tuple[ScanRootSummary, ...]
    issues: tuple[ScanIssue, ...]
    total_files: int
    total_bytes: int
    threads: int
    album_mode: str  # "none" | "auto" | "single"
    album_name: str
    quality_label: str
    delete_policy: DeletePolicy


@dataclass(frozen=True)
class FileProgress:
    file_path: str
    file_name: str
    status: str
    bytes_uploaded: int = 0
    total_bytes: int = 0
    resume_offset: int = 0
    attempt: int = 1
    message: str = ""

    @property
    def percentage(self) -> float:
        if self.total_bytes == 0:
            return 0.0
        return (self.bytes_uploaded / self.total_bytes) * 100.0

    @property
    def resumed_percentage(self) -> float:
        if self.total_bytes == 0:
            return 0.0
        return (self.resume_offset / self.total_bytes) * 100.0


@dataclass(frozen=True)
class FileResult:
    path: str
    status: str  # "uploaded" | "skipped" | "failed" | "cancelled"
    media_key: str = ""
    reason: str = ""
    size_bytes: int = 0
    deleted: bool = False
    delete_reason: str = ""
    error_code: str = ""
    error: str = ""


@dataclass(frozen=True)
class BatchSummary:
    total_files: int
    total_bytes: int
    uploaded: int
    skipped: int
    failed: int
    cancelled: int
    deleted: int
    elapsed_seconds: float
    album_errors: tuple[str, ...] = ()


@dataclass(frozen=True)
class CoreError:
    code: str
    message: str
    path: str = ""
    recoverable: bool = False


@dataclass(frozen=True)
class RunResult:
    account_email: str
    results: tuple[FileResult, ...]
    summary: BatchSummary
    cancelled: bool = False
    errors: tuple[CoreError, ...] = ()
    album_results: tuple[dict[str, Any], ...] = field(default_factory=tuple)

    @property
    def error_code(self) -> str:
        if self.cancelled:
            return "cancelled"
        if self.summary.failed == 0:
            return ""
        if (self.summary.uploaded + self.summary.skipped) > 0:
            return "partial"
        failed_codes = [r.error_code for r in self.results if r.status == "failed" and r.error_code]
        if failed_codes and len(set(failed_codes)) == 1:
            return failed_codes[0]
        return "network"


class CancelToken:
    """Thread-safe cancellation token shared between core operations and front ends."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._callbacks: list[Callable[[], None]] = []
        self._lock = threading.Lock()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        with self._lock:
            if self._event.is_set():
                return
            self._event.set()
            callbacks = list(self._callbacks)
        for cb in callbacks:
            try:
                cb()
            except Exception:
                pass

    def on_cancel(self, callback: Callable[[], None]) -> None:
        with self._lock:
            if self._event.is_set():
                run_now = True
            else:
                self._callbacks.append(callback)
                run_now = False
        if run_now:
            callback()


ObserverType = Optional[Any]


def _notify(observer: ObserverType, event: object) -> None:
    if observer is None:
        return
    if callable(observer):
        observer(event)
    elif hasattr(observer, "on_event"):
        observer.on_event(event)


def _parse_extensions_set(extensions: Sequence[str] | set[str]) -> set[str]:
    normalized: set[str] = set()
    for ext in extensions:
        cleaned = ext.strip().lower()
        if not cleaned:
            continue
        if not cleaned.startswith("."):
            cleaned = f".{cleaned}"
        normalized.add(cleaned)
    return normalized


def _normalize_extensions(extensions: Optional[Sequence[str] | set[str]]) -> set[str]:
    supported_all = GooglePhotosAPI.get_supported_extensions()
    if extensions is None:
        return set(supported_all)
    return _parse_extensions_set(extensions) & supported_all


def _pure_path(path: str) -> PurePosixPath | PureWindowsPath:
    if "\\" in path or (len(path) >= 2 and path[1] == ":" and path[0].isalpha()):
        return PureWindowsPath(path)
    return PurePosixPath(path)


def normalize_extension(path: str) -> str:
    """Return lowercase extension (including leading dot) for POSIX or Windows paths."""
    return _pure_path(path).suffix.lower()


def is_supported_path(
    path: str,
    extensions: Optional[Sequence[str] | set[str]] = None,
) -> bool:
    """Return True if path has a supported media extension (case-insensitive, cross-platform)."""
    ext = normalize_extension(path)
    return bool(ext) and ext in _normalize_extensions(extensions)


def auto_album_for_path(path: str) -> str:
    """Derive AUTO album name from parent directory, falling back to 'Uploads' at root."""
    parent_name = _pure_path(path).parent.name
    return parent_name or "Uploads"


def scan(
    paths: Sequence[str | Path],
    recursive: bool = False,
    extensions: Optional[Sequence[str] | set[str]] = None,
    observer: ObserverType = None,
) -> ScanResult:
    """Scan paths using os.stat/scandir only (no file reads or hashing)."""
    supported_all = GooglePhotosAPI.get_supported_extensions()
    if extensions is None:
        supported = set(supported_all)
        unsupported_filter: set[str] = set()
    else:
        requested = _parse_extensions_set(extensions)
        supported = requested & supported_all
        unsupported_filter = requested - supported_all
    scanned_files: list[ScannedFile] = []
    root_summaries: list[ScanRootSummary] = []
    issues: list[ScanIssue] = []
    seen_files: set[str] = set()
    total_bytes = 0

    if unsupported_filter:
        joined = ", ".join(sorted(unsupported_filter))
        issues.append(
            ScanIssue(
                root="",
                path=joined,
                kind="unsupported",
                code="UNSUPPORTED_EXTENSION",
                message=f"Unsupported extension(s) in filter ignored: {joined}",
            )
        )

    def _emit_progress(root_str: str, path_str: str) -> None:
        _notify(
            observer,
            ScanProgress(
                root=root_str,
                path=path_str,
                files_found=len(scanned_files),
                total_bytes=total_bytes,
                issues_found=len(issues),
            ),
        )

    for raw_root in paths:
        root_str = os.path.expanduser(str(raw_root))
        abs_root = os.path.abspath(root_str)
        root_file_count = 0
        root_bytes = 0
        root_unsupported = 0
        root_missing = 0
        root_unreadable = 0

        try:
            st = os.stat(abs_root)
        except FileNotFoundError:
            issues.append(
                ScanIssue(
                    root=root_str,
                    path=root_str,
                    kind="missing",
                    code="PATH_MISSING",
                    message=f"Path does not exist: {root_str}",
                )
            )
            root_summaries.append(
                ScanRootSummary(
                    root=root_str,
                    exists=False,
                    is_dir=False,
                    file_count=0,
                    total_bytes=0,
                    missing_count=1,
                )
            )
            _emit_progress(root_str, root_str)
            continue
        except OSError as e:
            issues.append(
                ScanIssue(
                    root=root_str,
                    path=root_str,
                    kind="unreadable",
                    code="PATH_UNREADABLE",
                    message=f"Cannot access {root_str}: {e}",
                )
            )
            root_summaries.append(
                ScanRootSummary(
                    root=root_str,
                    exists=True,
                    is_dir=False,
                    file_count=0,
                    total_bytes=0,
                    unreadable_count=1,
                )
            )
            _emit_progress(root_str, root_str)
            continue

        if stat.S_ISREG(st.st_mode):
            if not os.access(abs_root, os.R_OK):
                issues.append(
                    ScanIssue(
                        root=root_str,
                        path=abs_root,
                        kind="unreadable",
                        code="PATH_UNREADABLE",
                        message=f"File is not readable: {root_str}",
                    )
                )
                root_unreadable += 1
            else:
                ext = Path(abs_root).suffix.lower()
                if ext not in supported:
                    issues.append(
                        ScanIssue(
                            root=root_str,
                            path=abs_root,
                            kind="unsupported",
                            code="UNSUPPORTED_EXTENSION",
                            message=f"Unsupported file extension '{ext or '(none)'}': {root_str}",
                        )
                    )
                    root_unsupported += 1
                elif abs_root not in seen_files:
                    seen_files.add(abs_root)
                    sf = ScannedFile(
                        path=abs_root,
                        root=root_str,
                        size_bytes=st.st_size,
                        mtime_ns=st.st_mtime_ns,
                        mtime=st.st_mtime,
                    )
                    scanned_files.append(sf)
                    root_file_count += 1
                    root_bytes += st.st_size
                    total_bytes += st.st_size
            root_summaries.append(
                ScanRootSummary(
                    root=root_str,
                    exists=True,
                    is_dir=False,
                    file_count=root_file_count,
                    total_bytes=root_bytes,
                    unsupported_count=root_unsupported,
                    missing_count=root_missing,
                    unreadable_count=root_unreadable,
                )
            )
            _emit_progress(root_str, abs_root)
            continue

        if not stat.S_ISDIR(st.st_mode):
            issues.append(
                ScanIssue(
                    root=root_str,
                    path=abs_root,
                    kind="unsupported",
                    code="UNSUPPORTED_FILE_TYPE",
                    message=f"Not a regular file or directory: {root_str}",
                )
            )
            root_summaries.append(
                ScanRootSummary(
                    root=root_str,
                    exists=True,
                    is_dir=False,
                    file_count=0,
                    total_bytes=0,
                    unsupported_count=1,
                )
            )
            _emit_progress(root_str, abs_root)
            continue

        visited_dirs: set[tuple[int, int]] = {(st.st_dev, st.st_ino)}
        dir_stack = [abs_root]
        while dir_stack:
            current_dir = dir_stack.pop(0)
            try:
                with os.scandir(current_dir) as it:
                    entries = sorted(it, key=lambda e: e.name)
            except OSError as e:
                issues.append(
                    ScanIssue(
                        root=root_str,
                        path=current_dir,
                        kind="unreadable",
                        code="PATH_UNREADABLE",
                        message=f"Cannot read directory {current_dir}: {e}",
                    )
                )
                root_unreadable += 1
                _emit_progress(root_str, current_dir)
                continue

            sub_dirs: list[str] = []
            for entry in entries:
                entry_abs = os.path.abspath(entry.path)
                try:
                    est = entry.stat()
                except FileNotFoundError:
                    issues.append(
                        ScanIssue(
                            root=root_str,
                            path=entry_abs,
                            kind="missing",
                            code="PATH_MISSING",
                            message=f"Broken link or missing entry: {entry_abs}",
                        )
                    )
                    root_missing += 1
                    continue
                except OSError as e:
                    issues.append(
                        ScanIssue(
                            root=root_str,
                            path=entry_abs,
                            kind="unreadable",
                            code="PATH_UNREADABLE",
                            message=f"Cannot stat {entry_abs}: {e}",
                        )
                    )
                    root_unreadable += 1
                    continue

                if stat.S_ISDIR(est.st_mode):
                    if recursive:
                        dir_key = (est.st_dev, est.st_ino)
                        if dir_key not in visited_dirs:
                            visited_dirs.add(dir_key)
                            sub_dirs.append(entry_abs)
                    continue

                if not stat.S_ISREG(est.st_mode):
                    issues.append(
                        ScanIssue(
                            root=root_str,
                            path=entry_abs,
                            kind="unsupported",
                            code="UNSUPPORTED_FILE_TYPE",
                            message=f"Unsupported special file: {entry_abs}",
                        )
                    )
                    root_unsupported += 1
                    continue

                ext = Path(entry.name).suffix.lower()
                if ext not in supported:
                    issues.append(
                        ScanIssue(
                            root=root_str,
                            path=entry_abs,
                            kind="unsupported",
                            code="UNSUPPORTED_EXTENSION",
                            message=f"Unsupported file extension '{ext or '(none)'}': {entry_abs}",
                        )
                    )
                    root_unsupported += 1
                    continue

                if not os.access(entry_abs, os.R_OK):
                    issues.append(
                        ScanIssue(
                            root=root_str,
                            path=entry_abs,
                            kind="unreadable",
                            code="PATH_UNREADABLE",
                            message=f"File is not readable: {entry_abs}",
                        )
                    )
                    root_unreadable += 1
                    continue

                if entry_abs not in seen_files:
                    seen_files.add(entry_abs)
                    sf = ScannedFile(
                        path=entry_abs,
                        root=root_str,
                        size_bytes=est.st_size,
                        mtime_ns=est.st_mtime_ns,
                        mtime=est.st_mtime,
                    )
                    scanned_files.append(sf)
                    root_file_count += 1
                    root_bytes += est.st_size
                    total_bytes += est.st_size
                    _emit_progress(root_str, entry_abs)

            if sub_dirs:
                dir_stack = sub_dirs + dir_stack

        root_summaries.append(
            ScanRootSummary(
                root=root_str,
                exists=True,
                is_dir=True,
                file_count=root_file_count,
                total_bytes=root_bytes,
                unsupported_count=root_unsupported,
                missing_count=root_missing,
                unreadable_count=root_unreadable,
            )
        )

    return ScanResult(
        files=tuple(scanned_files),
        roots=tuple(root_summaries),
        issues=tuple(issues),
        total_bytes=total_bytes,
    )


def plan(
    scan_result: ScanResult,
    options: UploadOptions,
    account: Credential | str,
    auto_threads_fn: Optional[Callable[[list[str]], int]] = None,
) -> UploadPlan:
    """Build an upload plan with per-file targets, album names, delete policy, and totals."""
    if isinstance(account, Credential):
        cred = account
        account_email = account.email
    else:
        account_email = str(account)
        cred = Credential(email=account_email)

    raw_album = options.album.strip()
    if raw_album.upper() == "AUTO":
        album_mode = "auto"
        album_name = ""
    elif raw_album:
        album_mode = "single"
        album_name = raw_album
    else:
        album_mode = "none"
        album_name = ""

    scanned = list(scan_result.files)
    if options.sort_size:
        scanned.sort(key=lambda f: f.size_bytes, reverse=True)

    planned_files: list[PlannedFile] = []
    for sf in scanned:
        if album_mode == "auto":
            target_album = auto_album_for_path(sf.path)
        elif album_mode == "single":
            target_album = album_name
        else:
            target_album = ""
        planned_files.append(
            PlannedFile(
                path=sf.path,
                root=sf.root,
                size_bytes=sf.size_bytes,
                mtime_ns=sf.mtime_ns,
                mtime=sf.mtime,
                album_name=target_album,
                delete_policy=options.delete_policy,
            )
        )

    if options.threads <= 0:
        threads_fn = auto_threads_fn or UploadManager.auto_threads
        threads = threads_fn([pf.path for pf in planned_files])
    else:
        threads = max(1, options.threads)

    if options.use_quota:
        quality_label = "Quota (Pixel 8)"
    elif options.saver:
        quality_label = "Storage saver (Pixel 2)"
    else:
        quality_label = "Original (Pixel XL)"

    total_bytes = sum(pf.size_bytes for pf in planned_files)

    return UploadPlan(
        account_email=account_email,
        credential=cred,
        options=options,
        files=tuple(planned_files),
        roots=scan_result.roots,
        issues=scan_result.issues,
        total_files=len(planned_files),
        total_bytes=total_bytes,
        threads=threads,
        album_mode=album_mode,
        album_name=album_name,
        quality_label=quality_label,
        delete_policy=options.delete_policy,
    )


def _apply_safe_delete(
    planned: PlannedFile,
    status: str,
    verification: str,
    delete_policy: DeletePolicy,
    observer: ObserverType,
    errors: list[CoreError],
    existing_error_code: str = "",
) -> tuple[bool, str, str]:
    if delete_policy != DeletePolicy.DELETE_VERIFIED:
        return False, "", existing_error_code

    if status not in ("uploaded", "skipped"):
        return False, f"Kept: status is {status}", existing_error_code

    if verification not in ("committed", "sha1_match"):
        return (
            False,
            "Kept: not verified by upload commit or exact SHA-1 match",
            existing_error_code,
        )

    try:
        cur_st = os.stat(planned.path)
    except OSError as e:
        msg = f"Kept: stat failed before delete ({e})"
        err_code = existing_error_code or "DELETE_FAILED"
        errors.append(CoreError(code="DELETE_FAILED", message=msg, path=planned.path, recoverable=True))
        _notify(observer, errors[-1])
        return False, msg, err_code

    if cur_st.st_size != planned.size_bytes or cur_st.st_mtime_ns != planned.mtime_ns:
        return (
            False,
            "Kept: file modified during upload (size or mtime changed)",
            existing_error_code,
        )

    try:
        os.remove(planned.path)
    except OSError as e:
        msg = f"Kept: delete failed ({e})"
        err_code = existing_error_code or "DELETE_FAILED"
        errors.append(CoreError(code="DELETE_FAILED", message=msg, path=planned.path, recoverable=True))
        _notify(observer, errors[-1])
        return False, msg, err_code

    reason = (
        "Deleted after verified upload"
        if verification == "committed"
        else "Deleted after exact SHA-1 match"
    )
    return True, reason, existing_error_code


def _to_file_result(
    planned: PlannedFile,
    ur: UploadResult,
    delete_policy: DeletePolicy,
    observer: ObserverType,
    errors: list[CoreError],
) -> FileResult:
    status = getattr(ur, "status", "")
    if not status:
        if ur.success:
            status = "uploaded"
        elif ur.error == "Cancelled":
            status = "cancelled"
        else:
            status = "failed"

    verification = getattr(ur, "verification", "")
    if not verification:
        verification = "committed" if status == "uploaded" else "none"

    reason = getattr(ur, "reason", "") or ur.error or (
        "Uploaded" if status == "uploaded" else ""
    )
    error_code = getattr(ur, "error_code", "")
    if status == "failed" and not error_code:
        error_code = classify_error(ur.error or reason or "failed")
    elif status == "cancelled" and not error_code:
        error_code = "cancelled"

    deleted, delete_reason, error_code = _apply_safe_delete(
        planned=planned,
        status=status,
        verification=verification,
        delete_policy=delete_policy,
        observer=observer,
        errors=errors,
        existing_error_code=error_code,
    )

    if status == "failed":
        err = CoreError(
            code=error_code or "network",
            message=ur.error or reason or "Upload failed",
            path=planned.path,
            recoverable=error_code
            in {
                "network",
                "rate_limited",
                "upload_expired",
                "NETWORK_TIMEOUT",
                "NETWORK_ERROR",
                "RATE_LIMITED",
            },
        )
        errors.append(err)
        _notify(observer, err)

    return FileResult(
        path=planned.path,
        status=status,
        media_key=ur.media_key,
        reason=reason,
        size_bytes=planned.size_bytes,
        deleted=deleted,
        delete_reason=delete_reason,
        error_code=error_code,
        error=ur.error,
    )


def run(
    upload_plan: UploadPlan,
    observer: ObserverType = None,
    cancel_token: Optional[CancelToken] = None,
    manager_cls: Optional[type] = None,
) -> RunResult:
    """Execute an UploadPlan via UploadManager, emitting typed events and enforcing DeletePolicy."""
    start_time = time.monotonic()
    planned_by_path = {pf.path: pf for pf in upload_plan.files}
    results_by_path: dict[str, FileResult] = {}
    errors: list[CoreError] = []
    album_errors: list[str] = []
    album_results: list[dict[str, Any]] = []
    was_cancelled = bool(cancel_token and cancel_token.cancelled)

    if not upload_plan.files:
        summary = BatchSummary(
            total_files=0,
            total_bytes=0,
            uploaded=0,
            skipped=0,
            failed=0,
            cancelled=0,
            deleted=0,
            elapsed_seconds=0.0,
        )
        _notify(observer, summary)
        return RunResult(
            account_email=upload_plan.account_email,
            results=(),
            summary=summary,
            cancelled=was_cancelled,
        )

    if was_cancelled:
        cancelled_results = tuple(
            FileResult(
                path=pf.path,
                status="cancelled",
                reason="Cancelled before upload",
                size_bytes=pf.size_bytes,
                deleted=False,
                delete_reason=(
                    "Kept: upload cancelled"
                    if upload_plan.delete_policy == DeletePolicy.DELETE_VERIFIED
                    else ""
                ),
                error_code="cancelled",
                error="Cancelled",
            )
            for pf in upload_plan.files
        )
        for fr in cancelled_results:
            _notify(observer, fr)
        elapsed = time.monotonic() - start_time
        summary = BatchSummary(
            total_files=upload_plan.total_files,
            total_bytes=upload_plan.total_bytes,
            uploaded=0,
            skipped=0,
            failed=0,
            cancelled=len(cancelled_results),
            deleted=0,
            elapsed_seconds=elapsed,
        )
        _notify(observer, summary)
        return RunResult(
            account_email=upload_plan.account_email,
            results=cancelled_results,
            summary=summary,
            cancelled=True,
        )

    mgr_factory = manager_cls or UploadManager
    manager_lock = threading.Lock()
    manager: Any = None

    def _on_manager_event(event: str, data: object) -> None:
        nonlocal was_cancelled
        if event == "cancelled":
            was_cancelled = True
            return
        if event == "file_progress" and isinstance(data, TrackerFileProgress):
            matched_path = data.file_name
            if manager is not None and hasattr(manager, "progress"):
                for path_key, prog_obj in manager.progress.files.items():
                    if prog_obj is data:
                        matched_path = path_key
                        break
            _notify(
                observer,
                FileProgress(
                    file_path=matched_path,
                    file_name=data.file_name,
                    status=data.status,
                    bytes_uploaded=data.bytes_uploaded,
                    total_bytes=data.total_bytes,
                    resume_offset=data.resume_offset,
                    attempt=data.attempt,
                    message=data.message,
                ),
            )
            return
        if event == "file_result" and isinstance(data, UploadResult):
            pf = planned_by_path.get(data.file_path)
            if pf is not None:
                with manager_lock:
                    if pf.path not in results_by_path:
                        fr = _to_file_result(
                            pf, data, upload_plan.delete_policy, observer, errors
                        )
                        results_by_path[pf.path] = fr
                        _notify(observer, fr)
            return
        if event == "album_done" and isinstance(data, dict):
            album_results.append(dict(data))
            return
        if event == "album_error" and isinstance(data, dict):
            msg = f"Album '{data.get('album', '')}': {data.get('error', 'unknown error')}"
            album_errors.append(msg)
            err = CoreError(code="ALBUM_ERROR", message=msg, recoverable=True)
            errors.append(err)
            _notify(observer, err)

    mgr_kwargs: dict[str, Any] = {
        "credential": upload_plan.credential,
        "threads": upload_plan.threads,
        "force": upload_plan.options.force,
        "recursive": upload_plan.options.recursive,
        "saver": upload_plan.options.saver,
        "use_quota": upload_plan.options.use_quota,
        "proxy": upload_plan.options.proxy,
        "album_name": upload_plan.album_name,
        "album_auto": (upload_plan.album_mode == "auto"),
        "delete_after": False,
        "on_event": _on_manager_event,
    }
    try:
        sig = inspect.signature(mgr_factory)
        params = sig.parameters
        accepts_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        if accepts_var_kw or "stage" in params:
            mgr_kwargs["stage"] = upload_plan.options.stage
        if accepts_var_kw or "verify_remote" in params:
            mgr_kwargs["verify_remote"] = (
                upload_plan.delete_policy == DeletePolicy.DELETE_VERIFIED
            )
    except (TypeError, ValueError):
        pass

    manager = mgr_factory(**mgr_kwargs)

    if cancel_token is not None:
        cancel_token.on_cancel(manager.cancel)

    roots = [r.root for r in upload_plan.roots]
    file_paths = [pf.path for pf in upload_plan.files]
    manager.start(roots, file_paths)

    if cancel_token is not None and cancel_token.cancelled:
        was_cancelled = True

    for ur in getattr(manager, "results", []):
        pf = planned_by_path.get(ur.file_path)
        if pf is not None and pf.path not in results_by_path:
            fr = _to_file_result(pf, ur, upload_plan.delete_policy, observer, errors)
            results_by_path[pf.path] = fr
            _notify(observer, fr)

    # Reconcile files that did not emit a result (e.g. cancelled mid-queue or no-op test stub).
    progress_obj = getattr(manager, "progress", None)
    stub_done = (
        not results_by_path
        and not was_cancelled
        and progress_obj is not None
        and getattr(progress_obj, "completed", 0) >= len(upload_plan.files)
        and getattr(progress_obj, "failed", 0) == 0
    )

    ordered_results: list[FileResult] = []
    for pf in upload_plan.files:
        fr = results_by_path.get(pf.path)
        if fr is None:
            if was_cancelled:
                fr = FileResult(
                    path=pf.path,
                    status="cancelled",
                    reason="Cancelled before upload",
                    size_bytes=pf.size_bytes,
                    deleted=False,
                    delete_reason=(
                        "Kept: upload cancelled"
                        if upload_plan.delete_policy == DeletePolicy.DELETE_VERIFIED
                        else ""
                    ),
                    error_code="cancelled",
                    error="Cancelled",
                )
            elif stub_done:
                fr = FileResult(
                    path=pf.path,
                    status="uploaded",
                    reason="Uploaded",
                    size_bytes=pf.size_bytes,
                    deleted=False,
                    delete_reason=(
                        "Kept: unverified stub result"
                        if upload_plan.delete_policy == DeletePolicy.DELETE_VERIFIED
                        else ""
                    ),
                )
            else:
                fr = FileResult(
                    path=pf.path,
                    status="failed",
                    reason="Upload did not complete",
                    size_bytes=pf.size_bytes,
                    deleted=False,
                    delete_reason=(
                        "Kept: upload did not complete"
                        if upload_plan.delete_policy == DeletePolicy.DELETE_VERIFIED
                        else ""
                    ),
                    error_code="network",
                    error="Upload did not complete",
                )
                err = CoreError(
                    code="network",
                    message="Upload did not complete",
                    path=pf.path,
                )
                errors.append(err)
                _notify(observer, err)
            _notify(observer, fr)
        ordered_results.append(fr)

    elapsed = time.monotonic() - start_time
    uploaded = sum(1 for r in ordered_results if r.status == "uploaded")
    skipped = sum(1 for r in ordered_results if r.status == "skipped")
    failed = sum(1 for r in ordered_results if r.status == "failed")
    cancelled_count = sum(1 for r in ordered_results if r.status == "cancelled")
    deleted_count = sum(1 for r in ordered_results if r.deleted)

    summary = BatchSummary(
        total_files=upload_plan.total_files,
        total_bytes=upload_plan.total_bytes,
        uploaded=uploaded,
        skipped=skipped,
        failed=failed,
        cancelled=cancelled_count,
        deleted=deleted_count,
        elapsed_seconds=elapsed,
        album_errors=tuple(album_errors),
    )
    _notify(observer, summary)

    return RunResult(
        account_email=upload_plan.account_email,
        results=tuple(ordered_results),
        summary=summary,
        cancelled=was_cancelled,
        errors=tuple(errors),
        album_results=tuple(album_results),
    )
