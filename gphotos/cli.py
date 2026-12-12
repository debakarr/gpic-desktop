from __future__ import annotations

import importlib.util
import json
import os
import platform
import shlex
import signal
import stat
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, IO, Optional

import click
from rich.console import Console
from rich.table import Table
from rich.text import Text

from gphotos import __version__
from gphotos.config import (
    CONFIG_FILE_NAME,
    CONFIG_KEYS,
    ConfigLoadError,
    ConfigManager,
    Credential,
    get_config_dir,
    redact_obj as _redact_obj,
    redact_secrets as _redact_secrets,
    validate_auth_string,
)
from gphotos.core import (
    CancelToken,
    CoreError,
    DeletePolicy,
    FileProgress as CoreFileProgress,
    FileResult,
    RunResult,
    UploadOptions,
    UploadPlan,
    plan as core_plan,
    run as core_run,
    scan as core_scan,
)
from gphotos.progress import ProgressTracker
from gphotos.rich_display import RichUploadDisplay, _format_size
from gphotos.upload import UploadManager
from gphotos.upload_cache import UploadCache

EXIT_SUCCESS = 0
EXIT_USAGE_ERROR = 2
EXIT_CRED_ERROR = 3
EXIT_INPUT_ERROR = 4
EXIT_PARTIAL_FAILURE = 5
EXIT_ALL_FAILED = 6
EXIT_CANCELLED = 130

_PREFLIGHT_ISSUE_CAP = 10
_REPORT_OK_ROW_CAP = 25

_RECOVERY_HINTS: dict[str, str] = {
    "auth_scope": (
        "Capture a photos.native credential and re-add: "
        "adb logcat | grep photos.native | gpic creds add --stdin"
    ),
    "auth_invalid": (
        "Re-capture a fresh auth token from your device and run: "
        "gpic creds add --stdin"
    ),
    "rate_limited": (
        "Rate limited by Google Photos; wait a few minutes and reduce concurrency "
        "with -t/--threads (e.g. -t 2)."
    ),
    "media_rejected": (
        "One or more files were rejected as unsupported or corrupt media; "
        "inspect the failing file(s)."
    ),
    "no_media_key": (
        "Upload committed without returning a media key (unsupported or corrupt media); "
        "verify the failing file(s)."
    ),
    "upload_expired": (
        "Upload session expired; re-run the command to start a fresh upload session."
    ),
    "network": (
        "Network error; check your internet connection or --proxy settings and retry."
    ),
    "cancelled": "Re-run the upload command to resume from cached progress.",
    "partial": "Inspect failed files and re-run the upload command to retry.",
    "AUTH_ERROR": (
        "Capture a photos.native credential and re-add: "
        "adb logcat | grep photos.native | gpic creds add --stdin"
    ),
    "RATE_LIMITED": (
        "Rate limited by Google Photos; wait a few minutes and reduce concurrency "
        "with -t/--threads (e.g. -t 2)."
    ),
    "NETWORK_TIMEOUT": "Network error; check your internet connection or --proxy settings and retry.",
    "NETWORK_ERROR": "Network error; check your internet connection or --proxy settings and retry.",
    "IO_ERROR": "Verify the failing file exists and is readable, then retry.",
}


class _ForceQuitSignal(BaseException):
    """Raised on second SIGINT to unwind Rich Live and restore terminal state."""

_SAFE_LAST_RUN_KEYS = frozenset(
    {
        "timestamp",
        "account_email",
        "total_files",
        "uploaded",
        "skipped",
        "failed",
        "cancelled",
        "deleted",
        "total_bytes",
        "elapsed_seconds",
        "status",
    }
)


def _is_stdout_tty() -> bool:
    try:
        return sys.stdout.isatty()
    except Exception:
        return False


def _is_stderr_tty() -> bool:
    try:
        return sys.stderr.isatty()
    except Exception:
        return False


def _is_interactive_tty() -> bool:
    try:
        return sys.stdout.isatty() and sys.stdin.isatty()
    except Exception:
        return False


def _effective_no_color(flag: bool = False) -> bool:
    return bool(flag or os.environ.get("NO_COLOR") or not _is_stdout_tty())


def _make_console(*, err: bool = False, no_color: bool = False) -> Console:
    tty = _is_stderr_tty() if err else _is_stdout_tty()
    disable_color = bool(no_color or os.environ.get("NO_COLOR") or not _is_stdout_tty() or not tty)
    if disable_color:
        return Console(
            stderr=err,
            no_color=True,
            color_system=None,
            force_terminal=False,
            highlight=False,
        )
    return Console(stderr=err)


def _utc_iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sanitize_last_run(last_run: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if not isinstance(last_run, dict):
        return None
    return {k: _redact_obj(v) for k, v in last_run.items() if k in _SAFE_LAST_RUN_KEYS}


class _EventSink:
    """Writes redacted schema_version=1 NDJSON events to --json-lines stdout and/or --log-file."""

    def __init__(self, *, json_lines: bool = False, log_file: Optional[str] = None):
        self._json_lines = json_lines
        self._log_fp: Optional[IO[str]] = None
        if log_file:
            path = Path(log_file)
            path.parent.mkdir(parents=True, exist_ok=True)
            self._log_fp = path.open("a", encoding="utf-8")

    def emit(
        self,
        event_type: str,
        *,
        cred: Optional[Credential] = None,
        **fields: Any,
    ) -> None:
        if not self._json_lines and self._log_fp is None:
            return
        payload = {
            "schema_version": 1,
            "timestamp": _utc_iso_now(),
            "event": event_type,
            **fields,
        }
        redacted = _redact_obj(payload, cred=cred)
        line = json.dumps(redacted, ensure_ascii=False)
        if self._json_lines:
            sys.stdout.write(line + "\n")
            sys.stdout.flush()
        if self._log_fp is not None:
            self._log_fp.write(line + "\n")
            self._log_fp.flush()

    def close(self) -> None:
        if self._log_fp is not None:
            try:
                self._log_fp.close()
            finally:
                self._log_fp = None


def _emit_json(payload: dict[str, Any], cred: Optional[Credential] = None) -> None:
    redacted = _redact_obj(payload, cred=cred)
    click.echo(json.dumps(redacted, indent=2, ensure_ascii=False))


def _print_available_accounts(config: ConfigManager) -> None:
    if config.config.credentials:
        click.echo("Available accounts:", err=True)
        for c in config.config.credentials:
            click.echo(f"  {c.email}", err=True)
    else:
        click.echo("No credentials stored. Add one with: gpic creds add", err=True)


def format_size(size: int) -> str:
    return _format_size(size)


def _format_last_run(last_run: Optional[dict]) -> str:
    if not last_run:
        return "none yet"
    ts = last_run.get("timestamp", "unknown time")
    status = last_run.get("status", "unknown")
    uploaded = last_run.get("uploaded", 0)
    skipped = last_run.get("skipped", 0)
    failed = last_run.get("failed", 0)
    cancelled = last_run.get("cancelled", 0)
    deleted = last_run.get("deleted", 0)
    total_bytes = _format_size(int(last_run.get("total_bytes", 0)))
    account = last_run.get("account_email", "")
    acct_part = f" [{account}]" if account else ""
    parts = [f"{uploaded} uploaded", f"{skipped} skipped", f"{failed} failed"]
    if cancelled:
        parts.append(f"{cancelled} cancelled")
    if deleted:
        parts.append(f"{deleted} deleted")
    return f"{ts} ({status}): {', '.join(parts)}, {total_bytes}{acct_part}"


def _recovery_hint_for_code(code: str) -> Optional[str]:
    if not code:
        return None
    return _RECOVERY_HINTS.get(code) or _RECOVERY_HINTS.get(code.lower())


def _credential_scope_ok(cred: Credential) -> bool:
    svc = cred.effective_service()
    return cred.has_token() and "photos.native" in svc and "userinfo.profile" not in svc


def _compact_service_label(service: str) -> str:
    if not service:
        return "-"
    if "photos.native" in service:
        return "photos.native"
    if "userinfo.profile" in service:
        return "userinfo.profile"
    prefix = "oauth2:https://www.googleapis.com/auth/"
    if service.startswith(prefix):
        return service[len(prefix):]
    return service


def _check_config_permissions(config_path: Path) -> tuple[bool, str]:
    if platform.system() == "Windows" or not config_path.exists():
        return True, "ok"
    try:
        mode = stat.S_IMODE(config_path.stat().st_mode)
    except OSError as e:
        return False, f"unreadable ({e})"
    if mode & 0o077:
        return False, f"{oct(mode)} (insecure; run: chmod 600 {config_path})"
    return True, "0600"


def _resolve_no_color(ctx: click.Context, no_color: bool = False) -> bool:
    obj = ctx.obj or {}
    return bool(no_color or obj.get("no_color") or os.environ.get("NO_COLOR"))


def _get_config(
    ctx: click.Context,
    *,
    json_output: bool = False,
    command: str = "",
) -> ConfigManager:
    ctx.ensure_object(dict)
    cfg = ctx.obj.get("config")
    if cfg is not None:
        return cfg
    try:
        cfg = ConfigManager()
    except (ConfigLoadError, OSError, json.JSONDecodeError, ValueError) as e:
        config_path = getattr(e, "config_path", None) or (get_config_dir() / CONFIG_FILE_NAME)
        msg = f"{e}"
        hint = f"Fix or remove '{config_path}' and try again."
        click.echo(f"Error: {msg}\n{hint}", err=True)
        if json_output and command:
            _emit_json(
                {
                    "schema_version": 1,
                    "command": command,
                    "ok": False,
                    "error": {
                        "code": "usage_error",
                        "message": msg,
                        "hint": hint,
                    },
                }
            )
        ctx.exit(EXIT_USAGE_ERROR)
    ctx.obj["config"] = cfg
    return cfg


def _build_status_payload(config: ConfigManager, cache: UploadCache) -> dict[str, Any]:
    last_run = _sanitize_last_run(config.load_last_run())
    return {
        "schema_version": 1,
        "command": "status",
        "ok": True,
        "active_account": config.config.selected_email or None,
        "accounts_count": len(config.config.credentials),
        "config_path": str(config.config_path),
        "last_run_path": str(config.last_run_path),
        "last_run": last_run,
        "resumable_sessions": cache.active_count(),
        "resume_cache_path": str(cache.path),
    }


def _show_status(config: ConfigManager, *, json_output: bool = False) -> None:
    cache = UploadCache()
    if json_output:
        _emit_json(_build_status_payload(config, cache))
        return

    creds = config.config.credentials
    valid_native = sum(1 for c in creds if _credential_scope_ok(c))
    selected = config.config.selected_email
    active_cred = config.get_credential(selected) if selected else None

    if selected:
        if active_cred is None:
            active_status = f"{selected} (missing credential)"
        elif _credential_scope_ok(active_cred):
            active_status = f"{active_cred.email} (photos.native valid)"
        elif not active_cred.has_token():
            active_status = f"{active_cred.email} (missing token)"
        else:
            active_status = (
                f"{active_cred.email} (invalid service: "
                f"{_compact_service_label(active_cred.effective_service())})"
            )
    else:
        active_status = "none (run: gpic creds add)"

    perms_ok, perms_note = _check_config_permissions(config.config_path)
    last_run = config.load_last_run()
    resumable_count = cache.active_count()

    click.echo(f"Active account: {active_status}")
    click.echo(f"Accounts: {len(creds)} saved ({valid_native} photos.native valid)")
    if config.config_path.exists():
        perm_label = perms_note if perms_ok else f"WARNING: permissions {perms_note}"
        click.echo(f"Config path: {config.config_path} ({perm_label})")
    else:
        click.echo(f"Config path: {config.config_path} (not created yet)")

    overrides: list[str] = []
    if config.config.delete_after_upload:
        overrides.append("delete=delete_verified (deletes local files after verified upload)")
    if config.config.proxy:
        overrides.append(f"proxy={_redact_secrets(config.config.proxy)}")
    if config.config.saver_mode:
        overrides.append("quality=saver")
    if config.config.use_quota:
        overrides.append("quality=quota")
    if config.config.force_upload:
        overrides.append("force=true")
    if config.config.recursive:
        overrides.append("recursive=true")
    if config.config.upload_threads:
        overrides.append(f"threads={config.config.upload_threads}")
    if overrides:
        click.echo(f"Config overrides: {', '.join(overrides)}")

    click.echo(f"Last run: {_format_last_run(last_run)}")
    if last_run and (
        int(last_run.get("failed", 0) or 0) > 0
        or int(last_run.get("cancelled", 0) or 0) > 0
        or last_run.get("status") in ("completed_with_errors", "cancelled")
    ):
        failed_n = int(last_run.get("failed", 0) or 0)
        cancelled_n = int(last_run.get("cancelled", 0) or 0)
        click.echo(
            f"Retry hint: Last run had {failed_n} failed, {cancelled_n} cancelled. "
            "Re-run 'gpic upload <path>' or run 'gpic doctor' to inspect issues."
        )
    click.echo(f"Resumable sessions: {resumable_count} ({cache.path})")
    click.echo("")
    click.echo("Common commands:")
    if not creds:
        click.echo("  gpic creds add")
    click.echo("  gpic upload <path>")
    click.echo("  gpic upload --dry-run -r <path>")
    click.echo("  gpic tui [path]")
    click.echo("  gpic doctor")
    click.echo("  gpic creds list")
    click.echo("  gpic config show")


@click.group(invoke_without_command=True)
@click.version_option(version=__version__, prog_name="gpic")
@click.option("-q", "--quiet", is_flag=True, help="Suppress progress output; show errors only")
@click.option("--no-color", is_flag=True, help="Disable ANSI colors and live terminal UI")
@click.option(
    "--log-file",
    default=None,
    type=click.Path(dir_okay=False, path_type=str),
    help="Write JSON-line events to PATH without secrets",
)
@click.pass_context
def cli(ctx, quiet, no_color, log_file):
    r"""Push photos and videos to Google Photos.

    Exit codes:

    \b
      0    Success
      2    Usage error
      3    Authentication or authorization error
      4    No runnable files
      5    Partial failure (some uploaded/skipped, some failed)
      6    All runnable files failed
      130  Cancelled
    """
    ctx.ensure_object(dict)
    ctx.obj["config"] = None
    ctx.obj["quiet"] = bool(quiet)
    ctx.obj["no_color"] = bool(no_color)
    ctx.obj["log_file"] = log_file
    if ctx.invoked_subcommand is None:
        _show_status(_get_config(ctx))


@cli.command()
@click.option("--json", "json_output", is_flag=True, help="Output status as JSON")
@click.option("--no-color", is_flag=True, help="Disable ANSI colors")
@click.pass_context
def status(ctx, json_output, no_color):
    """Show offline account, config, last run, and resume status."""
    config = _get_config(ctx, json_output=json_output, command="status")
    _show_status(config, json_output=json_output)


@cli.command()
@click.option(
    "--limit",
    default=20,
    type=int,
    show_default=True,
    help="Maximum number of recent runs to show",
)
@click.option("--json", "json_output", is_flag=True, help="Output run history as JSON")
@click.option("--no-color", is_flag=True, help="Disable ANSI colors")
@click.pass_context
def history(ctx, limit, json_output, no_color):
    """Show recent upload runs from local run history."""
    config = _get_config(ctx, json_output=json_output, command="history")
    if limit < 1:
        msg = "--limit must be at least 1."
        click.echo(f"Error: {msg}", err=True)
        if json_output:
            _emit_json(
                {
                    "schema_version": 1,
                    "command": "history",
                    "ok": False,
                    "history_path": str(config.run_history_path),
                    "entries": [],
                    "error": {
                        "code": "usage_error",
                        "message": msg,
                        "hint": "Pass a positive integer for --limit (e.g. --limit 20).",
                    },
                }
            )
        ctx.exit(EXIT_USAGE_ERROR)
        return

    entries = config.load_run_history(limit=limit)
    for cred in config.config.credentials:
        entries = _redact_obj(entries, cred=cred)

    if json_output:
        _emit_json(
            {
                "schema_version": 1,
                "command": "history",
                "ok": True,
                "history_path": str(config.run_history_path),
                "entries": entries,
            }
        )
        return

    if not entries:
        click.echo("No run history yet.")
        return

    eff_no_color = _resolve_no_color(ctx, no_color)
    table = Table(title="Run History", show_header=True)
    table.add_column("Timestamp", no_wrap=True)
    table.add_column("Account", overflow="fold")
    table.add_column("Status", overflow="fold")
    table.add_column("U/S/F/D", no_wrap=True)
    table.add_column("Bytes", justify="right", no_wrap=True)
    table.add_column("Duration", justify="right", no_wrap=True)

    status_styles = {
        "completed": "green",
        "completed_with_errors": "red",
        "cancelled": "yellow",
    }

    for entry in entries:
        raw_ts = str(entry.get("timestamp") or "").strip()
        short_ts = raw_ts[:16].replace("T", " ") if (len(raw_ts) >= 16 and "T" in raw_ts) else (raw_ts or "-")
        run_status = str(entry.get("status") or "-")
        counts = (
            f"{int(entry.get('uploaded', 0) or 0)}/"
            f"{int(entry.get('skipped', 0) or 0)}/"
            f"{int(entry.get('failed', 0) or 0)}/"
            f"{int(entry.get('deleted', 0) or 0)}"
        )
        total_bytes = format_size(int(entry.get("total_bytes", 0) or 0))
        elapsed = float(entry.get("elapsed_seconds", 0.0) or 0.0)
        table.add_row(
            Text(short_ts),
            Text(str(entry.get("account_email") or "-")),
            Text(run_status, style=status_styles.get(run_status, "")),
            Text(counts),
            Text(total_bytes),
            Text(f"{elapsed:.2f}s"),
        )

    _make_console(no_color=eff_no_color).print(table)


@cli.command()
@click.option("--json", "json_output", is_flag=True, help="Output version as JSON")
def version(json_output):
    """Show gpic version information."""
    if json_output:
        _emit_json(
            {
                "schema_version": 1,
                "command": "version",
                "ok": True,
                "name": "gpic",
                "version": __version__,
            }
        )
        return
    click.echo(f"gpic v{__version__}")


@cli.command()
@click.option("--online", is_flag=True, help="Probe Google auth endpoint with active credential")
@click.option("--account", default="", help="Account email to probe with --online")
@click.option("--json", "json_output", is_flag=True, help="Output diagnostics as JSON")
@click.option("--no-color", is_flag=True, help="Disable ANSI colors")
@click.pass_context
def doctor(ctx, online, account, json_output, no_color):
    """Run offline (and optional --online) diagnostics on config, auth, cache, and TUI."""
    eff_no_color = _resolve_no_color(ctx, no_color)
    checks: list[dict[str, Any]] = []
    config: Optional[ConfigManager] = None
    target_cred: Optional[Credential] = None

    # 1. Config file load
    try:
        config = ConfigManager()
        ctx.obj["config"] = config
        if config.config_path.exists():
            checks.append(
                {
                    "name": "config_file",
                    "status": "ok",
                    "message": f"Loaded {config.config_path}",
                    "hint": None,
                }
            )
        else:
            checks.append(
                {
                    "name": "config_file",
                    "status": "ok",
                    "message": f"Config file not yet created ({config.config_path})",
                    "hint": None,
                }
            )
    except (ConfigLoadError, OSError, json.JSONDecodeError, ValueError) as e:
        bad_path = getattr(e, "config_path", None) or (get_config_dir() / CONFIG_FILE_NAME)
        checks.append(
            {
                "name": "config_file",
                "status": "error",
                "message": f"Cannot load config file '{bad_path}': {e}",
                "hint": f"Fix or remove '{bad_path}' and try again.",
            }
        )

    # 2. Config permissions
    if config is not None:
        perms_ok, perms_note = _check_config_permissions(config.config_path)
        checks.append(
            {
                "name": "config_permissions",
                "status": "ok" if perms_ok else "warn",
                "message": (
                    f"{config.config_path} permissions: {perms_note}"
                    if config.config_path.exists()
                    else "Config file does not exist yet"
                ),
                "hint": None if perms_ok else f"Run: chmod 600 {config.config_path}",
            }
        )

    # 3. Accounts & scopes
    if config is not None:
        creds = config.config.credentials
        if not creds:
            checks.append(
                {
                    "name": "accounts",
                    "status": "error",
                    "message": "No credentials stored.",
                    "hint": "Add one with: adb logcat | grep photos.native | gpic creds add --stdin",
                }
            )
        else:
            sel = account or config.config.selected_email
            target_cred = config.get_credential(sel) if sel else None
            if not sel:
                checks.append(
                    {
                        "name": "accounts",
                        "status": "error",
                        "message": f"{len(creds)} account(s) saved, but no active account is selected.",
                        "hint": f"Set active account with: gpic creds set {creds[0].email}",
                    }
                )
            elif target_cred is None:
                checks.append(
                    {
                        "name": "accounts",
                        "status": "error",
                        "message": f"Selected account '{sel}' not found in stored credentials.",
                        "hint": "Run: gpic creds list",
                    }
                )
            elif not _credential_scope_ok(target_cred):
                reason = (
                    "missing Token"
                    if not target_cred.has_token()
                    else f"invalid service '{_compact_service_label(target_cred.effective_service())}'"
                )
                checks.append(
                    {
                        "name": "accounts",
                        "status": "error",
                        "message": f"Account {target_cred.email} invalid ({reason}).",
                        "hint": _recovery_hint_for_code("auth_scope"),
                    }
                )
            else:
                bad_others = [c.email for c in creds if not _credential_scope_ok(c)]
                if bad_others:
                    checks.append(
                        {
                            "name": "accounts",
                            "status": "warn",
                            "message": (
                                f"Active {target_cred.email} valid (photos.native); "
                                f"other account(s) have invalid/incomplete credentials: {', '.join(bad_others)}"
                            ),
                            "hint": "Refresh invalid account(s) with: gpic creds add --stdin",
                        }
                    )
                else:
                    checks.append(
                        {
                            "name": "accounts",
                            "status": "ok",
                            "message": f"{len(creds)} account(s) saved; active {target_cred.email} (photos.native, token present)",
                            "hint": None,
                        }
                    )

    # 4. Resume cache
    try:
        cache = UploadCache()
        active_sessions = cache.active_count()
        checks.append(
            {
                "name": "resume_cache",
                "status": "ok",
                "message": f"{active_sessions} active resumable session(s) ({cache.path})",
                "hint": None,
            }
        )
    except Exception as e:
        checks.append(
            {
                "name": "resume_cache",
                "status": "warn",
                "message": f"Could not inspect resume cache: {e}",
                "hint": None,
            }
        )

    # 5. TUI dependency
    if "textual" in sys.modules and sys.modules["textual"] is None:
        tui_available = False
    else:
        tui_available = importlib.util.find_spec("textual") is not None
    checks.append(
        {
            "name": "tui_dependency",
            "status": "ok" if tui_available else "warn",
            "message": "textual installed (gpic tui ready)" if tui_available else "textual not installed (gpic tui unavailable)",
            "hint": None if tui_available else "Install TUI support with: pip install 'gpic-desktop[tui]'",
        }
    )

    # 6. Optional online auth probe
    online_error_code = ""
    if online:
        if target_cred is None or not _credential_scope_ok(target_cred):
            online_error_code = "auth_invalid"
            checks.append(
                {
                    "name": "online_auth",
                    "status": "error",
                    "message": "Skipped online auth probe: no valid active credential.",
                    "hint": _recovery_hint_for_code("auth_scope"),
                }
            )
        else:
            import httpx
            from gphotos.auth import AuthManager
            from gphotos.retry import ProtocolError

            proxy_url = config.config.proxy if config is not None else ""
            try:
                with httpx.Client(timeout=15.0, proxy=proxy_url or None) as client:
                    AuthManager(client, language=target_cred.language).get_bearer_token(
                        target_cred.auth_string
                    )
                checks.append(
                    {
                        "name": "online_auth",
                        "status": "ok",
                        "message": f"Online auth exchange succeeded for {target_cred.email}",
                        "hint": None,
                    }
                )
            except ProtocolError as e:
                online_error_code = e.code
                checks.append(
                    {
                        "name": "online_auth",
                        "status": "error",
                        "message": _redact_secrets(str(e), cred=target_cred),
                        "hint": _recovery_hint_for_code(e.code),
                    }
                )
            except Exception as e:
                online_error_code = "network"
                checks.append(
                    {
                        "name": "online_auth",
                        "status": "error",
                        "message": _redact_secrets(str(e), cred=target_cred),
                        "hint": _recovery_hint_for_code("network"),
                    }
                )

    summary_counts = {
        "ok": sum(1 for c in checks if c["status"] == "ok"),
        "warn": sum(1 for c in checks if c["status"] == "warn"),
        "error": sum(1 for c in checks if c["status"] == "error"),
    }
    has_errors = summary_counts["error"] > 0

    exit_code = EXIT_SUCCESS
    error_obj: Optional[dict[str, Optional[str]]] = None
    if has_errors:
        failing_names = {c["name"] for c in checks if c["status"] == "error"}
        if "config_file" in failing_names:
            exit_code = EXIT_USAGE_ERROR
            err_code = "config_error"
        elif online_error_code in {"network", "rate_limited"}:
            exit_code = EXIT_ALL_FAILED
            err_code = online_error_code
        else:
            exit_code = EXIT_CRED_ERROR
            err_code = online_error_code or "auth_error"
        first_err = next(c for c in checks if c["status"] == "error")
        error_obj = {
            "code": err_code,
            "message": first_err["message"],
            "hint": first_err.get("hint"),
        }

    if json_output:
        _emit_json(
            {
                "schema_version": 1,
                "command": "doctor",
                "ok": not has_errors,
                "online": bool(online),
                "checks": checks,
                "summary": summary_counts,
                "error": error_obj,
            },
            cred=target_cred,
        )
        if exit_code != EXIT_SUCCESS:
            ctx.exit(exit_code)
        return

    console = _make_console(no_color=eff_no_color)
    status_styles = {
        "ok": ("OK", "green"),
        "warn": ("WARN", "yellow"),
        "error": ("ERROR", "red"),
    }
    for chk in checks:
        label, style = status_styles.get(chk["status"], (chk["status"].upper(), ""))
        line = Text()
        line.append(f"[{label}] ", style=style)
        line.append(f"{chk['name']}: {chk['message']}")
        console.print(line)
        if chk.get("hint"):
            console.print(Text(f"  hint: {chk['hint']}", style="cyan"))

    console.print(
        Text(
            f"Doctor summary: {summary_counts['ok']} ok, "
            f"{summary_counts['warn']} warn, {summary_counts['error']} error"
        )
    )
    if exit_code != EXIT_SUCCESS:
        ctx.exit(exit_code)


@cli.group()
def creds():
    """Manage stored Google Photos credentials."""
    pass


@creds.command("list")
@click.option("--json", "json_output", is_flag=True, help="Output credentials as JSON")
@click.option("--no-color", is_flag=True, help="Disable ANSI colors")
@click.pass_context
def creds_list(ctx, json_output, no_color):
    """List stored accounts without exposing tokens or androidId."""
    config = _get_config(ctx, json_output=json_output, command="creds list")
    active_email = config.config.selected_email.lower()
    eff_no_color = _resolve_no_color(ctx, no_color)

    if json_output:
        _emit_json(
            {
                "schema_version": 1,
                "command": "creds list",
                "ok": True,
                "active_account": config.config.selected_email or None,
                "credentials": [
                    {
                        "email": c.email,
                        "active": c.email.lower() == active_email,
                        "token_present": c.has_token(),
                        "service": c.effective_service() or None,
                        "last_used": c.last_used or None,
                    }
                    for c in config.config.credentials
                ],
            }
        )
        return

    if not config.config.credentials:
        click.echo("No credentials stored.")
        return

    table = Table(show_header=True)
    table.add_column("Email", no_wrap=True)
    table.add_column("Active", no_wrap=True)
    table.add_column("Token Present", no_wrap=True)
    table.add_column("Service", overflow="fold")
    table.add_column("Last Used", overflow="fold")

    for c in config.config.credentials:
        is_active = c.email.lower() == active_email
        raw_service = c.effective_service()
        compact_svc = _compact_service_label(raw_service)
        if "photos.native" in raw_service:
            svc_cell = Text(compact_svc, style="green")
        elif "userinfo.profile" in raw_service:
            svc_cell = Text(compact_svc, style="red")
        elif compact_svc == "-":
            svc_cell = Text("-", style="yellow")
        else:
            svc_cell = Text(compact_svc, style="yellow")

        table.add_row(
            Text(c.email, style="cyan" if is_active else ""),
            Text("yes", style="green") if is_active else Text(""),
            Text("yes", style="green") if c.has_token() else Text("no", style="red"),
            svc_cell,
            Text(c.last_used or "never"),
        )

    _make_console(no_color=eff_no_color).print(table)


@creds.command("add")
@click.argument("auth_string", required=False)
@click.option("--stdin", is_flag=True, help="Read auth string from stdin (more secure)")
@click.pass_context
def creds_add(ctx, auth_string, stdin):
    """Add a credential.

    Prompts with hidden input by default. You can also pipe via --stdin:
      adb logcat | grep photos.native | gpic creds add --stdin
    Or set the GP_AUTH_DATA environment variable.

    Credentials are stored in plain text in the config file with owner-only
    permissions (0600 on Unix).
    """
    config = _get_config(ctx)

    if auth_string:
        click.echo(
            "Warning: passing auth string as a positional argument exposes it in "
            "shell history and process listings. Omit it or use --stdin instead.",
            err=True,
        )

    if stdin:
        auth_string = sys.stdin.read().strip()
        if not auth_string:
            click.echo(
                "Error: No input received on stdin. "
                "If you piped 'adb logcat | grep photos.native', the filter did not match any line.",
                err=True,
            )
            ctx.exit(EXIT_CRED_ERROR)
            return
    elif not auth_string:
        env_auth = os.environ.get("GP_AUTH_DATA", "").strip()
        if env_auth:
            click.echo("Reading auth string from GP_AUTH_DATA environment variable.", err=True)
            auth_string = env_auth
        else:
            auth_string = click.prompt(
                "Auth string", hide_input=True, default="", show_default=False
            )

    try:
        params = validate_auth_string(auth_string)
        was_existing = config.get_credential(params["Email"].strip()) is not None
        cred = config.add_credential(auth_string)
    except ValueError as e:
        click.echo(f"Error: {e}", err=True)
        ctx.exit(EXIT_CRED_ERROR)
        return

    verb = "Updated" if was_existing else "Added"
    click.echo(f"{verb} credential for {cred.email}")
    if not config.config.selected_email:
        config.set_active(cred.email)
        click.echo("Set as active")
    elif config.config.selected_email.lower() != cred.email.lower():
        click.echo(
            f"Active account remains {config.config.selected_email}. "
            f"Switch with: gpic creds set {cred.email}"
        )


@creds.command("remove")
@click.argument("email")
@click.option("-y", "--yes", is_flag=True, help="Skip confirmation prompt")
@click.pass_context
def creds_remove(ctx, email, yes):
    """Remove a stored credential by exact email address."""
    config = _get_config(ctx)
    cred = config.get_credential(email)
    if cred is None:
        click.echo(f"No credential matching '{email}'. Nothing removed.", err=True)
        _print_available_accounts(config)
        ctx.exit(EXIT_CRED_ERROR)
        return

    if not yes:
        try:
            click.confirm(f"Remove credential for {cred.email}?", abort=True)
        except click.Abort:
            click.echo("Cancelled.", err=True)
            ctx.exit(EXIT_CANCELLED)
            return

    if config.remove_credential(cred.email):
        click.echo(f"Removed credential for {cred.email}")
    else:
        click.echo(f"No credential matching '{email}'. Nothing removed.", err=True)
        ctx.exit(EXIT_CRED_ERROR)


@creds.command("set")
@click.argument("email")
@click.pass_context
def creds_set(ctx, email):
    """Set the active credential by exact email address."""
    config = _get_config(ctx)
    if config.set_active(email):
        click.echo(f"Active credential set to {config.config.selected_email}")
    else:
        click.echo(f"No credential matching '{email}'", err=True)
        _print_available_accounts(config)
        ctx.exit(EXIT_CRED_ERROR)


@cli.group("config")
def config_group():
    """View and update gpic configuration defaults."""
    pass


@config_group.command("show")
@click.option("--json", "json_output", is_flag=True, help="Output settings as JSON")
@click.option("--no-color", is_flag=True, help="Disable ANSI colors")
@click.pass_context
def config_show(ctx, json_output, no_color):
    """Show configuration settings and file paths."""
    config = _get_config(ctx, json_output=json_output, command="config show")
    settings = config.settings_dict()

    if json_output:
        _emit_json(
            {
                "schema_version": 1,
                "command": "config show",
                "ok": True,
                "config_path": str(config.config_path),
                "values": settings,
            }
        )
        return

    cache = UploadCache()
    click.echo(f"Config file: {config.config_path}")
    click.echo(f"Last run file: {config.last_run_path}")
    click.echo(f"Resume cache file: {cache.path}")
    click.echo("")
    for key in CONFIG_KEYS:
        val = settings[key]
        if key == "proxy" and val:
            val = _redact_secrets(val)
        if key == "threads" and val == "0":
            display = "0 (auto)"
        elif not val:
            display = "(none)"
        else:
            display = val
        click.echo(f"  {key}: {display}")


@config_group.command("get")
@click.argument("key")
@click.option("--json", "json_output", is_flag=True, help="Output setting as JSON")
@click.pass_context
def config_get(ctx, key, json_output):
    """Get a configuration setting value."""
    config = _get_config(ctx, json_output=json_output, command="config get")
    try:
        val = config.get_setting(key)
    except KeyError as e:
        if json_output:
            _emit_json(
                {
                    "schema_version": 1,
                    "command": "config get",
                    "ok": False,
                    "key": key,
                    "value": None,
                    "error": {
                        "code": "usage_error",
                        "message": str(e.args[0]),
                        "hint": "Run 'gpic config show' to list valid keys.",
                    },
                }
            )
            ctx.exit(EXIT_USAGE_ERROR)
            return
        click.echo(f"Error: {e.args[0]}", err=True)
        ctx.exit(EXIT_USAGE_ERROR)
        return
    if json_output:
        _emit_json(
            {
                "schema_version": 1,
                "command": "config get",
                "ok": True,
                "key": key.strip().lower(),
                "value": val,
            }
        )
        return
    click.echo(val)


@config_group.command("set")
@click.argument("key")
@click.argument("value")
@click.pass_context
def config_set(ctx, key, value):
    """Validate and update a configuration setting."""
    config = _get_config(ctx)
    try:
        updated = config.set_setting(key, value)
    except KeyError as e:
        click.echo(f"Error: {e.args[0]}", err=True)
        ctx.exit(EXIT_USAGE_ERROR)
        return
    except ValueError as e:
        click.echo(f"Error: {e}", err=True)
        if key.strip().lower() == "account":
            _print_available_accounts(config)
            ctx.exit(EXIT_CRED_ERROR)
        else:
            ctx.exit(EXIT_USAGE_ERROR)
        return

    click.echo(f"Set {key.strip().lower()} = {updated or '(none)'}")
    click.echo(f"Saved to {config.config_path}")


def _print_preflight(upload_plan: UploadPlan, err: bool, *, show_all: bool = False) -> None:
    click.echo("Preflight summary:", err=err)
    click.echo("  Roots:", err=err)
    for r in upload_plan.roots:
        notes = []
        if r.missing_count:
            notes.append(f"{r.missing_count} missing")
        if r.unreadable_count:
            notes.append(f"{r.unreadable_count} unreadable")
        if r.unsupported_count:
            notes.append(f"{r.unsupported_count} unsupported")
        note_str = f" [{', '.join(notes)}]" if notes else ""
        click.echo(
            f"    {r.root}: {r.file_count} file(s), {format_size(r.total_bytes)}{note_str}",
            err=err,
        )

    if upload_plan.issues:
        click.echo("  Skipped inputs:", err=err)
        shown_issues = (
            upload_plan.issues
            if show_all
            else upload_plan.issues[:_PREFLIGHT_ISSUE_CAP]
        )
        for issue in shown_issues:
            click.echo(f"    [{issue.kind}] {issue.path}: {issue.message}", err=err)
        remaining_issues = len(upload_plan.issues) - len(shown_issues)
        if remaining_issues > 0:
            click.echo(
                f"    ... and {remaining_issues} more skipped input(s) "
                "(pass --all/-v to show all)",
                err=err,
            )

    threads_label = (
        f"{upload_plan.threads} (auto)"
        if upload_plan.options.threads <= 0
        else str(upload_plan.threads)
    )
    if upload_plan.album_mode == "auto":
        album_label = "AUTO (by folder)"
    elif upload_plan.album_mode == "single":
        album_label = upload_plan.album_name
    else:
        album_label = "none"

    delete_label = (
        "DELETE_VERIFIED (delete after verified upload or exact SHA-1 match)"
        if upload_plan.delete_policy == DeletePolicy.DELETE_VERIFIED
        else "KEEP"
    )

    click.echo(f"  Account: {upload_plan.account_email}", err=err)
    click.echo(
        f"  Total: {upload_plan.total_files} file(s) ({format_size(upload_plan.total_bytes)})",
        err=err,
    )
    click.echo(f"  Threads: {threads_label}", err=err)
    click.echo(f"  Quality: {upload_plan.quality_label}", err=err)
    click.echo(f"  Album mode: {album_label}", err=err)
    click.echo(f"  Delete policy: {delete_label}", err=err)
    if upload_plan.options.force:
        click.echo("  Force upload: ON (will re-upload existing files)", err=err)
    click.echo("", err=err)


def _format_resume_command(
    paths: tuple[str, ...],
    recursive: bool,
    threads: Optional[int],
    force: bool,
    delete: bool,
    album: str,
    account: str,
    saver: bool,
    quota: bool,
    proxy: str,
    sort_size: bool,
) -> str:
    parts = ["gpic", "upload"]
    if recursive:
        parts.append("-r")
    if threads and threads > 0:
        parts.extend(["-t", str(threads)])
    if force:
        parts.append("-f")
    if delete:
        parts.append("-d")
    if album:
        parts.extend(["-a", shlex.quote(album)])
    if account:
        parts.extend(["--account", shlex.quote(account)])
    if saver:
        parts.append("--saver")
    if quota:
        parts.append("--quota")
    if proxy:
        parts.extend(["--proxy", shlex.quote(_redact_secrets(proxy))])
    if sort_size:
        parts.append("--sort-size")
    parts.extend(shlex.quote(p) for p in paths)
    return " ".join(parts)


def _print_final_report(
    run_result: RunResult,
    upload_plan: UploadPlan,
    *,
    err: bool,
    no_color: bool,
    show_all: bool = False,
) -> None:
    console = _make_console(err=err, no_color=no_color)
    table = Table(title="Upload Report", show_header=True)
    table.add_column("Path", overflow="fold")
    table.add_column("Status", no_wrap=True)
    table.add_column("Media Key", overflow="fold")
    table.add_column("Delete", no_wrap=True)
    table.add_column("Reason", overflow="fold")

    rows_to_show: list[FileResult] = []
    ok_shown = 0
    omitted_ok = 0
    for r in run_result.results:
        if r.status in ("failed", "cancelled"):
            rows_to_show.append(r)
        elif show_all or ok_shown < _REPORT_OK_ROW_CAP:
            rows_to_show.append(r)
            ok_shown += 1
        else:
            omitted_ok += 1

    status_styles = {
        "uploaded": "green",
        "skipped": "yellow",
        "failed": "red",
        "cancelled": "yellow",
    }

    for r in rows_to_show:
        if upload_plan.delete_policy == DeletePolicy.DELETE_VERIFIED:
            delete_cell = Text("deleted", style="cyan") if r.deleted else Text("kept", style="yellow")
        else:
            delete_cell = Text("-")
        reason_parts = [r.reason] if r.reason else []
        if r.delete_reason and r.delete_reason not in reason_parts:
            reason_parts.append(r.delete_reason)
        reason_col = "; ".join(reason_parts) or "-"
        table.add_row(
            Text(r.path),
            Text(r.status, style=status_styles.get(r.status, "")),
            Text(r.media_key, style="cyan") if r.media_key else Text("-"),
            delete_cell,
            Text(reason_col),
        )

    console.print(table)
    if omitted_ok > 0:
        click.echo(
            f"... {omitted_ok} more uploaded/skipped row(s) omitted (pass --all/-v to show all)",
            err=err,
        )

    s = run_result.summary
    click.echo(
        f"Totals: {s.uploaded} uploaded, {s.skipped} skipped, {s.failed} failed, "
        f"{s.cancelled} cancelled, {s.deleted} deleted | "
        f"{format_size(s.total_bytes)} | {s.elapsed_seconds:.2f}s",
        err=err,
    )

    if upload_plan.delete_policy == DeletePolicy.DELETE_VERIFIED:
        deleted_items = [r for r in run_result.results if r.deleted]
        kept_items = [r for r in run_result.results if not r.deleted]
        shown_ids = {id(r) for r in rows_to_show}
        omitted_kept = [r for r in kept_items if id(r) not in shown_ids]
        click.echo(
            f"Delete summary: {len(deleted_items)} deleted, {len(kept_items)} kept",
            err=err,
        )
        if omitted_kept:
            click.echo("Kept (omitted from table):", err=err)
            for r in omitted_kept:
                click.echo(
                    f"  KEPT: {r.path} ({r.delete_reason or 'not deleted'})",
                    err=err,
                )

    failed_results = [r for r in run_result.results if r.status == "failed"]
    if failed_results:
        seen_hints: set[str] = set()
        hints_to_print: list[tuple[str, str]] = []
        for r in failed_results:
            code = r.error_code or "network"
            hint = _recovery_hint_for_code(code)
            if hint and hint not in seen_hints:
                seen_hints.add(hint)
                hints_to_print.append((code, hint))
        if hints_to_print:
            click.echo("Recovery hints:", err=err)
            for code_label, hint_text in hints_to_print:
                click.echo(f"  [{code_label}] {hint_text}", err=err)

    if s.album_errors:
        for err_msg in s.album_errors:
            click.echo(f"Album error: {err_msg}", err=True)


def _save_last_run(
    config: ConfigManager,
    run_result: RunResult,
    upload_plan: Optional[UploadPlan] = None,
) -> None:
    s = run_result.summary
    if run_result.cancelled:
        run_status = "cancelled"
    elif s.failed > 0:
        run_status = "completed_with_errors"
    else:
        run_status = "completed"
    summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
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
    config.save_last_run(summary)
    roots = [r.root for r in upload_plan.roots] if upload_plan else []
    failed_paths = [
        fr.path for fr in run_result.results if fr.status in ("failed", "cancelled")
    ]
    output_dir = ""
    if roots:
        first_root = Path(roots[0])
        output_dir = str(first_root if first_root.is_dir() else first_root.parent)
    config.append_run_history(
        {
            **summary,
            "roots": roots,
            "failed_paths": failed_paths,
            "output_dir": output_dir,
        }
    )


def _plan_to_dict(upload_plan: UploadPlan) -> dict[str, Any]:
    return {
        "dry_run": True,
        "account_email": upload_plan.account_email,
        "total_files": upload_plan.total_files,
        "total_bytes": upload_plan.total_bytes,
        "threads": upload_plan.threads,
        "quality": upload_plan.quality_label,
        "album_mode": upload_plan.album_mode,
        "album_name": upload_plan.album_name,
        "delete_policy": upload_plan.delete_policy.value,
        "roots": [
            {
                "root": r.root,
                "exists": r.exists,
                "is_dir": r.is_dir,
                "file_count": r.file_count,
                "total_bytes": r.total_bytes,
                "missing_count": r.missing_count,
                "unreadable_count": r.unreadable_count,
                "unsupported_count": r.unsupported_count,
            }
            for r in upload_plan.roots
        ],
        "issues": [
            {
                "root": i.root,
                "path": i.path,
                "kind": i.kind,
                "code": i.code,
                "message": i.message,
            }
            for i in upload_plan.issues
        ],
        "files": [
            {
                "path": pf.path,
                "size_bytes": pf.size_bytes,
                "album_name": pf.album_name,
                "delete_policy": pf.delete_policy.value,
            }
            for pf in upload_plan.files
        ],
    }


def _empty_totals(total: int = 0, total_bytes: int = 0) -> dict[str, int]:
    return {
        "total": total,
        "uploaded": 0,
        "skipped": 0,
        "failed": 0,
        "cancelled": 0,
        "deleted": 0,
        "bytes": total_bytes,
    }


def _build_upload_envelope(
    *,
    ok: bool,
    started_at: str,
    duration_ms: int,
    account: Optional[str],
    totals: dict[str, int],
    results: list[dict[str, Any]],
    error: Optional[dict[str, Optional[str]]] = None,
    dry_run: bool = False,
    plan_data: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": 1,
        "command": "upload",
        "ok": ok,
        "started_at": started_at,
        "duration_ms": duration_ms,
        "account": account,
        "totals": totals,
        "results": results,
        "error": error,
    }
    if dry_run:
        payload["dry_run"] = True
        if plan_data is not None:
            payload["plan"] = plan_data
    return payload


def _results_to_schema(results: tuple[FileResult, ...]) -> list[dict[str, Any]]:
    return [
        {
            "path": r.path,
            "status": r.status,
            "media_key": r.media_key or None,
            "deleted": r.deleted,
            "reason": r.reason or None,
            "error": r.error or None,
        }
        for r in results
    ]


def _classify_run_exit(run_result: RunResult) -> tuple[int, Optional[dict[str, Optional[str]]]]:
    if run_result.cancelled:
        return (
            EXIT_CANCELLED,
            {
                "code": "cancelled",
                "message": "Upload cancelled.",
                "hint": "Re-run the upload command to resume from cached progress.",
            },
        )
    s = run_result.summary
    if s.failed == 0:
        return EXIT_SUCCESS, None

    failed_results = [r for r in run_result.results if r.status == "failed"]
    first_hint = next(
        (
            _recovery_hint_for_code(r.error_code)
            for r in failed_results
            if _recovery_hint_for_code(r.error_code)
        ),
        None,
    )

    succeeded = s.uploaded + s.skipped
    if succeeded > 0:
        return (
            EXIT_PARTIAL_FAILURE,
            {
                "code": "partial_failure",
                "message": f"{s.failed} of {s.total_files} file(s) failed to upload.",
                "hint": first_hint or "Inspect per-file errors in 'results' and retry failed files.",
            },
        )

    if failed_results and all(
        r.error_code in {"auth_invalid", "auth_scope", "AUTH_ERROR"} for r in failed_results
    ):
        return (
            EXIT_CRED_ERROR,
            {
                "code": "auth_error",
                "message": "Authentication or authorization failed for all files.",
                "hint": first_hint or "Refresh credentials with: gpic creds add",
            },
        )

    return (
        EXIT_ALL_FAILED,
        {
            "code": "all_failed",
            "message": f"All {s.failed} runnable file(s) failed to upload.",
            "hint": first_hint or "Inspect per-file errors in 'results' and check network or credentials.",
        },
    )


@cli.command()
@click.argument("paths", nargs=-1, required=True)
# Selection & organization
@click.option("-r", "--recursive", is_flag=True, default=None, help="Scan directories recursively")
@click.option("-a", "--album", default="", metavar="NAME", help="Add to album (or AUTO for folder-based)")
@click.option("--account", default="", metavar="EMAIL", help="Account email to use (default: active account)")
@click.option("--sort-size", is_flag=True, help="Process largest files first")
@click.option(
    "--stage",
    is_flag=True,
    default=False,
    help="Copy sequentially to local SSD while hashing before upload (faster for external drives & USB-C cameras)",
)
# Transfer, quality & policy
@click.option("-t", "--threads", default=None, type=int, metavar="N", help="Upload threads (0..32, 0=auto)")
@click.option("-f", "--force", is_flag=True, default=None, help="Upload even if file already exists")
@click.option("-d", "--delete", is_flag=True, default=None, help="Delete local file after verified upload/match")
@click.option("--saver", is_flag=True, default=None, help="Storage saver quality (mimics Pixel 2)")
@click.option("--quota", is_flag=True, default=None, help="Use storage quota (mimics Pixel 8)")
@click.option("--proxy", default=None, metavar="URL", help="HTTP/SOCKS proxy URL")
# Execution & output
@click.option("--dry-run", is_flag=True, help="Show plan and exit without network calls or deletions")
@click.option("-y", "--yes", is_flag=True, help="Skip confirmation prompts")
@click.option("-v", "--verbose", "--all", "show_all", is_flag=True, help="Show all report rows and skipped inputs")
@click.option("-q", "--quiet", is_flag=True, help="Suppress progress output; show errors only")
@click.option("--no-color", is_flag=True, help="Disable ANSI colors and live terminal UI")
@click.option("--json", "json_output", is_flag=True, help="Output one JSON summary document on stdout")
@click.option("--json-lines", is_flag=True, help="Output newline-delimited JSON event objects on stdout")
@click.option(
    "--log-file",
    default=None,
    type=click.Path(dir_okay=False, path_type=str),
    help="Write JSON-line events to PATH without secrets",
)
@click.pass_context
def upload(
    ctx, paths, recursive, album, account, sort_size, stage,
    threads, force, delete, saver, quota, proxy,
    dry_run, yes, show_all, quiet, no_color, json_output, json_lines, log_file,
):
    r"""Upload media files and directories to Google Photos.

    Exit codes:

    \b
      0    Success
      2    Usage error
      3    Authentication or authorization error
      4    No runnable files
      5    Partial failure (some uploaded/skipped, some failed)
      6    All runnable files failed
      130  Cancelled
    """
    started_at = _utc_iso_now()
    started_mono = time.monotonic()

    eff_quiet = bool(quiet or ctx.obj.get("quiet"))
    eff_no_color = _resolve_no_color(ctx, no_color)
    eff_log_file = log_file or ctx.obj.get("log_file")
    json_mode = bool(json_output or json_lines)

    upload_cred: Optional[Credential] = None
    resolved_account: Optional[str] = account or None

    try:
        config = ctx.obj.get("config") or ConfigManager()
        ctx.obj["config"] = config
    except (ConfigLoadError, OSError, json.JSONDecodeError, ValueError) as e:
        config_path = getattr(e, "config_path", None) or (get_config_dir() / CONFIG_FILE_NAME)
        msg = f"{e}"
        hint = f"Fix or remove '{config_path}' and try again."
        click.echo(f"Error: {msg}\n{hint}", err=True)
        if json_output:
            _emit_json(
                _build_upload_envelope(
                    ok=False,
                    started_at=started_at,
                    duration_ms=int(round((time.monotonic() - started_mono) * 1000)),
                    account=resolved_account,
                    totals=_empty_totals(),
                    results=[],
                    error={"code": "usage_error", "message": msg, "hint": hint},
                )
            )
        ctx.exit(EXIT_USAGE_ERROR)
        return

    resolved_account = account or config.config.selected_email or None

    try:
        sink = _EventSink(
            json_lines=bool(json_lines and not json_output),
            log_file=eff_log_file,
        )
    except OSError as e:
        msg = f"Cannot open log file '{eff_log_file}': {e}"
        click.echo(f"Error: {msg}", err=True)
        if json_output:
            _emit_json(
                _build_upload_envelope(
                    ok=False,
                    started_at=started_at,
                    duration_ms=int(round((time.monotonic() - started_mono) * 1000)),
                    account=resolved_account,
                    totals=_empty_totals(),
                    results=[],
                    error={
                        "code": "usage_error",
                        "message": msg,
                        "hint": "Verify the --log-file path is writable.",
                    },
                )
            )
        ctx.exit(EXIT_USAGE_ERROR)
        return

    def _finish(
        *,
        exit_code: int,
        totals: dict[str, int],
        results: list[dict[str, Any]],
        error: Optional[dict[str, Optional[str]]] = None,
        dry_run_flag: bool = False,
        plan_data: Optional[dict[str, Any]] = None,
        account_email: Optional[str] = None,
    ) -> None:
        duration_ms = int(round((time.monotonic() - started_mono) * 1000))
        acct = account_email if account_email is not None else resolved_account
        if error is not None:
            sink.emit(
                "error",
                cred=upload_cred,
                code=error.get("code") or "error",
                message=error.get("message") or "",
                hint=error.get("hint"),
            )
        sink.emit(
            "run_end",
            cred=upload_cred,
            command="upload",
            ok=(exit_code == EXIT_SUCCESS),
            exit_code=exit_code,
            duration_ms=duration_ms,
            account=acct,
            totals=totals,
            error=error,
            dry_run=dry_run_flag,
        )
        if json_output:
            _emit_json(
                _build_upload_envelope(
                    ok=(exit_code == EXIT_SUCCESS),
                    started_at=started_at,
                    duration_ms=duration_ms,
                    account=acct,
                    totals=totals,
                    results=results,
                    error=error,
                    dry_run=dry_run_flag,
                    plan_data=plan_data,
                ),
                cred=upload_cred,
            )
        if exit_code != EXIT_SUCCESS:
            ctx.exit(exit_code)

    try:
        if json_output and json_lines:
            msg = "--json and --json-lines cannot be used together."
            click.echo(f"Error: {msg}", err=True)
            _finish(
                exit_code=EXIT_USAGE_ERROR,
                totals=_empty_totals(),
                results=[],
                error={
                    "code": "usage_error",
                    "message": msg,
                    "hint": "Pass either --json or --json-lines, not both.",
                },
            )
            return

        if saver and quota:
            msg = "--saver and --quota cannot be used together."
            click.echo(f"Error: {msg}", err=True)
            _finish(
                exit_code=EXIT_USAGE_ERROR,
                totals=_empty_totals(),
                results=[],
                error={
                    "code": "usage_error",
                    "message": msg,
                    "hint": "Pass at most one of --saver or --quota.",
                },
            )
            return

        if not config.config.credentials:
            msg = "No credentials found. Add one with: gpic creds add"
            click.echo(msg, err=True)
            _finish(
                exit_code=EXIT_CRED_ERROR,
                totals=_empty_totals(),
                results=[],
                error={
                    "code": "auth_error",
                    "message": msg,
                    "hint": "Run 'gpic creds add' to store a Google Photos credential.",
                },
            )
            return

        if account:
            upload_cred = config.get_credential(account)
            if not upload_cred:
                msg = f"No credential matching '{account}'"
                click.echo(msg, err=True)
                _print_available_accounts(config)
                _finish(
                    exit_code=EXIT_CRED_ERROR,
                    totals=_empty_totals(),
                    results=[],
                    error={
                        "code": "auth_error",
                        "message": msg,
                        "hint": "Run 'gpic creds list' to see available accounts.",
                    },
                )
                return
        else:
            if not config.config.selected_email:
                msg = "No active credential. Add one with: gpic creds add"
                click.echo(msg, err=True)
                _finish(
                    exit_code=EXIT_CRED_ERROR,
                    totals=_empty_totals(),
                    results=[],
                    error={
                        "code": "auth_error",
                        "message": msg,
                        "hint": "Run 'gpic creds add' or 'gpic creds set <email>'.",
                    },
                )
                return
            upload_cred = config.get_credential(config.config.selected_email)
            if not upload_cred:
                msg = f"Active credential '{config.config.selected_email}' not found"
                click.echo(msg, err=True)
                _print_available_accounts(config)
                _finish(
                    exit_code=EXIT_CRED_ERROR,
                    totals=_empty_totals(),
                    results=[],
                    error={
                        "code": "auth_error",
                        "message": msg,
                        "hint": "Run 'gpic creds list' to see available accounts.",
                    },
                )
                return

        resolved_account = upload_cred.email

        eff_recursive = config.config.recursive if recursive is None else recursive
        eff_threads = config.config.upload_threads if threads is None else threads
        if eff_threads < 0 or eff_threads > 32:
            msg = "--threads must be between 0 (auto) and 32."
            click.echo(f"Error: {msg}", err=True)
            _finish(
                exit_code=EXIT_USAGE_ERROR,
                totals=_empty_totals(),
                results=[],
                error={
                    "code": "usage_error",
                    "message": msg,
                    "hint": "Pass -t 0 for auto-detect or an integer between 1 and 32.",
                },
            )
            return

        eff_force = config.config.force_upload if force is None else force
        eff_delete = config.config.delete_after_upload if delete is None else delete
        if saver is None and quota is None:
            eff_saver = config.config.saver_mode
            eff_quota = config.config.use_quota
        else:
            eff_saver = bool(saver)
            eff_quota = bool(quota)
        if eff_saver and eff_quota:
            msg = "--saver and --quota cannot be used together."
            click.echo(f"Error: {msg}", err=True)
            _finish(
                exit_code=EXIT_USAGE_ERROR,
                totals=_empty_totals(),
                results=[],
                error={
                    "code": "usage_error",
                    "message": msg,
                    "hint": "Pass at most one of --saver or --quota.",
                },
            )
            return

        eff_proxy = config.config.proxy if proxy is None else proxy
        delete_policy = DeletePolicy.DELETE_VERIFIED if eff_delete else DeletePolicy.KEEP

        scan_result = core_scan(list(paths), recursive=eff_recursive)
        for issue in scan_result.issues:
            sink.emit(
                "scan_issue",
                cred=upload_cred,
                kind=issue.kind,
                code=issue.code,
                path=issue.path,
                message=issue.message,
            )

        if not scan_result.files:
            msg = "No runnable files found to upload."
            click.echo(f"Error: {msg}", err=True)
            for issue in scan_result.issues:
                click.echo(f"  [{issue.kind}] {issue.path}: {issue.message}", err=True)
            _finish(
                exit_code=EXIT_INPUT_ERROR,
                totals=_empty_totals(),
                results=[],
                error={
                    "code": "no_runnable_files",
                    "message": msg,
                    "hint": "Verify the input path(s) exist and contain supported media files.",
                },
            )
            return

        options = UploadOptions(
            threads=eff_threads,
            force=eff_force,
            recursive=eff_recursive,
            delete_policy=delete_policy,
            album=album,
            saver=eff_saver,
            use_quota=eff_quota,
            proxy=eff_proxy,
            sort_size=sort_size,
            stage=bool(stage),
        )
        upload_plan = core_plan(
            scan_result,
            options,
            upload_cred,
            auto_threads_fn=UploadManager.auto_threads,
        )

        sink.emit(
            "run_start",
            cred=upload_cred,
            command="upload",
            account=upload_plan.account_email,
            total_files=upload_plan.total_files,
            total_bytes=upload_plan.total_bytes,
            threads=upload_plan.threads,
            dry_run=bool(dry_run),
        )

        if not eff_quiet:
            _print_preflight(upload_plan, err=json_mode, show_all=show_all)
            if sort_size:
                click.echo("Sorting: largest files first", err=json_mode)
            if stage:
                click.echo("Staging: single-pass local copy + hash enabled", err=json_mode)

        if dry_run:
            if not eff_quiet:
                click.echo(
                    "Dry run: no network requests made, no files uploaded or deleted.",
                    err=json_mode,
                )
            _finish(
                exit_code=EXIT_SUCCESS,
                totals=_empty_totals(upload_plan.total_files, upload_plan.total_bytes),
                results=[],
                error=None,
                dry_run_flag=True,
                plan_data=_plan_to_dict(upload_plan),
                account_email=upload_plan.account_email,
            )
            return

        try:
            if delete_policy == DeletePolicy.DELETE_VERIFIED and not yes:
                click.confirm(
                    f"Delete {upload_plan.total_files} local file(s) after verified upload or exact SHA-1 match?",
                    default=False,
                    abort=True,
                    err=json_mode,
                )
            elif not yes and _is_interactive_tty():
                click.confirm("Proceed with upload?", default=True, abort=True, err=json_mode)
        except click.Abort:
            if not json_mode and not eff_quiet:
                click.echo("Upload cancelled.", err=True)
            _finish(
                exit_code=EXIT_CANCELLED,
                totals=_empty_totals(upload_plan.total_files, upload_plan.total_bytes),
                results=[],
                error={
                    "code": "cancelled",
                    "message": "Upload aborted before start (confirmation declined or non-interactive without --yes).",
                    "hint": "Pass -y/--yes to skip confirmation prompts.",
                },
                account_email=upload_plan.account_email,
            )
            return

        config.mark_used(upload_cred.email)

        cancel_token = CancelToken()
        sigint_count = 0
        previous_sigint = signal.getsignal(signal.SIGINT)

        def _on_sigint(sig, frame):
            nonlocal sigint_count
            sigint_count += 1
            if sigint_count > 1:
                sys.stderr.write("\nForce quitting...\n")
                sys.stderr.flush()
                raise _ForceQuitSignal()
            sys.stderr.write("\nCancelling... (press Ctrl+C again to force quit)\n")
            sys.stderr.flush()
            cancel_token.cancel()

        signal.signal(signal.SIGINT, _on_sigint)

        tracker = ProgressTracker()
        for pf in upload_plan.files:
            tracker.add_file(pf.path, pf.size_bytes)

        display_console = _make_console(err=json_mode, no_color=eff_no_color)
        use_live = _is_stdout_tty() and not eff_no_color and not json_mode and not eff_quiet

        try:
            with RichUploadDisplay(
                tracker,
                upload_plan.total_files,
                upload_plan.total_bytes,
                console=display_console,
                no_color=eff_no_color,
                use_live=use_live,
                quiet=eff_quiet,
                err=json_mode,
            ) as display:
                def _observer(event: object) -> None:
                    if isinstance(event, CoreFileProgress):
                        sink.emit(
                            "file_progress",
                            cred=upload_cred,
                            path=event.file_path,
                            file_name=event.file_name,
                            status=event.status,
                            bytes_uploaded=event.bytes_uploaded,
                            total_bytes=event.total_bytes,
                            attempt=event.attempt,
                            message=event.message,
                        )
                        if not eff_quiet:
                            display.update_file(event)
                    elif isinstance(event, FileResult):
                        if event.status == "uploaded":
                            tracker.completed += 1
                        elif event.status == "skipped":
                            tracker.skipped += 1
                        elif event.status in ("failed", "cancelled"):
                            tracker.failed += 1
                        sink.emit(
                            "file_result",
                            cred=upload_cred,
                            path=event.path,
                            status=event.status,
                            media_key=event.media_key or None,
                            deleted=event.deleted,
                            reason=event.reason or None,
                            error_code=event.error_code or None,
                            error=event.error or None,
                        )
                        if not eff_quiet and hasattr(display, "note_result"):
                            display.note_result(event)
                    elif isinstance(event, CoreError):
                        sink.emit(
                            "error",
                            cred=upload_cred,
                            code=event.code,
                            message=event.message,
                            path=event.path or None,
                            recoverable=event.recoverable,
                        )
                        if eff_quiet and not json_mode:
                            clean_msg = _redact_secrets(event.message, cred=upload_cred)
                            prefix = f"Error [{event.code}] {event.path}" if event.path else f"Error [{event.code}]"
                            click.echo(f"{prefix}: {clean_msg}", err=True)

                run_result = core_run(
                    upload_plan,
                    observer=_observer,
                    cancel_token=cancel_token,
                    manager_cls=UploadManager,
                )
        except _ForceQuitSignal:
            if use_live:
                try:
                    display_console.show_cursor(True)
                except Exception:
                    pass
            _finish(
                exit_code=EXIT_CANCELLED,
                totals=_empty_totals(upload_plan.total_files, upload_plan.total_bytes),
                results=[],
                error={
                    "code": "cancelled",
                    "message": "Force quit by user.",
                    "hint": "Re-run the upload command to resume from cached progress.",
                },
                account_email=upload_plan.account_email,
            )
            return
        finally:
            if use_live:
                try:
                    display_console.show_cursor(True)
                except Exception:
                    pass
            signal.signal(signal.SIGINT, previous_sigint)

        _save_last_run(config, run_result, upload_plan=upload_plan)
        if not eff_quiet:
            _print_final_report(
                run_result,
                upload_plan,
                err=json_mode,
                no_color=eff_no_color,
                show_all=show_all,
            )

        if run_result.cancelled and not eff_quiet:
            cache = UploadCache()
            resume_cmd = _format_resume_command(
                paths=paths,
                recursive=eff_recursive,
                threads=eff_threads,
                force=eff_force,
                delete=eff_delete,
                album=album,
                account=account,
                saver=eff_saver,
                quota=eff_quota,
                proxy=eff_proxy,
                sort_size=sort_size,
            )
            click.echo("", err=json_mode)
            click.echo("Upload interrupted by user (partial results above).", err=json_mode)
            click.echo(f"Resume state path: {cache.path}", err=json_mode)
            click.echo(f"Resume command: {resume_cmd}", err=json_mode)

        s = run_result.summary
        totals = {
            "total": s.total_files,
            "uploaded": s.uploaded,
            "skipped": s.skipped,
            "failed": s.failed,
            "cancelled": s.cancelled,
            "deleted": s.deleted,
            "bytes": s.total_bytes,
        }
        exit_code, err_obj = _classify_run_exit(run_result)
        if eff_quiet and err_obj is not None and run_result.cancelled and not json_mode:
            click.echo(f"Error: {err_obj['message']}", err=True)

        _finish(
            exit_code=exit_code,
            totals=totals,
            results=_results_to_schema(run_result.results),
            error=err_obj,
            account_email=run_result.account_email,
        )
    finally:
        sink.close()


@cli.command()
@click.argument("paths", nargs=-1, required=False)
@click.option("-r", "--recursive", is_flag=True, default=None, help="Scan directories recursively")
@click.option("-t", "--threads", default=None, type=int, help="Upload threads (0..32, 0=auto)")
@click.option("-a", "--album", default="", help="Add to album (use AUTO for folder-based)")
@click.option("--account", default="", help="Account email to use (defaults to active account)")
@click.option("--saver", is_flag=True, default=None, help="Storage saver mode (mimics Pixel 2)")
@click.option("--quota", is_flag=True, default=None, help="Use storage quota (mimics Pixel 8)")
@click.option("-f", "--force", is_flag=True, default=None, help="Upload even if file exists")
@click.option("-d", "--delete", is_flag=True, default=None, help="Delete file after verified upload/match")
@click.option("--proxy", default=None, help="HTTP proxy URL")
@click.option("--no-color", is_flag=True, help="Disable ANSI colors")
@click.option("-y", "--yes", is_flag=True, help="When non-interactive with PATHS, fall back to plain line upload")
@click.pass_context
def tui(ctx, paths, recursive, threads, album, account, saver, quota, force, delete, proxy, no_color, yes):
    """Launch interactive terminal UI for queue, plan, and live upload progress."""
    if saver and quota:
        click.echo("Error: --saver and --quota cannot be used together.", err=True)
        ctx.exit(EXIT_USAGE_ERROR)
        return
    if threads is not None and (threads < 0 or threads > 32):
        click.echo("Error: --threads must be between 0 (auto) and 32.", err=True)
        ctx.exit(EXIT_USAGE_ERROR)
        return

    term_val = os.environ.get("TERM", "").strip().lower()
    is_dumb = term_val == "dumb"
    is_tty = _is_interactive_tty()

    if not is_tty or is_dumb:
        reason = "TERM=dumb" if is_dumb else "non-interactive terminal"
        if paths and yes:
            click.echo(
                f"TUI unavailable ({reason}); falling back to plain line upload.",
                err=True,
            )
            ctx.invoke(
                upload,
                paths=paths,
                recursive=recursive,
                threads=threads,
                force=force,
                delete=delete,
                album=album,
                account=account,
                saver=saver,
                quota=quota,
                proxy=proxy,
                json_output=False,
                json_lines=False,
                sort_size=False,
                yes=True,
                dry_run=False,
                quiet=False,
                no_color=True,
                log_file=None,
            )
            return
        click.echo(
            f"Error: Interactive TUI requires a TTY and TERM != dumb ({reason}). "
            "Pass PATHS with --yes for plain line upload, or use 'gpic upload'.",
            err=True,
        )
        ctx.exit(EXIT_USAGE_ERROR)
        return

    try:
        from gphotos.tui import run_tui
    except ImportError:
        click.echo(
            "Textual is required for 'gpic tui'. Install it with: pip install 'gpic-desktop[tui]'",
            err=True,
        )
        ctx.exit(EXIT_USAGE_ERROR)
        return

    config = _get_config(ctx)
    exit_code = run_tui(
        config=config,
        paths=list(paths),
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
    if exit_code:
        ctx.exit(exit_code)


def _macos_app_candidates() -> list[Path]:
    candidates: list[Path] = []
    env_path = os.environ.get("GPIC_APP_PATH", "").strip()
    if env_path:
        candidates.append(Path(env_path).expanduser())
    candidates.extend(
        [
            Path("/Applications/GPic.app"),
            Path.home() / "Applications" / "GPic.app",
            Path(__file__).resolve().parent.parent / "macos" / "build" / "GPic.app",
        ]
    )
    return candidates


def _find_macos_app() -> Optional[Path]:
    for candidate in _macos_app_candidates():
        if candidate.exists():
            return candidate
    return None


@cli.command()
@click.argument("paths", nargs=-1, required=False)
@click.pass_context
def ui(ctx, paths):
    """Launch the native macOS GPic.app desktop application."""
    if platform.system() != "Darwin":
        click.echo(
            "Native GPic.app is currently macOS-only. Run 'gpic tui' for the interactive terminal UI.",
            err=True,
        )
        ctx.exit(EXIT_USAGE_ERROR)
        return

    app_path = _find_macos_app()
    if app_path is None:
        click.echo(
            "Error: GPic.app not found.\n"
            "Build it with: ./macos/scripts/build_app.sh\n"
            "Or run the interactive terminal UI instead: gpic tui",
            err=True,
        )
        ctx.exit(EXIT_USAGE_ERROR)
        return

    cmd = ["open", "-a", str(app_path), *paths] if paths else ["open", str(app_path)]
    try:
        subprocess.Popen(cmd)
    except OSError as e:
        click.echo(f"Error: Failed to launch {app_path}: {e}", err=True)
        ctx.exit(EXIT_USAGE_ERROR)
        return
    click.echo("Launching GPic.app...")
