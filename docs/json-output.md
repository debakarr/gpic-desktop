# GPic JSON Output & Exit Codes (`schema_version: 1`)

This document describes the machine-readable JSON output formats, NDJSON event stream, stream separation rules, and exit codes for `gpic`.

## Stream Separation

When `--json` or `--json-lines` is passed:

- **`stdout`** receives machine-readable JSON only (`--json` emits exactly one JSON document; `--json-lines` emits one JSON object per line).
- **`stderr`** receives all human-readable output: preflight summaries, progress updates, confirmation prompts, warnings, final tables, and error text.
- No human text precedes or follows the JSON document on `stdout`, even on usage errors, authentication failures, missing/empty inputs, partial failures, total failures, or cancellation.
- When `stdout` is not a TTY or `--no-color` (or `NO_COLOR`) is set, `rich.Live` is disabled automatically and clean ANSI-free line updates are emitted instead.
- `--quiet` (`-q`) suppresses progress, preflight, and summary tables; errors still go to `stderr`.

## Exit Codes

| Code | Meaning | Typical cause |
| --- | --- | --- |
| `0` | Success | Command completed with zero failed files (`ok: true`) |
| `2` | Usage error | Invalid CLI flags, invalid `-t/--threads`, `--json` + `--json-lines` together, unknown `config get` key, or unwritable `--log-file` |
| `3` | Authentication / authorization error | Missing/unknown/inactive credentials, invalid auth string, or all files failed with `AUTH_ERROR` |
| `4` | No runnable files | Input paths do not exist, are unreadable, or contain no supported media files |
| `5` | Partial failure | At least one file uploaded or skipped, and at least one file failed |
| `6` | All runnable files failed | Zero files uploaded/skipped and one or more files failed |
| `130` | Cancelled | Interrupted by user (`SIGINT`) or declined confirmation |

---

## `gpic upload --json`

Emits a single JSON document with `schema_version: 1`:

```json
{
  "schema_version": 1,
  "command": "upload",
  "ok": false,
  "started_at": "2026-12-01T12:00:00Z",
  "duration_ms": 12345,
  "account": "user@example.com",
  "totals": {
    "total": 10,
    "uploaded": 8,
    "skipped": 1,
    "failed": 1,
    "cancelled": 0,
    "deleted": 0,
    "bytes": 123456
  },
  "results": [
    {
      "path": "/abs/path/a.jpg",
      "status": "uploaded",
      "media_key": "AF1Qip...",
      "deleted": false,
      "reason": "Uploaded",
      "error": null
    }
  ],
  "error": {
    "code": "partial_failure",
    "message": "1 of 10 file(s) failed to upload.",
    "hint": "Inspect per-file errors in 'results' and retry failed files."
  }
}
```

### Fields

- `schema_version` (`int`): Currently `1`.
- `command` (`string`): `"upload"`.
- `ok` (`bool`): `true` when exit code is `0`, `false` otherwise.
- `started_at` (`string`): UTC ISO-8601 timestamp (`YYYY-MM-DDTHH:MM:SSZ`).
- `duration_ms` (`int`): Elapsed wall time in milliseconds.
- `account` (`string | null`): Email address of the account used, or `null` if unresolved.
- `totals` (`object`):
  - `total` (`int`): Runnable file count.
  - `uploaded` (`int`): Files newly uploaded.
  - `skipped` (`int`): Files skipped (already in library).
  - `failed` (`int`): Files that failed.
  - `cancelled` (`int`): Files cancelled before completion.
  - `deleted` (`int`): Local files safely deleted after verification.
  - `bytes` (`int`): Total bytes across runnable files.
- `results` (`array[object]`): Per-file outcomes (always complete in `--json` mode; terminal table output caps `uploaded`/`skipped` rows at 25 unless `--all` / `-v` / `--verbose` is passed):
  - `path` (`string`): Absolute path of the file.
  - `status` (`string`): `"uploaded"`, `"skipped"`, `"failed"`, or `"cancelled"`.
  - `media_key` (`string | null`): Google Photos media key when available.
  - `deleted` (`bool`): Whether the local file was deleted.
  - `reason` (`string | null`): Human-readable outcome reason.
  - `error` (`string | null`): Error message on failure/cancellation (secrets redacted).
- `error` (`object | null`): `null` when `ok` is `true`; otherwise:
  - `code` (`string`): `"usage_error"`, `"auth_error"`, `"no_runnable_files"`, `"partial_failure"`, `"all_failed"`, or `"cancelled"`.
  - `message` (`string`): Summary of the failure.
  - `hint` (`string | null`): Suggested next action.
- `dry_run` (`bool`, optional): Present and `true` when `--dry-run` is used, accompanied by `plan` (roots, scan issues, planned files, threads, quality, album mode, delete policy).

---

## `gpic upload --json-lines` & `--log-file PATH`

`--json-lines` writes newline-delimited JSON (NDJSON) event objects to `stdout`. `--log-file PATH` appends the exact same NDJSON event objects to `PATH`. Secrets (`Token`, `androidId`, `Bearer` tokens, full auth strings, proxy passwords) are always redacted.

Every event shares common fields:

```json
{
  "schema_version": 1,
  "timestamp": "2026-12-01T12:00:00Z",
  "event": "<event_type>"
}
```

### Event Types

- **`run_start`**: `command`, `account`, `total_files`, `total_bytes`, `threads`, `dry_run`.
- **`scan_issue`**: `kind` (`"missing" | "unreadable" | "unsupported"`), `code`, `path`, `message`.
- **`file_progress`**: `path`, `file_name`, `status`, `bytes_uploaded`, `total_bytes`, `attempt`, `message`.
- **`file_result`**: `path`, `status`, `media_key`, `deleted`, `reason`, `error_code`, `error`.
- **`error`**: `code`, `message`, optional `path`/`recoverable`/`hint`.
- **`run_end`**: `command`, `ok`, `exit_code`, `duration_ms`, `account`, `totals`, `error`, `dry_run`.

---

## `gpic creds list --json`

Never includes `Token`, `androidId`, or full auth strings.

```json
{
  "schema_version": 1,
  "command": "creds list",
  "ok": true,
  "active_account": "alice@example.com",
  "credentials": [
    {
      "email": "alice@example.com",
      "active": true,
      "token_present": true,
      "service": "oauth2:https://www.googleapis.com/auth/photos.native",
      "last_used": "2026-12-01T10:00:00+00:00"
    }
  ]
}
```

---

## `gpic config get KEY --json`

Success (exit `0`):

```json
{
  "schema_version": 1,
  "command": "config get",
  "ok": true,
  "key": "threads",
  "value": "0"
}
```

Unknown key (exit `2`):

```json
{
  "schema_version": 1,
  "command": "config get",
  "ok": false,
  "key": "unknown",
  "value": null,
  "error": {
    "code": "usage_error",
    "message": "Unknown config key 'unknown'. Valid keys: account, threads, recursive, quality, proxy, delete",
    "hint": "Run 'gpic config show' to list valid keys."
  }
}
```

---

## `gpic config show --json`

Returns all persisted configuration defaults with proxy credentials redacted. Value strings match `gpic config get KEY --json`.

```json
{
  "schema_version": 1,
  "command": "config show",
  "ok": true,
  "config_path": "/path/to/config.json",
  "values": {
    "account": "alice@example.com",
    "threads": "0",
    "recursive": "false",
    "quality": "original",
    "proxy": "http://[REDACTED]:[REDACTED]@proxy.local:8080",
    "delete": "keep"
  }
}
```

---

## `gpic status --json`

Offline summary of active account, config/cache paths, last run, and resumable session count (never includes tokens or `androidId`).

```json
{
  "schema_version": 1,
  "command": "status",
  "ok": true,
  "active_account": "alice@example.com",
  "accounts_count": 1,
  "config_path": "/path/to/config.json",
  "last_run_path": "/path/to/last_run.json",
  "last_run": null,
  "resumable_sessions": 0,
  "resume_cache_path": "/path/to/upload_cache.json"
}
```

---

## `gpic history [--limit N] --json`

Returns up to `N` recent runs (default `20`) from `run_history.json` (falling back to `last_run.json` when no history entries exist yet). Entries include sanitized keys only and never contain tokens, `androidId`, or proxy credentials.

```json
{
  "schema_version": 1,
  "command": "history",
  "ok": true,
  "history_path": "/path/to/run_history.json",
  "entries": [
    {
      "timestamp": "2026-12-01T10:00:00+00:00",
      "account_email": "alice@example.com",
      "total_files": 10,
      "uploaded": 8,
      "skipped": 1,
      "failed": 1,
      "cancelled": 0,
      "deleted": 0,
      "total_bytes": 123456,
      "elapsed_seconds": 4.25,
      "status": "completed_with_errors",
      "roots": ["/abs/path/DCIM"],
      "failed_paths": ["/abs/path/DCIM/bad.jpg"],
      "output_dir": "/abs/path/DCIM"
    }
  ]
}
```

---

## `gpic doctor --json`

Runs offline diagnostics (`config_file`, `config_permissions`, `accounts`, `resume_cache`, `tui_dependency`) and an optional `--online` auth-exchange probe (`online_auth`). Exits `0` when zero checks have `status: "error"`, or non-zero (`2`, `3`, or `6`) otherwise.

```json
{
  "schema_version": 1,
  "command": "doctor",
  "ok": true,
  "online": false,
  "checks": [
    {
      "name": "config_file",
      "status": "ok",
      "message": "Loaded /path/to/config.json",
      "hint": null
    }
  ],
  "summary": {
    "ok": 5,
    "warn": 0,
    "error": 0
  },
  "error": null
}
```

---

## `gpic version --json`

```json
{
  "schema_version": 1,
  "command": "version",
  "ok": true,
  "name": "gpic",
  "version": "0.3.0"
}
```
