from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from click.testing import CliRunner

import gphotos.cli as cli_mod
import gphotos.rich_display as rich_display_mod
from gphotos import __version__
from gphotos.cli import cli
from gphotos.config import ConfigManager
from gphotos.progress import FileProgress as TrackerFileProgress, ProgressTracker
from gphotos.upload import UploadResult
from gphotos.upload_cache import UploadCache


SECRET_ANDROID_ID = "3f9a1b2c4d5e6f70"
SECRET_TOKEN = "aas_et/AKppIN-SUPER-SECRET-TOKEN-VALUE"
SECRET_BEARER = "ya29.a0SECRET_BEARER_TOKEN_XYZ"
SERVICE_PHOTOS = "oauth2:https://www.googleapis.com/auth/photos.native"
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


def make_auth(email: str = "alice@example.com") -> str:
    return (
        f"androidId={SECRET_ANDROID_ID}"
        f"&Email={email}"
        f"&Token={SECRET_TOKEN}"
        f"&service={SERVICE_PHOTOS}"
    )


def _assert_no_secrets(text: str, *extra: str) -> None:
    for secret in (SECRET_TOKEN, SECRET_ANDROID_ID, SECRET_BEARER, *extra):
        assert secret not in text


@pytest.fixture()
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    cfg_path = tmp_path / "config" / "config.json"
    cache_path = tmp_path / "cache" / "upload_cache.json"
    monkeypatch.setattr(cli_mod, "ConfigManager", lambda: ConfigManager(config_path=cfg_path))
    monkeypatch.setattr(cli_mod, "UploadCache", lambda: UploadCache(cache_path=cache_path))
    return {"cfg_path": cfg_path, "cache_path": cache_path, "tmp_path": tmp_path}


def _seed_account(cfg_path: Path, email: str = "alice@example.com") -> ConfigManager:
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth(email))
    mgr.set_active(email)
    return mgr


def _patch_manager(monkeypatch: pytest.MonkeyPatch, outcomes_fn):
    class FakeManager:
        def __init__(self, **kwargs):
            self._on_event = kwargs["on_event"]
            self.progress = ProgressTracker()
            self.results: list[UploadResult] = []
            self._cancelled = False

        @staticmethod
        def auto_threads(files):
            return 2

        def start(self, paths, files=None):
            outcomes_fn(self, files or [])

        def cancel(self):
            self._cancelled = True
            self._on_event("cancelled", None)

    monkeypatch.setattr(cli_mod, "UploadManager", FakeManager)


# ---------------------------------------------------------------------------
# Version & --help exit code docs
# ---------------------------------------------------------------------------


def test_version_reports_gpic_and_json_schema(runner: CliRunner, isolated_env: dict[str, Path]):
    res_human = runner.invoke(cli, ["version"])
    assert res_human.exit_code == 0
    assert f"gpic v{__version__}" in res_human.stdout
    assert "gphotos-py" not in res_human.stdout

    res_flag = runner.invoke(cli, ["--version"])
    assert res_flag.exit_code == 0
    assert "gpic" in res_flag.stdout
    assert __version__ in res_flag.stdout
    assert "gphotos-py" not in res_flag.stdout

    res_json = runner.invoke(cli, ["version", "--json"])
    assert res_json.exit_code == 0
    assert res_json.stderr == ""
    data = json.loads(res_json.stdout)
    assert data == {
        "schema_version": 1,
        "command": "version",
        "ok": True,
        "name": "gpic",
        "version": __version__,
    }


def test_help_documents_standard_exit_codes(runner: CliRunner):
    for args in (["--help"], ["upload", "--help"]):
        res = runner.invoke(cli, args)
        assert res.exit_code == 0
        for code in ("0", "2", "3", "4", "5", "6", "130"):
            assert code in res.output


# ---------------------------------------------------------------------------
# creds list / config get / status --json + schema snapshots
# ---------------------------------------------------------------------------


def test_creds_list_json_schema_and_no_secrets(runner: CliRunner, isolated_env: dict[str, Path]):
    res_empty = runner.invoke(cli, ["creds", "list", "--json"])
    assert res_empty.exit_code == 0
    empty_doc = json.loads(res_empty.stdout)
    assert empty_doc == {
        "schema_version": 1,
        "command": "creds list",
        "ok": True,
        "active_account": None,
        "credentials": [],
    }

    mgr = _seed_account(isolated_env["cfg_path"], "alice@example.com")
    mgr.add_credential(make_auth("bob@example.com"))
    mgr.mark_used("alice@example.com")

    res = runner.invoke(cli, ["creds", "list", "--json"])
    assert res.exit_code == 0
    assert res.stderr == ""
    doc = json.loads(res.stdout)
    assert set(doc.keys()) == {"schema_version", "command", "ok", "active_account", "credentials"}
    assert doc["schema_version"] == 1
    assert doc["command"] == "creds list"
    assert doc["ok"] is True
    assert doc["active_account"] == "alice@example.com"
    assert len(doc["credentials"]) == 2
    for item in doc["credentials"]:
        assert set(item.keys()) == {"email", "active", "token_present", "service", "last_used"}
        assert isinstance(item["active"], bool)
        assert isinstance(item["token_present"], bool)
    _assert_no_secrets(res.stdout)


def test_config_get_json_schema_valid_and_invalid(runner: CliRunner, isolated_env: dict[str, Path]):
    res_ok = runner.invoke(cli, ["config", "get", "threads", "--json"])
    assert res_ok.exit_code == 0
    assert res_ok.stderr == ""
    doc_ok = json.loads(res_ok.stdout)
    assert doc_ok == {
        "schema_version": 1,
        "command": "config get",
        "ok": True,
        "key": "threads",
        "value": "0",
    }

    res_bad = runner.invoke(cli, ["config", "get", "nonexistent", "--json"])
    assert res_bad.exit_code == 2
    doc_bad = json.loads(res_bad.stdout)
    assert set(doc_bad.keys()) == {"schema_version", "command", "ok", "key", "value", "error"}
    assert doc_bad["schema_version"] == 1
    assert doc_bad["command"] == "config get"
    assert doc_bad["ok"] is False
    assert doc_bad["value"] is None
    assert set(doc_bad["error"].keys()) == {"code", "message", "hint"}
    assert doc_bad["error"]["code"] == "usage_error"


def test_status_json_schema_and_no_secrets(runner: CliRunner, isolated_env: dict[str, Path]):
    mgr = _seed_account(isolated_env["cfg_path"], "alice@example.com")
    mgr.save_last_run(
        {
            "timestamp": "2026-12-01T10:00:00+00:00",
            "account_email": "alice@example.com",
            "total_files": 2,
            "uploaded": 2,
            "skipped": 0,
            "failed": 0,
            "cancelled": 0,
            "deleted": 0,
            "total_bytes": 128,
            "elapsed_seconds": 0.5,
            "status": "completed",
        }
    )
    res = runner.invoke(cli, ["status", "--json"])
    assert res.exit_code == 0
    assert res.stderr == ""
    doc = json.loads(res.stdout)
    assert set(doc.keys()) == {
        "schema_version",
        "command",
        "ok",
        "active_account",
        "accounts_count",
        "config_path",
        "last_run_path",
        "last_run",
        "resumable_sessions",
        "resume_cache_path",
    }
    assert doc["schema_version"] == 1
    assert doc["command"] == "status"
    assert doc["ok"] is True
    assert doc["active_account"] == "alice@example.com"
    assert doc["accounts_count"] == 1
    assert doc["last_run"]["uploaded"] == 2
    _assert_no_secrets(res.stdout)


# ---------------------------------------------------------------------------
# Upload exit codes (0, 2, 3, 4, 5, 6, 130) & --json purity + schema snapshot
# ---------------------------------------------------------------------------


def _assert_upload_envelope_schema(doc: dict, *, expect_ok: bool) -> None:
    expected_keys = {
        "schema_version",
        "command",
        "ok",
        "started_at",
        "duration_ms",
        "account",
        "totals",
        "results",
        "error",
    }
    assert expected_keys.issubset(doc.keys())
    assert doc["schema_version"] == 1
    assert doc["command"] == "upload"
    assert doc["ok"] is expect_ok
    assert isinstance(doc["started_at"], str) and doc["started_at"].endswith("Z")
    assert isinstance(doc["duration_ms"], int) and doc["duration_ms"] >= 0
    assert set(doc["totals"].keys()) == {
        "total",
        "uploaded",
        "skipped",
        "failed",
        "cancelled",
        "deleted",
        "bytes",
    }
    assert isinstance(doc["results"], list)
    for item in doc["results"]:
        assert set(item.keys()) == {"path", "status", "media_key", "deleted", "reason", "error"}
    if expect_ok:
        assert doc["error"] is None
    else:
        assert set(doc["error"].keys()) == {"code", "message", "hint"}
        assert isinstance(doc["error"]["code"], str)
        assert isinstance(doc["error"]["message"], str)


def test_exit_code_0_success_json_purity_with_scan_warnings(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    _seed_account(isolated_env["cfg_path"])
    media_dir = isolated_env["tmp_path"] / "pics"
    media_dir.mkdir()
    img = media_dir / "a.jpg"
    img.write_bytes(b"jpg-bytes")
    ignored = media_dir / "notes.txt"
    ignored.write_text("unsupported warning", encoding="utf-8")

    def run_ok(mgr, files):
        ur = UploadResult(str(img), True, "MK_1", status="uploaded", reason="Uploaded", verification="committed")
        mgr.results.append(ur)
        mgr._on_event("file_result", ur)

    _patch_manager(monkeypatch, run_ok)

    res = runner.invoke(cli, ["upload", "--json", str(media_dir)])
    assert res.exit_code == 0
    doc = json.loads(res.stdout)
    _assert_upload_envelope_schema(doc, expect_ok=True)
    assert doc["account"] == "alice@example.com"
    assert doc["totals"] == {
        "total": 1,
        "uploaded": 1,
        "skipped": 0,
        "failed": 0,
        "cancelled": 0,
        "deleted": 0,
        "bytes": len(b"jpg-bytes"),
    }
    assert doc["results"][0] == {
        "path": str(img),
        "status": "uploaded",
        "media_key": "MK_1",
        "deleted": False,
        "reason": "Uploaded",
        "error": None,
    }
    # Warnings/preflight/report went to stderr, leaving stdout pure JSON
    assert "notes.txt" in res.stderr
    assert "Upload Report" in res.stderr


def test_exit_code_2_usage_errors_emit_valid_json(
    runner: CliRunner, isolated_env: dict[str, Path]
):
    _seed_account(isolated_env["cfg_path"])
    img = isolated_env["tmp_path"] / "a.jpg"
    img.write_bytes(b"abc")

    res_threads = runner.invoke(cli, ["upload", "--json", "-t", "-1", str(img)])
    assert res_threads.exit_code == 2
    doc_t = json.loads(res_threads.stdout)
    _assert_upload_envelope_schema(doc_t, expect_ok=False)
    assert doc_t["error"]["code"] == "usage_error"
    assert res_threads.stderr != ""

    res_conflict = runner.invoke(cli, ["upload", "--json", "--json-lines", str(img)])
    assert res_conflict.exit_code == 2
    doc_c = json.loads(res_conflict.stdout)
    _assert_upload_envelope_schema(doc_c, expect_ok=False)
    assert doc_c["error"]["code"] == "usage_error"


def test_exit_code_3_auth_errors_emit_valid_json(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    img = isolated_env["tmp_path"] / "a.jpg"
    img.write_bytes(b"abc")

    # 1. No credentials at all
    res_no_creds = runner.invoke(cli, ["upload", "--json", str(img)])
    assert res_no_creds.exit_code == 3
    doc1 = json.loads(res_no_creds.stdout)
    _assert_upload_envelope_schema(doc1, expect_ok=False)
    assert doc1["error"]["code"] == "auth_error"
    assert "No credentials" in res_no_creds.stderr

    # 2. Unknown --account
    _seed_account(isolated_env["cfg_path"], "alice@example.com")
    res_bad_acct = runner.invoke(
        cli, ["upload", "--json", "--account", "nobody@example.com", str(img)]
    )
    assert res_bad_acct.exit_code == 3
    doc2 = json.loads(res_bad_acct.stdout)
    _assert_upload_envelope_schema(doc2, expect_ok=False)
    assert doc2["error"]["code"] == "auth_error"

    # 3. All files fail with AUTH_ERROR (401/403 from server)
    def run_auth_fail(mgr, files):
        ur = UploadResult(
            str(img),
            False,
            "",
            error="HTTP 403 Forbidden",
            status="failed",
            reason="HTTP 403 Forbidden",
            error_code="AUTH_ERROR",
        )
        mgr.results.append(ur)
        mgr._on_event("file_result", ur)

    _patch_manager(monkeypatch, run_auth_fail)
    res_403 = runner.invoke(cli, ["upload", "--json", str(img)])
    assert res_403.exit_code == 3
    doc3 = json.loads(res_403.stdout)
    _assert_upload_envelope_schema(doc3, expect_ok=False)
    assert doc3["error"]["code"] == "auth_error"
    assert doc3["totals"]["failed"] == 1


def test_exit_code_4_no_runnable_files_emits_valid_json(
    runner: CliRunner, isolated_env: dict[str, Path]
):
    _seed_account(isolated_env["cfg_path"])
    missing = isolated_env["tmp_path"] / "missing.jpg"
    txt = isolated_env["tmp_path"] / "note.txt"
    txt.write_text("not media", encoding="utf-8")

    res = runner.invoke(cli, ["upload", "--json", str(missing), str(txt)])
    assert res.exit_code == 4
    doc = json.loads(res.stdout)
    _assert_upload_envelope_schema(doc, expect_ok=False)
    assert doc["error"]["code"] == "no_runnable_files"
    assert doc["totals"]["total"] == 0
    assert "No runnable files" in res.stderr


def test_exit_code_5_partial_failure_emits_valid_json(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    _seed_account(isolated_env["cfg_path"])
    p1 = isolated_env["tmp_path"] / "ok.jpg"
    p2 = isolated_env["tmp_path"] / "skip.jpg"
    p3 = isolated_env["tmp_path"] / "fail.jpg"
    for p in (p1, p2, p3):
        p.write_bytes(b"1234")

    def run_partial(mgr, files):
        outcomes = [
            UploadResult(str(p1), True, "MK1", status="uploaded", reason="Uploaded", verification="committed"),
            UploadResult(str(p2), True, "MK2", status="skipped", reason="Already in library", verification="sha1_match"),
            UploadResult(str(p3), False, "", error="500 Internal Error", status="failed", reason="500 Internal Error", error_code="UPLOAD_FAILED"),
        ]
        for ur in outcomes:
            mgr.results.append(ur)
            mgr._on_event("file_result", ur)

    _patch_manager(monkeypatch, run_partial)

    res = runner.invoke(cli, ["upload", "--json", str(p1), str(p2), str(p3)])
    assert res.exit_code == 5
    doc = json.loads(res.stdout)
    _assert_upload_envelope_schema(doc, expect_ok=False)
    assert doc["error"]["code"] == "partial_failure"
    assert doc["totals"]["total"] == 3
    assert doc["totals"]["uploaded"] == 1
    assert doc["totals"]["skipped"] == 1
    assert doc["totals"]["failed"] == 1


def test_exit_code_6_all_failed_emits_valid_json(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    _seed_account(isolated_env["cfg_path"])
    p1 = isolated_env["tmp_path"] / "a.jpg"
    p2 = isolated_env["tmp_path"] / "b.jpg"
    p1.write_bytes(b"111")
    p2.write_bytes(b"222")

    def run_all_fail(mgr, files):
        for p in (p1, p2):
            ur = UploadResult(str(p), False, "", error="Network timeout", status="failed", reason="Network timeout", error_code="NETWORK_TIMEOUT")
            mgr.results.append(ur)
            mgr._on_event("file_result", ur)

    _patch_manager(monkeypatch, run_all_fail)

    res = runner.invoke(cli, ["upload", "--json", str(p1), str(p2)])
    assert res.exit_code == 6
    doc = json.loads(res.stdout)
    _assert_upload_envelope_schema(doc, expect_ok=False)
    assert doc["error"]["code"] == "all_failed"
    assert doc["totals"]["uploaded"] == 0
    assert doc["totals"]["skipped"] == 0
    assert doc["totals"]["failed"] == 2


def test_exit_code_130_cancelled_emits_valid_json(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    _seed_account(isolated_env["cfg_path"])
    p1 = isolated_env["tmp_path"] / "one.jpg"
    p2 = isolated_env["tmp_path"] / "two.jpg"
    p1.write_bytes(b"11")
    p2.write_bytes(b"22")

    def run_cancel(mgr, files):
        ur = UploadResult(str(p1), True, "MK1", status="uploaded", reason="Uploaded", verification="committed")
        mgr.results.append(ur)
        mgr._on_event("file_result", ur)
        mgr.cancel()

    _patch_manager(monkeypatch, run_cancel)

    res = runner.invoke(cli, ["upload", "--json", str(p1), str(p2)])
    assert res.exit_code == 130
    doc = json.loads(res.stdout)
    _assert_upload_envelope_schema(doc, expect_ok=False)
    assert doc["error"]["code"] == "cancelled"
    assert doc["totals"]["uploaded"] == 1
    assert doc["totals"]["cancelled"] == 1


# ---------------------------------------------------------------------------
# --json-lines, --log-file secret redaction, --quiet, --no-color, non-TTY
# ---------------------------------------------------------------------------


def test_json_lines_and_log_file_redact_secrets(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    _seed_account(isolated_env["cfg_path"])
    p1 = isolated_env["tmp_path"] / "ok.jpg"
    p2 = isolated_env["tmp_path"] / "bad.jpg"
    p1.write_bytes(b"123")
    p2.write_bytes(b"456")
    log_path = isolated_env["tmp_path"] / "logs" / "events.jsonl"

    leaked_msg = (
        f"GET https://user:superpass@proxy.local failed: "
        f"Bearer {SECRET_BEARER} auth={make_auth()}"
    )

    def run_events(mgr, files):
        fp = TrackerFileProgress("ok.jpg", 3)
        fp.status = "uploading"
        fp.bytes_uploaded = 3
        mgr.progress.files[str(p1)] = fp
        mgr._on_event("file_progress", fp)

        ur_ok = UploadResult(str(p1), True, "MK_OK", status="uploaded", reason="Uploaded", verification="committed")
        mgr.results.append(ur_ok)
        mgr._on_event("file_result", ur_ok)

        ur_bad = UploadResult(str(p2), False, "", error=leaked_msg, status="failed", reason=leaked_msg, error_code="NETWORK_ERROR")
        mgr.results.append(ur_bad)
        mgr._on_event("file_result", ur_bad)

    _patch_manager(monkeypatch, run_events)

    res = runner.invoke(
        cli,
        ["upload", "--json-lines", "--log-file", str(log_path), str(p1), str(p2)],
    )
    assert res.exit_code == 5
    lines = [line for line in res.stdout.splitlines() if line.strip()]
    assert len(lines) >= 4
    events = [json.loads(line) for line in lines]
    event_types = [e["event"] for e in events]
    assert event_types[0] == "run_start"
    assert "file_progress" in event_types
    assert "file_result" in event_types
    assert "error" in event_types
    assert event_types[-1] == "run_end"
    for e in events:
        assert e["schema_version"] == 1
        assert isinstance(e["timestamp"], str)

    log_text = log_path.read_text(encoding="utf-8")
    assert log_text.splitlines() == lines
    _assert_no_secrets(res.stdout, "superpass")
    _assert_no_secrets(log_text, "superpass")
    assert "[REDACTED]" in log_text


def test_non_tty_and_no_color_disable_rich_live_and_ansi_escapes(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    _seed_account(isolated_env["cfg_path"])
    p1 = isolated_env["tmp_path"] / "photo.jpg"
    p1.write_bytes(b"12345")

    monkeypatch.setattr(
        rich_display_mod,
        "Live",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("rich.Live must be disabled on non-TTY / --no-color")),
    )

    def run_with_progress(mgr, files):
        fp1 = TrackerFileProgress("photo.jpg", 5)
        fp1.status = "hashing"
        mgr.progress.files[str(p1)] = fp1
        mgr._on_event("file_progress", fp1)

        fp2 = TrackerFileProgress("photo.jpg", 5)
        fp2.status = "uploading"
        fp2.bytes_uploaded = 5
        mgr.progress.files[str(p1)] = fp2
        mgr._on_event("file_progress", fp2)

        ur = UploadResult(str(p1), True, "MK_PLAIN", status="uploaded", reason="Uploaded", verification="committed")
        mgr.results.append(ur)
        mgr._on_event("file_result", ur)

    _patch_manager(monkeypatch, run_with_progress)

    res_nontty = runner.invoke(cli, ["upload", str(p1)])
    assert res_nontty.exit_code == 0
    assert not ANSI_RE.search(res_nontty.stdout)
    assert not ANSI_RE.search(res_nontty.stderr)
    assert "Uploading 1 files" in res_nontty.stdout
    assert "photo.jpg: hashing" in res_nontty.stdout
    assert "photo.jpg: uploading" in res_nontty.stdout
    assert "photo.jpg: uploaded" in res_nontty.stdout

    # Also verify --no-color explicitly even when _is_stdout_tty is True
    monkeypatch.setattr(cli_mod, "_is_stdout_tty", lambda: True)
    monkeypatch.setattr(rich_display_mod, "_stdout_is_tty", lambda: True)
    res_nocolor = runner.invoke(cli, ["upload", "--yes", "--no-color", str(p1)])
    assert res_nocolor.exit_code == 0
    assert not ANSI_RE.search(res_nocolor.stdout)
    assert not ANSI_RE.search(res_nocolor.stderr)


def test_quiet_suppresses_progress_and_emits_errors_only(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    _seed_account(isolated_env["cfg_path"])
    p1 = isolated_env["tmp_path"] / "ok.jpg"
    p2 = isolated_env["tmp_path"] / "bad.jpg"
    p1.write_bytes(b"111")
    p2.write_bytes(b"222")

    def run_ok_only(mgr, files):
        ur = UploadResult(str(p1), True, "MK1", status="uploaded", reason="Uploaded", verification="committed")
        mgr.results.append(ur)
        mgr._on_event("file_result", ur)

    _patch_manager(monkeypatch, run_ok_only)
    res_ok = runner.invoke(cli, ["upload", "--quiet", str(p1)])
    assert res_ok.exit_code == 0
    assert res_ok.stdout == ""
    assert res_ok.stderr == ""

    def run_fail(mgr, files):
        ur = UploadResult(str(p2), False, "", error="Disk read failed", status="failed", reason="Disk read failed", error_code="IO_ERROR")
        mgr.results.append(ur)
        mgr._on_event("file_result", ur)

    _patch_manager(monkeypatch, run_fail)
    res_fail = runner.invoke(cli, ["upload", "--quiet", str(p2)])
    assert res_fail.exit_code == 6
    assert res_fail.stdout == ""
    assert "Disk read failed" in res_fail.stderr


def test_help_exit_codes_no_raw_backspace_and_corrupt_config_safety(
    runner: CliRunner, isolated_env: dict[str, Path]
):
    cfg_path = isolated_env["cfg_path"]
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text("{corrupt json!!!", encoding="utf-8")

    for args in (["--help"], ["upload", "--help"]):
        res = runner.invoke(cli, args)
        assert res.exit_code == 0
        assert "\x08" not in res.stdout
        assert "Exit codes:" in res.stdout
        assert "130  Cancelled" in res.stdout

    # version works even with corrupt config.json
    res_ver = runner.invoke(cli, ["version", "--json"])
    assert res_ver.exit_code == 0
    assert json.loads(res_ver.stdout)["version"] == __version__

    # Commands needing config report actionable error pointing to config_path
    res_status = runner.invoke(cli, ["status"])
    assert res_status.exit_code == 2
    assert str(cfg_path) in res_status.stderr

    img = isolated_env["tmp_path"] / "a.jpg"
    img.write_bytes(b"123")
    res_up = runner.invoke(cli, ["upload", "--json", str(img)])
    assert res_up.exit_code == 2
    assert str(cfg_path) in res_up.stderr
    doc_up = json.loads(res_up.stdout)
    assert doc_up["ok"] is False
    assert doc_up["error"]["code"] == "usage_error"

    res_doc = runner.invoke(cli, ["doctor", "--json"])
    assert res_doc.exit_code == 2
    doc_d = json.loads(res_doc.stdout)
    assert doc_d["ok"] is False
    assert any(c["name"] == "config_file" and c["status"] == "error" for c in doc_d["checks"])


def test_declined_confirmation_exits_130_in_normal_and_json_modes(
    runner: CliRunner, isolated_env: dict[str, Path]
):
    _seed_account(isolated_env["cfg_path"])
    img = isolated_env["tmp_path"] / "a.jpg"
    img.write_bytes(b"abc")

    res_normal = runner.invoke(cli, ["upload", "--delete", str(img)], input="n\n")
    assert res_normal.exit_code == 130

    res_json = runner.invoke(cli, ["upload", "--json", "--delete", str(img)], input="n\n")
    assert res_json.exit_code == 130
    doc = json.loads(res_json.stdout)
    _assert_upload_envelope_schema(doc, expect_ok=False)
    assert doc["error"]["code"] == "cancelled"


def test_double_sigint_restores_cursor_and_exits_130(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    import os
    import signal

    _seed_account(isolated_env["cfg_path"])
    img = isolated_env["tmp_path"] / "a.jpg"
    img.write_bytes(b"abc")

    cursor_calls: list[bool] = []
    orig_make_console = cli_mod._make_console

    def _tracked_console(*, err=False, no_color=False):
        c = orig_make_console(err=err, no_color=no_color)
        orig_show = c.show_cursor

        def _spy_show(show=True):
            cursor_calls.append(show)
            return orig_show(show)

        monkeypatch.setattr(c, "show_cursor", _spy_show)
        return c

    monkeypatch.setattr(cli_mod, "_make_console", _tracked_console)
    monkeypatch.setattr(cli_mod, "_is_stdout_tty", lambda: True)
    monkeypatch.setattr(
        os,
        "_exit",
        lambda code: (_ for _ in ()).throw(AssertionError("os._exit must not be called")),
    )

    class DoubleSigintManager:
        def __init__(self, **kwargs):
            self.progress = ProgressTracker()
            self.results = []

        @staticmethod
        def auto_threads(files):
            return 1

        def start(self, paths, files=None):
            handler = signal.getsignal(signal.SIGINT)
            handler(signal.SIGINT, None)
            handler(signal.SIGINT, None)

        def cancel(self):
            pass

    monkeypatch.setattr(cli_mod, "UploadManager", DoubleSigintManager)
    monkeypatch.setattr(rich_display_mod, "Live", lambda *a, **kw: type(
        "_NoopLive", (), {"__enter__": lambda s: s, "__exit__": lambda s, *a: None, "update": lambda s, *a, **kw: None}
    )())

    res = runner.invoke(cli, ["upload", "--yes", str(img)])
    assert res.exit_code == 130
    assert True in cursor_calls
    assert "Force quitting..." in res.stderr


def test_saver_quota_conflict_and_threads_upper_bound_exit_2(
    runner: CliRunner, isolated_env: dict[str, Path]
):
    _seed_account(isolated_env["cfg_path"])
    img = isolated_env["tmp_path"] / "a.jpg"
    img.write_bytes(b"abc")

    res_sq = runner.invoke(cli, ["upload", "--json", "--saver", "--quota", str(img)])
    assert res_sq.exit_code == 2
    doc_sq = json.loads(res_sq.stdout)
    _assert_upload_envelope_schema(doc_sq, expect_ok=False)
    assert doc_sq["error"]["code"] == "usage_error"

    res_t = runner.invoke(cli, ["upload", "--json", "-t", "33", str(img)])
    assert res_t.exit_code == 2
    doc_t = json.loads(res_t.stdout)
    _assert_upload_envelope_schema(doc_t, expect_ok=False)
    assert doc_t["error"]["code"] == "usage_error"


def test_doctor_json_schema_and_exit_codes(
    runner: CliRunner, isolated_env: dict[str, Path]
):
    # Without creds -> exit 3, ok=False
    res_no_creds = runner.invoke(cli, ["doctor", "--json"])
    assert res_no_creds.exit_code == 3
    doc_fail = json.loads(res_no_creds.stdout)
    assert doc_fail["schema_version"] == 1
    assert doc_fail["command"] == "doctor"
    assert doc_fail["ok"] is False
    assert doc_fail["online"] is False
    assert doc_fail["summary"]["error"] >= 1
    assert doc_fail["error"]["code"] == "auth_error"

    # With valid creds -> exit 0, ok=True
    _seed_account(isolated_env["cfg_path"], "alice@example.com")
    res_ok = runner.invoke(cli, ["doctor", "--json"])
    assert res_ok.exit_code == 0
    doc_ok = json.loads(res_ok.stdout)
    assert doc_ok["schema_version"] == 1
    assert doc_ok["command"] == "doctor"
    assert doc_ok["ok"] is True
    assert doc_ok["summary"]["error"] == 0
    assert doc_ok["error"] is None
    _assert_no_secrets(res_ok.stdout)


def test_config_show_json_schema_consistency_and_proxy_redaction(
    runner: CliRunner, isolated_env: dict[str, Path]
):
    cfg_path = isolated_env["cfg_path"]

    # Default config
    res_default = runner.invoke(cli, ["config", "show", "--json"])
    assert res_default.exit_code == 0
    assert res_default.stderr == ""
    doc_default = json.loads(res_default.stdout)
    assert doc_default == {
        "schema_version": 1,
        "command": "config show",
        "ok": True,
        "config_path": str(cfg_path),
        "values": {
            "account": "",
            "threads": "0",
            "recursive": "false",
            "quality": "original",
            "proxy": "",
            "delete": "keep",
        },
    }

    # Populated config with proxy credentials and stored auth secrets
    mgr = _seed_account(cfg_path, "alice@example.com")
    mgr.set_setting("threads", "6")
    mgr.set_setting("recursive", "true")
    mgr.set_setting("quality", "saver")
    mgr.set_setting("proxy", "http://alice:superproxysecret@proxy.local:8080")
    mgr.set_setting("delete", "delete_verified")

    res_pop = runner.invoke(cli, ["--no-color", "config", "show", "--json"])
    assert res_pop.exit_code == 0
    assert res_pop.stderr == ""
    doc_pop = json.loads(res_pop.stdout)
    assert set(doc_pop.keys()) == {"schema_version", "command", "ok", "config_path", "values"}
    assert doc_pop["schema_version"] == 1
    assert doc_pop["command"] == "config show"
    assert doc_pop["ok"] is True
    assert doc_pop["config_path"] == str(cfg_path)
    assert doc_pop["values"] == {
        "account": "alice@example.com",
        "threads": "6",
        "recursive": "true",
        "quality": "saver",
        "proxy": "http://[REDACTED]:[REDACTED]@proxy.local:8080",
        "delete": "delete_verified",
    }
    _assert_no_secrets(res_pop.stdout, "superproxysecret")

    # Every key/value matches `gpic config get KEY --json`
    for key, val in doc_pop["values"].items():
        res_get = runner.invoke(cli, ["config", "get", key, "--json"])
        assert res_get.exit_code == 0
        assert json.loads(res_get.stdout)["value"] == val

    # Human mode also redacts proxy credentials
    res_human = runner.invoke(cli, ["config", "show"])
    assert res_human.exit_code == 0
    _assert_no_secrets(res_human.stdout, "superproxysecret")
    assert "[REDACTED]:[REDACTED]@proxy.local:8080" in res_human.stdout


def test_history_json_empty_populated_limit_and_no_secrets(
    runner: CliRunner, isolated_env: dict[str, Path]
):
    cfg_path = isolated_env["cfg_path"]
    mgr = _seed_account(cfg_path, "alice@example.com")

    # Empty history
    res_empty = runner.invoke(cli, ["history", "--json"])
    assert res_empty.exit_code == 0
    assert res_empty.stderr == ""
    doc_empty = json.loads(res_empty.stdout)
    assert doc_empty == {
        "schema_version": 1,
        "command": "history",
        "ok": True,
        "history_path": str(mgr.run_history_path),
        "entries": [],
    }

    # Seed 3 runs including sensitive data that must be stripped/redacted
    for idx in range(1, 4):
        mgr.append_run_history(
            {
                "timestamp": f"2026-12-0{idx}T10:00:00+00:00",
                "account_email": "alice@example.com",
                "total_files": idx,
                "uploaded": idx,
                "skipped": 0,
                "failed": 0,
                "cancelled": 0,
                "deleted": 0,
                "total_bytes": idx * 1024,
                "elapsed_seconds": float(idx) * 0.5,
                "status": "completed",
                "roots": [f"/tmp/run_{idx}"],
                "failed_paths": [
                    f"/tmp/http://u:proxysecret@host/{SECRET_ANDROID_ID}/{SECRET_TOKEN}"
                ],
                "output_dir": f"/tmp/run_{idx}",
                "auth_string": make_auth(),
            }
        )

    res_all = runner.invoke(cli, ["history", "--json"])
    assert res_all.exit_code == 0
    assert res_all.stderr == ""
    doc_all = json.loads(res_all.stdout)
    assert set(doc_all.keys()) == {"schema_version", "command", "ok", "history_path", "entries"}
    assert doc_all["schema_version"] == 1
    assert doc_all["command"] == "history"
    assert doc_all["ok"] is True
    assert doc_all["history_path"] == str(mgr.run_history_path)
    assert len(doc_all["entries"]) == 3
    assert doc_all["entries"][0]["timestamp"] == "2026-12-03T10:00:00+00:00"
    for entry in doc_all["entries"]:
        assert "auth_string" not in entry
        assert {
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
            "roots",
            "failed_paths",
            "output_dir",
        }.issuperset(entry.keys())
    _assert_no_secrets(res_all.stdout, "proxysecret")

    # --limit truncates to most recent N
    res_lim = runner.invoke(cli, ["history", "--limit", "2", "--json"])
    assert res_lim.exit_code == 0
    assert res_lim.stderr == ""
    doc_lim = json.loads(res_lim.stdout)
    assert len(doc_lim["entries"]) == 2
    assert [e["uploaded"] for e in doc_lim["entries"]] == [3, 2]

    # Invalid --limit exits 2 with JSON error envelope
    res_bad = runner.invoke(cli, ["history", "--limit", "0", "--json"])
    assert res_bad.exit_code == 2
    doc_bad = json.loads(res_bad.stdout)
    assert doc_bad["ok"] is False
    assert doc_bad["error"]["code"] == "usage_error"
