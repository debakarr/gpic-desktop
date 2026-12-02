# ADR 0001: Repository Topology and Shared Core Strategy (`gpic-desktop` & `gpic-android`)

- **Status:** Accepted
- **Date:** 2026-12-02
- **Deciders:** Debakar Roy (`debakarr`)
- **Applies to:** `debakarr/gpic-core`, `debakarr/gpic-desktop`, `debakarr/gpic-android`

---

## Context

GPic currently ships two independent, public implementations of the same reverse-engineered internal Google Photos mobile upload protocol:

1. **`gpic-desktop` (Python 3.10+)**: CLI and optional Textual TUI over a presentation-free `gphotos` core (`gphotos/core.py`, `api.py`, `auth.py`, `upload.py`, `retry.py`, `config.py`, generated `*_pb2.py` protobuf bindings).
2. **`gpic-android` (Kotlin / Android)**: Native Android app (`GooglePhotosApi.kt`, `AuthManager.kt`, `Batcher`, `Pacer`, `UploadManager`, generated Java protobuf classes).

Both clients duplicate the same protocol surface:

- 9 `.proto` schemas (`AddMediaToAlbum`, `CommitToken`, `CommitUpload`, `CommitUploadResponse`, `CreateAlbum`, `CreateAlbumResponse`, `GetUploadToken`, `HashCheck`, `RemoteMatches`);
- endpoints, headers, user-agent strings, and device-spoofing fields (`Pixel XL`, `Pixel 2`, `Pixel 8`);
- master-token to bearer exchange rules and auth-string validation (`photos.native` vs `userinfo.profile`);
- SHA-1 encoding across HTTP headers, protobuf bytes, and hex maps;
- resumable upload probes (`308` + `Range` offset), batch limits (`100` hashes / `20` commits), retry/429 handling;
- error classifications and safe-delete verification rules.

Prior drift was already visible: Android had repeated/batched `HashCheck` and `CommitUpload` schemas, a rate-limit pacer, and stricter auth validation, while desktop still had singular protobuf definitions and divergent error codes.

Because Python cannot import Kotlin and Android cannot bundle CPython without severe size and maintenance penalties, **merging repositories alone does not share runtime code**. The architectural choice is whether to share **runtime code** or **the protocol contract**.

---

## Decision

We adopt **Option C: a separate, public `debakarr/gpic-core` contract repository pinned by immutable `core-vN` tags**.

### Explicit Scope Statement

**Runtime code sharing is explicitly out of scope.** In this architecture, **"shared core" means the protocol contract only**:

- canonical `.proto` schemas (`protos/*.proto`) and pinned code-generation instructions (`protos/README.md`);
- normative wire specification and Python-vs-Kotlin drift matrix (`spec/PROTOCOL.md`);
- canonical 9-code error taxonomy (`auth_invalid`, `auth_scope`, `rate_limited`, `upload_expired`, `media_rejected`, `no_media_key`, `network`, `cancelled`, `partial`);
- language-neutral JSON conformance fixtures (`fixtures/*.json`) with zero real tokens or account data.

Client runtimes remain idiomatic Python in `debakarr/gpic-desktop` and idiomatic Kotlin in `debakarr/gpic-android`. `gpic-core` contains **no UI, CLI, Android, or runtime client code**.

---

## Naming Decision

To eliminate ambiguity across three repositories without breaking installed commands or imports:

| Repository | Role | Package / Artifact |
| --- | --- | --- |
| `debakarr/gpic-core` | Public protocol contract (protos, spec, fixtures) | Tagged `core-vN` (`core-v1`, ...) |
| `debakarr/gpic-desktop` | Python desktop client (CLI, TUI, `gphotos.core` library) | CLI binary `gpic`, Python wheel `gpic`, module `gphotos` |
| `debakarr/gpic-android` | Native Android client | `com.gpic.android` APKs |

The desktop repository uses the name **`gpic-desktop`** (matching references in `gpic-android`), while preserving the `gpic` CLI entry point and `gphotos` import package for backwards compatibility.

---

## Options Considered

### Option A: Separate repos, no shared core (Status Quo) — Rejected

- **Pros:** Zero coordination overhead.
- **Cons:** `.proto` files, error codes, and edge-case fixes continue to diverge silently across Python and Kotlin. No shared conformance suite to catch regressions in both clients.

### Option B: Single Monorepo (`gpic` with `core/`, `cli/`, `android/`) — Rejected

- **Pros:** Atomic cross-client commits, single issue tracker.
- **Cons:** Still two languages with zero runtime sharing; mixes Android SDK/Gradle and Python/uv CI pipelines; couples desktop and Android release tags; breaks existing public repo history/links for whichever repo is merged in.

### Option C: Separate public `gpic-core` contract repo pinned by `core-vN` — **Accepted**

- **Pros:** Single source of truth for `.proto` schemas, protocol invariants, error taxonomy, and conformance fixtures; independent release cadence and focused CI per client; works cleanly with public forks and external contributors; minimal tooling overhead.
- **Cons:** Adds a third repository and a lightweight tag-pin bump step when the wire contract changes; runtime HTTP/concurrency logic still lives in both Python and Kotlin.

### Option D: Kotlin Multiplatform (KMP) Runtime Core — Rejected

- **Pros:** Single Kotlin runtime for Android and JVM desktop.
- **Cons:** Requires rewriting or abandoning the Python CLI/wheel ecosystem and adds heavy KMP networking/IO build complexity. Revisit only if contract sharing fails to contain protocol bugs.

### Option E: Rust Core with UniFFI / JNI Bindings — Rejected

- **Pros:** Single memory-safe runtime across desktop and Android.
- **Cons:** Requires rewriting both clients, cross-compiling across 5 Android ABIs + macOS/Linux/Windows, JNI packaging, and larger APKs. Disproportionate to current project size.

---

## Private vs. Public Core Trade-Off & Mirror Plan

Both `gpic-desktop` and `gpic-android` are **public** repositories. Keeping `gpic-core` **public** is the default decision because:

1. A private core breaks external forks, community PRs, and local contributor builds unless secrets are provisioned everywhere.
2. Both client CIs would need PATs or deploy keys just to validate `.proto` sync and run unit tests.
3. The contract describes an already-public reverse-engineered protocol (`gotohp` / `gpic-desktop` / `gpic-android`) and contains **no secrets, credentials, or user data**.

### If a Private Distribution Is Ever Required (Mirror Plan)

If deployment configuration, internal tooling, or private packages are ever separated into a private repository:

- Keep **only** private operational config or unpublished code in the private repo.
- Publish versioned Python wheels to a private index (e.g., GitHub Packages / private PyPI) and Android artifacts to GitHub Packages Maven with scoped read-only tokens (`GPIC_CORE_TOKEN`) in CI.
- **Maintain a public mirror of the contract (`protos/`, `spec/`, `fixtures/`, `VERSION`)** so public builds and forks continue to compile and pass conformance tests without private credentials.
- Document the exact failure mode when a private token is absent: `401/403` during wheel/package fetch, with a fallback instruction to build against the public contract mirror or `--local-core`.

---

## Ownership, Versioning, Release Cadence & CI

### Ownership & Versioning

- `debakarr/gpic-core` is the sole owner of `protos/*.proto`, `spec/PROTOCOL.md`, and `fixtures/*.json`.
- Releases use immutable tags `core-vN` (`core-v1`, `core-v2`, ...).
  - **Breaking changes** (wire field changes, removed/renamed error codes, tightened invariants) increment `N` (`core-v(N+1)`).
  - **Additive/clarifying changes** may be cut as `core-vN.M` or bundled into the next `core-vN`.
- Every consumer pins an exact tag in a top-level `core.version` file (currently `core-v1`).
- No consumer may maintain divergent edits to synced `.proto` or fixture files.

### CI Enforcement

- **`gpic-desktop` CI** (`.github/workflows/ci.yml`):
  1. Runs core unit & conformance tests in an isolated environment **without Click or Rich** to enforce the presentation-free library boundary.
  2. Runs the full `pytest` suite including `tests/test_conformance.py` (which executes all `contract/fixtures/*.json` cases).
  3. Runs `scripts/check_core_sync.py` to assert `core.version`, `protos/*.proto`, `contract/fixtures/*.json`, and `contract/spec/PROTOCOL.md` match `debakarr/gpic-core@<core.version>` byte-for-byte.
  4. Builds the Python wheel (`uv build`) and verifies clean packaging from the same CI run.
- **`gpic-android` CI**:
  1. Verifies `core.version`, `app/src/main/proto/*.proto`, and `app/src/test/resources/contract/fixtures/*.json` against `debakarr/gpic-core@<core.version>`.
  2. Runs JVM conformance tests (`./gradlew testDebugUnitTest`) executing the same JSON fixtures against the Kotlin implementation.

### Release Cadence

1. Edit schemas/spec/fixtures in `gpic-core`, commit on `main`, tag `core-vN`, push.
2. In `gpic-desktop`: update `core.version`, sync `protos/` and `contract/`, regenerate `gphotos/*_pb2.py{,i}` using pinned `grpcio-tools==1.74.0`, run `scripts/check_core_sync.py` and `pytest`, release desktop `vX.Y.Z`.
3. In `gpic-android`: update `core.version`, sync `app/src/main/proto/` and test fixtures, regenerate Java protos with pinned `protoc 3.21.12`, run `./gradlew testDebugUnitTest`, release Android `vX.Y.Z`.

---

## Migration Plan

1. **Phase 1 (`core-v1` bootstrap):** Create public `debakarr/gpic-core`, land the 9 canonical `.proto` files, `spec/PROTOCOL.md`, and 7 language-neutral JSON fixtures, tag `core-v1`.
2. **Phase 2 (`gpic-desktop` adoption):** Pin `core.version = core-v1`, sync `protos/` and `contract/`, regenerate Python protobufs, align error taxonomy (`gphotos/retry.py`, `api.py`, `upload.py`, `core.py`), add `scripts/check_core_sync.py`, `tests/test_conformance.py`, `CHANGELOG.md`, and CI workflow.
3. **Phase 3 (`gpic-android` adoption — tracked in `gpic-android#9`):** Pin `core.version = core-v1`, sync `app/src/main/proto/` and `app/src/test/resources/contract/fixtures/`, add sync check and Kotlin conformance tests, link this ADR from `gpic-android`.
4. **Re-evaluation trigger:** Only revisit Option D (KMP) or Option E (Rust) if runtime logic duplication causes repeated protocol defects *after* contract conformance testing is active in both repos.
