from __future__ import annotations

import json
import os
import shlex
import signal
import sys
from datetime import datetime, timezone
from typing import Optional

import click
from rich.console import Console
from rich.table import Table

from gphotos import __version__
from gphotos.config import CONFIG_KEYS, ConfigManager
from gphotos.core import (
    CancelToken,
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

EXIT_CRED_ERROR = 3
EXIT_INPUT_ERROR = 4
EXIT_CANCELLED = 130


def _is_interactive_tty() -> bool:
    try:
        return sys.stdout.isatty() and sys.stdin.isatty()
    except Exception:
        return False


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


def _show_status(config: ConfigManager) -> None:
    cache = UploadCache()
    active_email = config.config.selected_email or "none (run: gpic creds add)"
    last_run = config.load_last_run()
    resumable_count = cache.active_count()

    click.echo(f"Active account: {active_email}")
    click.echo(f"Config path: {config.config_path}")
    click.echo(f"Last run: {_format_last_run(last_run)}")
    click.echo(f"Resumable sessions: {resumable_count} ({cache.path})")
    click.echo("")
    click.echo("Common commands:")
    if not config.config.credentials:
        click.echo("  gpic creds add")
    click.echo("  gpic upload <path>")
    click.echo("  gpic upload --dry-run -r <path>")
    click.echo("  gpic creds list")
    click.echo("  gpic config show")


@click.group(invoke_without_command=True)
@click.version_option(version=__version__, prog_name="gphotos")
@click.pass_context
def cli(ctx):
    ctx.ensure_object(dict)
    ctx.obj["config"] = ConfigManager()
    if ctx.invoked_subcommand is None:
        _show_status(ctx.obj["config"])


@cli.command()
@click.pass_context
def status(ctx):
    """Show offline account, config, last run, and resume status."""
    config: ConfigManager = ctx.obj["config"]
    _show_status(config)


@cli.command()
def version():
    click.echo(f"gphotos-py v{__version__}")


@cli.group()
def creds():
    pass


@creds.command("list")
@click.pass_context
def creds_list(ctx):
    config: ConfigManager = ctx.obj["config"]
    if not config.config.credentials:
        click.echo("No credentials stored.")
        return

    table = Table(show_header=True)
    table.add_column("Email", no_wrap=True)
    table.add_column("Active")
    table.add_column("Token Present")
    table.add_column("Service", overflow="fold")
    table.add_column("Last Used", overflow="fold")

    active_email = config.config.selected_email.lower()
    for c in config.config.credentials:
        is_active = "yes" if c.email.lower() == active_email else ""
        token_present = "yes" if c.has_token() else "no"
        service = c.effective_service() or "-"
        last_used = c.last_used or "never"
        table.add_row(c.email, is_active, token_present, service, last_used)

    Console().print(table)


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
    config: ConfigManager = ctx.obj["config"]

    if auth_string:
        click.echo(
            "Warning: passing auth string as a positional argument exposes it in "
            "shell history and process listings. Omit it or use --stdin instead.",
            err=True,
        )

    if stdin:
        auth_string = sys.stdin.read().strip()
    elif not auth_string:
        env_auth = os.environ.get("GP_AUTH_DATA", "").strip()
        if env_auth:
            auth_string = env_auth
        else:
            auth_string = click.prompt(
                "Auth string", hide_input=True, default="", show_default=False
            )

    try:
        cred = config.add_credential(auth_string)
    except ValueError as e:
        click.echo(f"Error: {e}", err=True)
        ctx.exit(EXIT_CRED_ERROR)
        return

    click.echo(f"Added credential for {cred.email}")
    if not config.config.selected_email:
        config.set_active(cred.email)
        click.echo("Set as active")


@creds.command("remove")
@click.argument("email")
@click.option("-y", "--yes", is_flag=True, help="Skip confirmation prompt")
@click.pass_context
def creds_remove(ctx, email, yes):
    config: ConfigManager = ctx.obj["config"]
    cred = config.get_credential(email)
    if cred is None:
        click.echo(f"No credential matching '{email}'. Nothing removed.", err=True)
        _print_available_accounts(config)
        ctx.exit(EXIT_CRED_ERROR)
        return

    if not yes:
        click.confirm(f"Remove credential for {cred.email}?", abort=True)

    if config.remove_credential(cred.email):
        click.echo(f"Removed credential for {cred.email}")
    else:
        click.echo(f"No credential matching '{email}'. Nothing removed.", err=True)
        ctx.exit(EXIT_CRED_ERROR)


@creds.command("set")
@click.argument("email")
@click.pass_context
def creds_set(ctx, email):
    config: ConfigManager = ctx.obj["config"]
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
@click.pass_context
def config_show(ctx):
    """Show configuration settings and file paths."""
    config: ConfigManager = ctx.obj["config"]
    cache = UploadCache()
    settings = config.settings_dict()

    click.echo(f"Config file: {config.config_path}")
    click.echo(f"Last run file: {config.last_run_path}")
    click.echo(f"Resume cache file: {cache.path}")
    click.echo("")
    for key in CONFIG_KEYS:
        val = settings[key]
        if key == "threads" and val == "0":
            display = "0 (auto)"
        elif not val:
            display = "(none)"
        else:
            display = val
        click.echo(f"  {key}: {display}")


@config_group.command("get")
@click.argument("key")
@click.pass_context
def config_get(ctx, key):
    """Get a configuration setting value."""
    config: ConfigManager = ctx.obj["config"]
    try:
        val = config.get_setting(key)
    except KeyError as e:
        click.echo(f"Error: {e.args[0]}", err=True)
        ctx.exit(2)
        return
    click.echo(val)


@config_group.command("set")
@click.argument("key")
@click.argument("value")
@click.pass_context
def config_set(ctx, key, value):
    """Validate and update a configuration setting."""
    config: ConfigManager = ctx.obj["config"]
    try:
        updated = config.set_setting(key, value)
    except KeyError as e:
        click.echo(f"Error: {e.args[0]}", err=True)
        ctx.exit(2)
        return
    except ValueError as e:
        click.echo(f"Error: {e}", err=True)
        if key.strip().lower() == "account":
            _print_available_accounts(config)
            ctx.exit(EXIT_CRED_ERROR)
        else:
            ctx.exit(2)
        return

    click.echo(f"Set {key.strip().lower()} = {updated or '(none)'}")
    click.echo(f"Saved to {config.config_path}")


def _print_preflight(upload_plan: UploadPlan, err: bool) -> None:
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
        for issue in upload_plan.issues:
            click.echo(f"    [{issue.kind}] {issue.path}: {issue.message}", err=err)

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
        parts.extend(["--proxy", shlex.quote(proxy)])
    if sort_size:
        parts.append("--sort-size")
    parts.extend(shlex.quote(p) for p in paths)
    return " ".join(parts)


def _print_final_report(
    run_result: RunResult,
    upload_plan: UploadPlan,
    json_output: bool,
) -> None:
    console = Console(stderr=json_output)
    table = Table(title="Upload Report", show_header=True)
    table.add_column("Path", overflow="fold")
    table.add_column("Status", no_wrap=True)
    table.add_column("Media Key", overflow="fold")
    table.add_column("Delete", no_wrap=True)
    table.add_column("Reason", overflow="fold")

    for r in run_result.results:
        if upload_plan.delete_policy == DeletePolicy.DELETE_VERIFIED:
            delete_col = "deleted" if r.deleted else "kept"
        else:
            delete_col = "-"
        reason_parts = [r.reason] if r.reason else []
        if r.delete_reason and r.delete_reason not in reason_parts:
            reason_parts.append(r.delete_reason)
        reason_col = "; ".join(reason_parts) or "-"
        table.add_row(r.path, r.status, r.media_key or "-", delete_col, reason_col)

    console.print(table)

    s = run_result.summary
    click.echo(
        f"Totals: {s.uploaded} uploaded, {s.skipped} skipped, {s.failed} failed, "
        f"{s.cancelled} cancelled, {s.deleted} deleted | "
        f"{format_size(s.total_bytes)} | {s.elapsed_seconds:.2f}s",
        err=json_output,
    )

    if upload_plan.delete_policy == DeletePolicy.DELETE_VERIFIED:
        deleted_items = [r for r in run_result.results if r.deleted]
        kept_items = [r for r in run_result.results if not r.deleted]
        click.echo("Delete report:", err=json_output)
        for r in deleted_items:
            click.echo(f"  DELETED: {r.path} ({r.delete_reason})", err=json_output)
        for r in kept_items:
            click.echo(
                f"  KEPT: {r.path} ({r.delete_reason or 'not deleted'})",
                err=json_output,
            )

    if s.album_errors:
        for err_msg in s.album_errors:
            click.echo(f"Album error: {err_msg}", err=True)


def _save_last_run(config: ConfigManager, run_result: RunResult) -> None:
    s = run_result.summary
    if run_result.cancelled:
        run_status = "cancelled"
    elif s.failed > 0:
        run_status = "completed_with_errors"
    else:
        run_status = "completed"
    config.save_last_run(
        {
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
    )


def _plan_to_dict(upload_plan: UploadPlan) -> dict:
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


def _run_result_to_dict(run_result: RunResult) -> dict:
    s = run_result.summary
    return {
        "total": s.total_files,
        "uploaded": s.uploaded,
        "skipped": s.skipped,
        "failed": s.failed,
        "cancelled": s.cancelled,
        "deleted": s.deleted,
        "total_bytes": s.total_bytes,
        "elapsed_seconds": round(s.elapsed_seconds, 3),
        "was_cancelled": run_result.cancelled,
        "succeeded": s.uploaded + s.skipped,
        "results": [
            {
                "path": r.path,
                "success": r.status in ("uploaded", "skipped"),
                "status": r.status,
                "media_key": r.media_key,
                "reason": r.reason,
                "deleted": r.deleted,
                "delete_reason": r.delete_reason,
                "error_code": r.error_code,
                "error": r.error,
            }
            for r in run_result.results
        ],
    }


@cli.command()
@click.argument("paths", nargs=-1, required=True)
@click.option("-r", "--recursive", is_flag=True, default=None, help="Scan directories recursively")
@click.option("-t", "--threads", default=None, type=int, help="Upload threads (0=auto-detect, default: auto)")
@click.option("-f", "--force", is_flag=True, default=None, help="Upload even if file exists")
@click.option("-d", "--delete", is_flag=True, default=None, help="Delete file after verified upload/match")
@click.option("-a", "--album", default="", help="Add to album (use AUTO for folder-based)")
@click.option("--account", default="", help="Account email to use (defaults to active account)")
@click.option("--saver", is_flag=True, default=None, help="Storage saver mode (mimics Pixel 2)")
@click.option("--quota", is_flag=True, default=None, help="Use storage quota (mimics Pixel 8)")
@click.option("--proxy", default=None, help="HTTP proxy URL")
@click.option("--json", "json_output", is_flag=True, help="Output JSON summary")
@click.option("--sort-size", is_flag=True, help="Process largest files first")
@click.option("-y", "--yes", is_flag=True, help="Skip confirmation prompts")
@click.option("--dry-run", is_flag=True, help="Show plan and exit without network calls or deletions")
@click.pass_context
def upload(
    ctx, paths, recursive, threads, force, delete, album, account,
    saver, quota, proxy, json_output, sort_size, yes, dry_run,
):
    config: ConfigManager = ctx.obj["config"]
    if not config.config.credentials:
        click.echo("No credentials found. Add one with: gpic creds add", err=True)
        ctx.exit(EXIT_CRED_ERROR)
        return

    if account:
        upload_cred = config.get_credential(account)
        if not upload_cred:
            click.echo(f"No credential matching '{account}'", err=True)
            _print_available_accounts(config)
            ctx.exit(EXIT_CRED_ERROR)
            return
    else:
        if not config.config.selected_email:
            click.echo("No active credential. Add one with: gpic creds add", err=True)
            ctx.exit(EXIT_CRED_ERROR)
            return
        upload_cred = config.get_credential(config.config.selected_email)
        if not upload_cred:
            click.echo(f"Active credential '{config.config.selected_email}' not found", err=True)
            _print_available_accounts(config)
            ctx.exit(EXIT_CRED_ERROR)
            return

    eff_recursive = config.config.recursive if recursive is None else recursive
    eff_threads = config.config.upload_threads if threads is None else threads
    if eff_threads < 0:
        click.echo("Error: --threads must be 0 (auto) or positive.", err=True)
        ctx.exit(EXIT_INPUT_ERROR)
        return
    eff_force = config.config.force_upload if force is None else force
    eff_delete = config.config.delete_after_upload if delete is None else delete
    if saver is None and quota is None:
        eff_saver = config.config.saver_mode
        eff_quota = config.config.use_quota
    else:
        eff_saver = bool(saver)
        eff_quota = bool(quota)
    eff_proxy = config.config.proxy if proxy is None else proxy
    delete_policy = DeletePolicy.DELETE_VERIFIED if eff_delete else DeletePolicy.KEEP

    scan_result = core_scan(list(paths), recursive=eff_recursive)
    if not scan_result.files:
        click.echo("Error: No runnable files found to upload.", err=True)
        for issue in scan_result.issues:
            click.echo(f"  [{issue.kind}] {issue.path}: {issue.message}", err=True)
        ctx.exit(EXIT_INPUT_ERROR)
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
    )
    upload_plan = core_plan(
        scan_result,
        options,
        upload_cred,
        auto_threads_fn=UploadManager.auto_threads,
    )

    _print_preflight(upload_plan, err=json_output)

    if sort_size:
        click.echo("Sorting: largest files first", err=json_output)

    if dry_run:
        click.echo(
            "Dry run: no network requests made, no files uploaded or deleted.",
            err=json_output,
        )
        if json_output:
            click.echo(json.dumps(_plan_to_dict(upload_plan), indent=2))
        return

    if delete_policy == DeletePolicy.DELETE_VERIFIED and not yes:
        click.confirm(
            f"Delete {upload_plan.total_files} local file(s) after verified upload or exact SHA-1 match?",
            default=False,
            abort=True,
            err=json_output,
        )
    elif not yes and _is_interactive_tty():
        click.confirm("Proceed with upload?", default=True, abort=True, err=json_output)

    config.mark_used(upload_cred.email)

    cancel_token = CancelToken()
    sigint_count = 0
    previous_sigint = signal.getsignal(signal.SIGINT)

    def _on_sigint(sig, frame):
        nonlocal sigint_count
        sigint_count += 1
        if sigint_count > 1:
            sys.stderr.write("\nForce quitting...\n")
            os._exit(1)
        sys.stderr.write("\nCancelling... (press Ctrl+C again to force quit)\n")
        cancel_token.cancel()

    signal.signal(signal.SIGINT, _on_sigint)

    tracker = ProgressTracker()
    for pf in upload_plan.files:
        tracker.add_file(pf.path, pf.size_bytes)

    display_console = Console(stderr=json_output)
    try:
        with RichUploadDisplay(
            tracker,
            upload_plan.total_files,
            upload_plan.total_bytes,
            console=display_console,
        ) as display:
            def _observer(event: object) -> None:
                if isinstance(event, CoreFileProgress):
                    display.update_file(event)
                elif isinstance(event, FileResult):
                    if event.status == "uploaded":
                        tracker.completed += 1
                    elif event.status == "skipped":
                        tracker.skipped += 1
                    elif event.status in ("failed", "cancelled"):
                        tracker.failed += 1

            run_result = core_run(
                upload_plan,
                observer=_observer,
                cancel_token=cancel_token,
                manager_cls=UploadManager,
            )
    finally:
        signal.signal(signal.SIGINT, previous_sigint)

    _save_last_run(config, run_result)
    _print_final_report(run_result, upload_plan, json_output=json_output)

    if run_result.cancelled:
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
        click.echo("", err=json_output)
        click.echo("Upload interrupted by user (partial results above).", err=json_output)
        click.echo(f"Resume state path: {cache.path}", err=json_output)
        click.echo(f"Resume command: {resume_cmd}", err=json_output)

    if json_output:
        click.echo(json.dumps(_run_result_to_dict(run_result), indent=2))

    if run_result.cancelled:
        ctx.exit(EXIT_CANCELLED)
    elif run_result.summary.failed > 0:
        ctx.exit(1)
