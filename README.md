<p align="center">
  <img src="docs/images/gpic-icon.svg" alt="gpic-desktop" width="128" height="128">
</p>

<h1 align="center">gpic-desktop</h1>

<p align="center">
  <b>Push photos and videos to Google Photos — fast, resumable, and scriptable.</b><br>
  A cross-platform Python CLI and interactive Textual TUI backed by a presentation-free upload engine and the shared <code>gpic-core</code> protocol contract.
</p>

<p align="center">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white">
  <img alt="Click + Rich + Textual" src="https://img.shields.io/badge/CLI%20%2B%20TUI-Click%20%7C%20Rich%20%7C%20Textual-0f766e?style=flat-square">
  <img alt="Platforms" src="https://img.shields.io/badge/platforms-macOS%20%7C%20Linux%20%7C%20Windows-555?style=flat-square">
  <img alt="Protocol" src="https://img.shields.io/badge/protocol-gpic--core%40core--v1-4f46e5?style=flat-square">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green?style=flat-square">
</p>

<p align="center">
  <a href="#features">Features</a> ·
  <a href="#get-started">Get started</a> ·
  <a href="#built-for-automation">Built for automation</a> ·
  <a href="#downloads">Downloads</a> ·
  <a href="#documentation">Documentation</a> ·
  <a href="https://github.com/debakarr/gpic-android">Android companion</a>
</p>

<p align="center">
  <img src="docs/images/tui-hero.svg" alt="gpic interactive Textual TUI showing offline Plan view with account, album mode, visible quality dropdown, threads, and queued files" width="100%">
</p>

<table>
<tr>
<td width="25%" valign="top">

### One engine
One presentation-free Python engine (`gphotos.core`) aligned with [`gpic-core@core-v1`](https://github.com/debakarr/gpic-core), shared by the CLI, TUI, and automation.

</td>
<td width="25%" valign="top">

### Truthful
Offline `--dry-run` preflight and final reports show exact per-file outcomes, Google Photos media keys, skipped inputs, and error reasons.

</td>
<td width="25%" valign="top">

### Safe by default
Explicit confirmation prompts, verified-only local deletion (`DELETE_VERIFIED`), and automatic secret redaction that never prints tokens.

</td>
<td width="25%" valign="top">

### Script & TUI ready
Strict `--json` and `--json-lines` (`schema_version: 1`) with clean stdout/stderr separation and exit codes, plus an optional Textual TUI.

</td>
</tr>
</table>

## Features

<table>
<tr>
<td width="50%" valign="top">

### Interactive TUI (`gpic tui`)
<img src="docs/images/tui-run.svg" alt="gpic TUI Run pane showing full-width byte progress bar, live filter counts, search box, color-coded statuses, and error recovery hint" width="100%">
<br><sub>Queue, Plan, Run, Accounts, and History tabs built on <code>gphotos.core</code>, with full-width byte progress, live speed/ETA, filter counts, search, inline account validation, safe delete modal, recovery hints, and one-key retry.</sub>

</td>
<td width="50%" valign="top">

### Offline status, preflight & doctor
<img src="docs/images/cli-status-preflight.svg" alt="gpic status, gpic upload --dry-run preflight, and gpic doctor diagnostics output" width="100%">
<br><sub><code>gpic status</code>, <code>gpic upload --dry-run</code>, and <code>gpic doctor</code> inspect account <code>photos.native</code> validity, <code>0600</code> config permissions, resumable sessions, roots, auto-threads, and albums offline (plus optional <code>--online</code> auth probe).</sub>

</td>
</tr>
<tr>
<td width="50%" valign="top">

### Verified upload report
<img src="docs/images/cli-report.svg" alt="gpic final Rich Upload Report table showing semantic-colored uploaded, skipped, failed, and deleted rows with recovery hints" width="100%">
<br><sub>Semantic-colored Rich report table with Google Photos media keys, local delete audit (<code>-d/--delete</code>), deduped recovery hints (<code>BadAuthentication</code>, <code>CoreErrorCode</code>), and capped 25-row summaries (pass <code>--all</code> / <code>-v</code> for all rows).</sub>

</td>
<td width="50%" valign="top">

### Script-ready JSON & credentials
<img src="docs/images/cli-json.svg" alt="gpic creds list table with photos.native service badge, gpic doctor --json, and gpic upload --json output" width="100%">
<br><sub><code>gpic creds list</code> uses semantic status colors and a compact service column without ever leaking tokens or <code>androidId</code>; <code>--json</code> and <code>--json-lines</code> emit <code>schema_version: 1</code> output on <code>stdout</code> while human logs stay on <code>stderr</code>.</sub>

</td>
</tr>
</table>

## Everything in the box

<table>
<tr>
<td width="33%" valign="top">

#### Core Engine
Presentation-free `scan()`, `plan()`, and `run()` APIs with typed progress/result events, `CancelToken`, and conformance tests against `gpic-core@core-v1`.

</td>
<td width="33%" valign="top">

#### Safe Delete Policy
Files are kept by default (`KEEP`). With `-d/--delete`, `DELETE_VERIFIED` requires confirmation and deletes locally only after a verified commit or exact SHA-1 match.

</td>
<td width="33%" valign="top">

#### Resumable & Batched
Large uploads resume from byte offset via `Content-Range` (24-hour cache), batched SHA-1 checks and commits cut round trips, and HTTP 429 honors `Retry-After` backoff.

</td>
</tr>
<tr>
<td width="33%" valign="top">

#### Credential Hardening
Hidden-input default prompt, `--stdin` piping, strict `photos.native` scope validation (rejecting `userinfo.profile`), `0600` config permissions checked by `status`/`doctor`, and secret/proxy redaction everywhere.

</td>
<td width="33%" valign="top">

#### Auto-Detect Threads & Albums
Picks thread concurrency from file sizes (override with `-t`), creates albums by folder (`-a AUTO`) or explicit name, and supports original, `--saver`, and `--quota` profiles.

</td>
<td width="33%" valign="top">

#### Companion Android App
Shares the [`gpic-core`](https://github.com/debakarr/gpic-core) protocol contract with [gpic-android](https://github.com/debakarr/gpic-android) for direct DJI Action 4 USB-C / WiFi and phone uploads.

</td>
</tr>
</table>

## Built for automation

Every command supports predictable exit codes, `--no-color`, `--quiet`, `--log-file`, and machine-readable JSON on `stdout` (with preflight, progress, and tables kept strictly on `stderr`).

```bash
# Offline health check & diagnostics
gpic status
gpic doctor                # add --online to probe auth token exchange

# Preview scan, auto-threads, albums, and skipped inputs without touching the network
gpic upload --dry-run -r -a AUTO ./DJI_Trip

# Upload and show every report row & skipped input (bypasses 25-row / 10-issue cap)
gpic upload --all -r -a AUTO ./DJI_Trip

# Scripted upload with single JSON summary on stdout
gpic upload --json -y -r -a AUTO ./DJI_Trip

# Target a specific stored account and stream NDJSON events to a log file
gpic upload --account backup@example.com --json-lines --log-file ./run.ndjson -y ./Photos

# Inspect accounts without exposing tokens or androidId
gpic creds list --json

# Persist default CLI/TUI preferences
gpic config set threads 4
gpic config set quality original

# Launch the interactive Textual TUI (requires gpic[tui])
gpic tui -r -f -a AUTO ./DJI_Trip
```

| Exit code | Meaning |
|-----------|---------|
| `0` | Success (`ok: true`, zero failed files) |
| `2` | Usage error (invalid flags, invalid `--threads`, conflicting JSON flags, unknown config key) |
| `3` | Authentication or authorization error (missing/invalid credentials or all files failed auth) |
| `4` | No runnable files (missing, unreadable, or unsupported inputs) |
| `5` | Partial failure (some files uploaded or skipped, at least one failed) |
| `6` | All runnable files failed |
| `130` | Cancelled by `Ctrl-C` (`SIGINT`) or declined confirmation |

Failures mapped to `BadAuthentication` or canonical `gpic-core` error codes (`auth_invalid`, `auth_scope`, `rate_limited`, `upload_expired`, `media_rejected`, `no_media_key`, `network`, `cancelled`, `partial`) include actionable recovery hints in CLI reports, JSON envelopes, `gpic doctor`, and TUI Run details. When an upload is cancelled mid-run, the suggested resume command automatically redacts any `--proxy` credentials.

Run `gpic --help` or `gpic upload --help` for every option, and see [docs/json-output.md](docs/json-output.md) for the full `schema_version: 1` JSON and NDJSON specification.

### Interactive TUI controls (`gpic tui`)

The Textual TUI mirrors CLI flags (`-r`, `-t`, `-a`, `--account`, `--saver`, `--quota`, `-f/--force`, `-d/--delete`, `--proxy`) and adds live byte speed & ETA, filter counts (`All`, `Active`, `Done`, `Skipped`, `Failed`), path/filename search, inline `photos.native` credential validation on the Accounts tab, and a safe `ConfirmDeleteModal` (defaulting to Cancel) before any `DELETE_VERIFIED` run.

| Key | Action |
|-----|--------|
| `1`–`5` / `[` `]` | Switch tabs (`Queue`, `Plan`, `Run`, `Accounts`, `History`) |
| `Tab` / `Shift+Tab` | Move focus between fields, buttons, and modals |
| `Esc` | Blur focused input or close active modal |
| `a` / `b` | Focus add-path input / Browse folders (`Queue`) |
| `s` | Start upload (from `Queue` or `Plan`) |
| `c` | Cancel active upload (opens confirmation modal) |
| `r` | Reload failed/cancelled files into `Queue` for retry |
| `?` / `q` | Toggle shortcut help / Quit (confirms if upload active; never deletes on quit) |

## Under the hood

- **Contract-driven protocol.** Protobuf wire schemas, canonical 9-code error taxonomy, and language-neutral conformance fixtures are pinned via `core.version` to [`debakarr/gpic-core@core-v1`](https://github.com/debakarr/gpic-core).
- **Zero-UI core.** `gphotos.core` has no dependency on Click, Rich, or Textual; CI runs core conformance tests in an isolated environment without presentation packages installed.
- **Batched library RPCs & resumable transfer.** Uses SHA-1 dedup (`find_media_by_hashes`), streaming `Content-Range` uploads with 24-hour resume cache, and batched `commit_uploads`.
- **Auto-detect threads.** Adapts concurrency to file sizes (1–2 for GB+ videos, 3–4 for medium media, 5–8 for small/many photos) unless overridden with `-t N`.
- **Stack.** Python 3.10+, Click, httpx, protobuf 5+, Rich, optional Textual (`gpic[tui]`), and pytest.

## Get started

Requires Python 3.10+.

```bash
# Install CLI with uv (recommended)
uv tool install gpic-desktop

# Or include the interactive Textual TUI
uv tool install "gpic-desktop[tui]"

# Or with pip
pip install "gpic-desktop[tui]"
```

### Quick start

1. **Capture a `photos.native` auth string from your Android phone** (Google Photos ReVanced build or rooted device with USB debugging enabled):

```bash
adb logcat -c
adb logcat | grep photos.native
```

Open Google Photos on the phone and copy the full `androidId=...&Email=...&Token=...&service=...photos.native` line (a `userinfo.profile` line will fail with HTTP 403 and is rejected by `gpic`).

2. **Store the credential safely** (prompts with hidden input, or pipe via `--stdin` so it never enters shell history):

```bash
# Hidden prompt (recommended)
gpic creds add

# Or pipe directly from adb logcat
adb logcat -d | grep photos.native | head -n 1 | gpic creds add --stdin
```

3. **Preview and upload:**

```bash
gpic upload --dry-run -r -a AUTO ./DJI_Trip
gpic upload -r -a AUTO ./DJI_Trip
```

### Development & quality gates

```bash
uv sync --extra tui --group dev
uv run pytest -v
uv run python scripts/check_core_sync.py
uv build
```

## Downloads

Prebuilt Python wheel (`.whl`) and source distribution (`.tar.gz`) archives are attached to each [GitHub Release](https://github.com/debakarr/gpic-desktop/releases).

Install directly from a downloaded release artifact:

```bash
pip install gpic_desktop-0.3.1-py3-none-any.whl
# or with TUI extras
pip install "gpic_desktop-0.3.1-py3-none-any.whl[tui]"
```

Build locally from source:

```bash
uv build   # outputs dist/gpic_desktop-0.3.1-py3-none-any.whl and dist/gpic_desktop-0.3.1.tar.gz
```

## Security and privacy

- **No analytics or telemetry.** Talks only to Google Photos endpoints (`android.googleapis.com/auth`, `photos.googleapis.com`, `photosdata-pa.googleapis.com`).
- **Owner-only credential storage.** Credentials live in `config.json` (`~/.config/gpic/config.json` on Linux, `~/Library/Application Support/gpic/config.json` on macOS, `%APPDATA%\gpic\config.json` on Windows) created with `0600` permissions on Unix. Remove credentials on shared machines with `gpic creds remove <email>`.
- **Secret redaction everywhere.** Tokens, `androidId`, `Bearer` headers, full auth strings, and proxy passwords are scrubbed from CLI output, cancel resume commands, TUI tables, JSON envelopes, and `--log-file` NDJSON streams.
- **Unofficial API notice.** `gpic` uses the reverse-engineered internal Google Photos mobile API rather than the official Library API. Google can change or restrict it at any time; use at your own risk.

## Documentation

- [JSON Output & Exit Codes](docs/json-output.md): `schema_version: 1` envelopes, NDJSON event stream, stream separation, and exit codes
- [Shared Core Architecture ADR](docs/architecture/0001-shared-core-strategy.md): contract-only sharing strategy (`gpic-core@core-v1`), versioning, and CI verification
- [Changelog](CHANGELOG.md): release history and deprecation policy
- [`debakarr/gpic-core`](https://github.com/debakarr/gpic-core): canonical protobuf schemas, protocol spec, and conformance fixtures
- [`debakarr/gpic-android`](https://github.com/debakarr/gpic-android): Android companion app for DJI Action 4 & phone uploads

## Credits

Built on the protocol reverse-engineering work of [gotohp](https://github.com/xob0t/gotohp) and [google_photos_mobile_client](https://github.com/xob0t/google_photos_mobile_client) by [xob0t](https://github.com/xob0t).

## License

MIT © 2026 Debakar Roy
