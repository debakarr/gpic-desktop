# Changelog

All notable changes to `gpic` (`debakarr/gpic-desktop`) are documented in this file.

This project follows [Semantic Versioning](https://semver.org/). Protocol wire schemas, error codes, and conformance fixtures are versioned independently in [`debakarr/gpic-core`](https://github.com/debakarr/gpic-core) using `core-vN` tags and pinned via `core.version`.

## [0.7.0] - 2026-12-23

### Improved
- **Native macOS App (`GPic.app`) — Mintday Pastel Bento UI & Spring Motion**:
  - Bundled custom 2.5D Nano Banana 3 spot art (`spot_vault.png`, `spot_camera.png`) into `GPic.app/Contents/Resources/` and added adaptive Light/Dark Mintday bento tokens (Sage-Mint hero, Sky-Blue rhythm, Warm-Peach external drive, Deep Forest Charcoal / Sage CTA).
  - **Plan Inspector:** Sage-Mint `UPLOAD PLAN` bento hero card with `spot_vault` and rolling `.contentTransition(.numericText())` counts, Warm-Peach `EXTERNAL DRIVE` callout card with `spot_camera` and inline local staging toggle when `/Volumes/...` media is queued, and Deep Forest Charcoal sticky CTA pill.
  - **Transfers View:** Deep forest Sage-Mint telemetry hero with 10-segment spring `SegmentedPillMeter`, live `FlyingTransferParticles` (`TimelineView` + `Canvas`) arcing into the 2.5D photo vault, rolling speed/ETA/`%`, and preserved cyan per-file `Staging` progress bars.
  - **History View:** Added interactive Sky-Blue **`YOUR BACKUP RHYTHM`** 7-day capsule bar chart with spring day-halo selection, rolling daily volume/file totals, and day filtering while preserving the stable `HStack` + `Divider` layout.
  - Updated `README.md` screenshots (`mac-hero.png`, `mac-transfers.png`, `mac-history.png`, `mac-accounts-doctor.png`) and verified `minos 14.0, sdk 27.3` linkage + 20/20 Swift tests.

## [0.6.1] - 2026-12-12

### Improved
- **Live Staging Progress Bars (macOS & CLI):** Emits real copied-byte progress during `--stage` local copy + hash (resetting cleanly before upload), renders a cyan per-file staging progress bar (`Staging · X MB / Y MB`) in `GPic.app`'s Transfers view and Rich CLI without distorting overall upload speed or ETA.

## [0.6.0] - 2026-12-12

### Added
- **Single-Pass Local Staging (`--stage` & macOS Inspector Toggle)**:
  - Added `--stage` to `gpic upload` and a **"Stage locally (copy + hash once)"** toggle in `GPic.app`'s Plan Inspector (with automatic external-volume detection hint for `/Volumes/...` drives and USB-C cameras).
  - Reads removable media sequentially (`max_workers=1`) in a single pass—computing SHA-1 while copying 1 MiB chunks to a per-run local SSD staging folder under a rolling 8 GiB budget—then uploads at full multi-threaded speed from local NVMe and cleans up each staged copy immediately after commit or skip.
- **Persistent Hash & Checked Cache (`MediaHashCache`) + Serialized External Hashing**:
  - Persists `(basename, size, mtime_ns) → sha1` and 30-day per-account confirmed `media_key` entries in `media_cache.json` (`0600` permissions) so repeat runs on the same external drive or SD card skip already-backed-up files without re-reading over USB (always performing a live remote check when `-d/--delete` is enabled).
  - Automatically serializes direct hashing (`max_workers=1`) when inputs reside on external/removable volumes to eliminate USB/SD seek thrashing even when `--stage` is off.

### Fixed
- Fixed `_drain_uploads` in `gphotos/upload.py` mutating a local reference instead of removing completed futures in-place, which could append a fast-completing `UploadResult` twice.

## [0.5.0] - 2026-12-10

### Improved
- **Native macOS App (`GPic.app`) — Nano Banana 3 Tahoe Redesign**:
  - **Plan Inspector:** Added a 3-column summary metric card (`Files`, `Total Size`, `Threads`), full-width edge-to-edge `Target Account` / `Quality` / `Albums` pickers, inline `Auto threads` toggle row, and a sticky frosted `.regularMaterial` bottom CTA footer with GPic's indigo-to-sapphire-to-emerald brand gradient (switching to destructive red `Review & Upload…` when `Delete after upload` is enabled).
  - **Queue Grid & RAW Previews:** Added inline media-type filter chips (`All`, `Photos`, `RAW`, `Videos`) with live counts, hover elevation and top-left selection checkmarks, dark frosted corner badges, brand-gradient drop canvas, and real RAW/DNG thumbnail rendering via `CGImageSource` with `QLThumbnailGenerator` fallback.
  - **Sidebar & Transfers:** Added an elevated bottom `SidebarAccountPill` with emerald verified indicator, sapphire-tinted toolbar upload action, and brand-gradient progress tracks across overall and per-file transfer bars.
  - Regenerated macOS README screenshots (`docs/images/mac-hero.png`, `mac-transfers.png`, `mac-accounts-doctor.png`) and verified `minos 14.0, sdk 27.2` linkage + 20/20 Swift core tests.

## [0.4.1] - 2026-12-10

### Changed
- **Refreshed GPic Brand Icon (Nano Banana 3)**:
  - Replaced `docs/images/gpic-icon.svg` with a 1024×1024 transparent RGBA Liquid Glass squircle icon (`docs/images/gpic-icon.png`), shared across `gpic-desktop`, `gpic-android`, and `gpic-core`.
  - Updated `macos/scripts/build_app.sh` to generate multi-resolution `GPic.icns` directly from `docs/images/gpic-icon.png` and updated the macOS Settings About view to render the app bundle icon.

## [0.4.0] - 2026-12-10

### Added
- **Native macOS Application (`GPic.app`)**:
  - Built a native Swift 6 / SwiftUI + AppKit desktop app (`macos/`, design tokens in `macos/DESIGN.md`) coexisting alongside the CLI and interactive Textual TUI (`gpic tui`).
  - Features translucent `NavigationSplitView` sidebar (`Queue`, `Transfers`, `History`, `Accounts`, `Diagnostics`), unified toolbar with search, collapsible right Plan Inspector (`Original` / `Saver` / `Quota`, auto/custom threads, `-r` subfolders, albums, safe delete), thumbnail grid/table with `Space` Quick Look, live NDJSON transfer telemetry (speed, ETA, filter chips, recovery hints), masked `SecureField` account onboarding (`--stdin`), `gpic doctor` panel, native `Settings` (`⌘,`), `MenuBarExtra`, `NSOpenPanel`, and Finder/Dock drag-and-drop.
  - Added `./macos/scripts/build_app.sh` to build, bundle `GPic.icns` + `Info.plist`, link against the active host macOS SDK (deployment target macOS 14.0), and ad-hoc codesign `macos/build/GPic.app`, plus `GPicCore` unit test suite (20 tests).
- **CLI Bridge Commands**:
  - Added `gpic history [--limit N] [--json]`, `gpic config show --json`, and `gpic ui [PATHS...]` (discovers `GPIC_APP_PATH`, `/Applications/GPic.app`, `~/Applications/GPic.app`, or `macos/build/GPic.app`).

### Fixed
- **macOS 26/27 Inspector Hit-Testing & History Tab Stability**:
  - Linked `GPic.app` against the active macOS SDK via `-Xlinker -platform_version` in `build_app.sh` so SwiftPM no longer stamps `LC_BUILD_VERSION.sdk = 14.0`, fixing the AppKit legacy `ScrollView` clip-view double-offset that shifted inspector checkbox targets and blocked clicks on the first segment (`Original` / `None`).
  - Replaced nested `HSplitView` inside `HistoryView` with `HStack` + `Divider` to prevent an AppKit Auto Layout update-constraints loop crash when switching from `Queue` to `History`.

## [0.3.1] - 2026-12-04

### Improved
- **CLI & `RichUploadDisplay` UX**:
  - Track newly transferred bytes for live speed and ETA, escape Rich markup in filenames and `[retry N]` tags, key file progress bars by full path, repaint on completion, and scale filename columns dynamically at 80 cols.
  - Added `gpic doctor` (`--online`, `--json`), upgraded offline `gpic status` (account scope & `0600` config checks, overrides, retry hints), capped large final/preflight reports with `--all`/`-v`, added `CoreErrorCode` recovery hints, and classified `/auth` HTTP 403 `BadAuthentication` as `auth_invalid`.
  - Redacted `--proxy` credentials in cancel resume commands, fixed `\b` help docstrings, guarded corrupt `config.json` on `--help`/`version`, unified exit code `130` on declined confirm & double-SIGINT, rejected `--saver`+`--quota`, and expanded `~` in `core.scan()`.
- **Textual TUI Overhaul**:
  - Fixed `#plan-quality` collapse, `80x24` Run/Queue button clipping, full-width progress bar, and footer truncation; restored `Tab`/`Shift+Tab` focus and safe `Keep Files`/`Cancel` default modal focus; switched tabs via `1–5`/`[`/`]`; removed global `Space` hijack.
  - Added `DirectoryTree` browse modal (`b`), off-thread scanning, live byte speed/ETA ticker, search & filter counts, inline account validation + remove confirmation, and selected-row History retry.
- **Documentation**: Updated `README.md` and recaptured CLI/TUI SVG screenshots.

## [0.3.0] - 2026-12-02

### Added
- **Redesigned Documentation & Real Captured Visuals**:
  - Added custom vector project icon (`docs/images/gpic-icon.svg`) and real captured dark-theme CLI & Textual TUI SVG screenshots (`tui-hero.svg`, `tui-run.svg`, `cli-status-preflight.svg`, `cli-report.svg`, `cli-json.svg`).
  - Rewrote `README.md` with feature showcase, automation command reference, exit-code matrix, installation/quick-start instructions, security overview, and companion `gpic-android` / `gpic-core` links.
- **Release Packaging**:
  - Published versioned `0.3.0` wheel (`.whl`) and source distribution (`.tar.gz`) release artifacts on GitHub Releases.

## [0.2.0] - 2026-12-02

### Added
- **Shared Protocol Contract (`gpic-core@core-v1`)**:
  - Pinned `core.version` to `core-v1`, synced canonical `protos/*.proto`, `contract/spec/PROTOCOL.md`, and 7 language-neutral JSON conformance fixtures in `contract/fixtures/`.
  - Added `docs/architecture/0001-shared-core-strategy.md` (ADR documenting Option C contract-only sharing, naming, versioning, CI, and private/public mirror trade-offs).
  - Added `scripts/check_core_sync.py` to verify byte-for-byte parity with `debakarr/gpic-core@core-v1` (local checkout or GitHub tag archive).
  - Added `tests/test_conformance.py` executing all `contract/fixtures/*.json` fixtures against `gphotos` without Click/Rich dependencies.
  - Added `.github/workflows/ci.yml` running core-only tests (without Click/Rich), full `pytest`, core sync verification, and `uv build` wheel packaging.
- **Public Core Library API (`gphotos.core`)**:
  - Presentation-free `scan()`, `plan()`, `run()`, typed events (`ScanProgress`, `FileProgress`, `FileResult`, `BatchSummary`, `CoreError`), `CancelToken`, and explicit `DeletePolicy` (`KEEP` / `DELETE_VERIFIED`).
  - Batched `find_media_by_hashes()` and `commit_uploads()` methods on `GooglePhotosAPI` aligned with regenerated `repeated` protobuf schemas.
  - Canonical 9-code error taxonomy (`auth_invalid`, `auth_scope`, `rate_limited`, `upload_expired`, `media_rejected`, `no_media_key`, `network`, `cancelled`, `partial`) and HTTP 429 `Retry-After` / `[10, 20, 40, 60]`s backoff handling.
- **CLI & Scripting UX**:
  - Added `gpic status`, `gpic config show|get|set`, `gpic upload --dry-run`, preflight summaries, and safe `--delete` verification.
  - Added script-friendly `--json`, `--json-lines`, `--log-file`, `--quiet`, `--no-color`, secret redaction, and standardized exit codes (`0`, `2`, `3`, `4`, `5`, `6`, `130`).
- **Interactive TUI (`gpic[tui]`)**:
  - Added optional Textual TUI (`gpic tui`) built directly on `gphotos.core` with queue, plan, live upload progress, accounts, and run history.
- **Credential Hardening**:
  - Hidden-input default prompt, `--stdin` piping, strict `photos.native` validation (rejecting `userinfo.profile`), exact case-insensitive account matching, and secret-free output.

### Deprecation Policy
- Public APIs in `gphotos.core` and JSON output schemas (`schema_version: 1`) remain backwards-compatible within a `0.x` minor series or `1.x` major series.
- Deprecated flags, error aliases, or functions are documented in this changelog at least one minor release before removal.
- Breaking protocol changes in `gpic-core` increment `core-vN` and are adopted explicitly via a `core.version` bump.
