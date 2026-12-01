from __future__ import annotations

import ast
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from click.testing import CliRunner

import gphotos.cli as cli_mod
import gphotos.core as core_mod
from gphotos.cli import cli
from gphotos.config import ConfigManager, Credential
from gphotos.core import (
    BatchSummary,
    CancelToken,
    CoreError,
    DeletePolicy,
    FileProgress as CoreFileProgress,
    FileResult,
    ScanProgress,
    UploadOptions,
    plan,
    run,
    scan,
)
from gphotos.progress import FileProgress as TrackerFileProgress, ProgressTracker
from gphotos.upload import UploadResult
from gphotos.upload_cache import UploadCache


SECRET_ANDROID_ID = "3f9a1b2c4d5e6f70"
SECRET_TOKEN = "aas_et/AKppIN-SUPER-SECRET-TOKEN-VALUE"
SERVICE_PHOTOS = "oauth2:https://www.googleapis.com/auth/photos.native"


def make_auth(email: str = "alice@example.com") -> str:
    return (
        f"androidId={SECRET_ANDROID_ID}"
        f"&Email={email}"
        f"&Token={SECRET_TOKEN}"
        f"&service={SERVICE_PHOTOS}"
    )


def _assert_no_secrets(text: str) -> None:
    assert SECRET_TOKEN not in text
    assert SECRET_ANDROID_ID not in text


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


def test_core_modules_do_not_import_click_or_rich():
    repo_root = Path(__file__).resolve().parent.parent
    code = """
import sys
for blocked in ("click", "rich"):
    sys.modules[blocked] = None
import gphotos.core
import gphotos.upload
import gphotos.api
import gphotos.auth
import gphotos.config
import gphotos.progress
import gphotos.upload_cache
import gphotos.retry
assert "click" not in sys.modules or sys.modules["click"] is None
assert "rich" not in sys.modules or sys.modules["rich"] is None
"""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_cli_has_no_private_upload_manager_access():
    cli_source = Path(__file__).resolve().parent.parent / "gphotos" / "cli.py"
    tree = ast.parse(cli_source.read_text(encoding="utf-8"))
    forbidden = {"_scan_files", "_threads", "_on_event"}
    found = [
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and node.attr in forbidden
    ]
    assert found == []


def test_scan_stat_only_and_reports_missing_unreadable_unsupported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    media_dir = tmp_path / "album_a"
    nested_dir = media_dir / "nested"
    nested_dir.mkdir(parents=True)

    good_jpg = media_dir / "photo.jpg"
    good_jpg.write_bytes(b"jpeg-bytes")
    nested_mp4 = nested_dir / "clip.mp4"
    nested_mp4.write_bytes(b"mp4-bytes-here")
    bad_txt = media_dir / "notes.txt"
    bad_txt.write_text("not media", encoding="utf-8")
    locked_jpg = media_dir / "locked.jpg"
    locked_jpg.write_bytes(b"secret")
    os.chmod(locked_jpg, 0o000)
    missing_path = tmp_path / "does_not_exist.jpg"

    monkeypatch.setattr(
        hashlib,
        "sha1",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("scan() must not hash")),
    )

    events: list[object] = []
    try:
        res_nonrec = scan([media_dir, missing_path], recursive=False, observer=events.append)
        assert [f.path for f in res_nonrec.files] == [str(good_jpg.absolute())]
        assert res_nonrec.total_bytes == len(b"jpeg-bytes")
        assert any(isinstance(e, ScanProgress) for e in events)

        kinds = {(Path(i.path).name, i.kind) for i in res_nonrec.issues}
        assert ("notes.txt", "unsupported") in kinds
        assert ("does_not_exist.jpg", "missing") in kinds
        # Non-root systems reject chmod 000 reads; root skips Unix mode bits.
        if os.geteuid() != 0:
            assert ("locked.jpg", "unreadable") in kinds

        root_by_name = {r.root: r for r in res_nonrec.roots}
        assert root_by_name[str(missing_path)].exists is False
        assert root_by_name[str(missing_path)].missing_count == 1
        assert root_by_name[str(media_dir)].file_count == 1
        assert root_by_name[str(media_dir)].unsupported_count == 1

        res_rec = scan([media_dir], recursive=True)
        assert {Path(f.path).name for f in res_rec.files} == {"photo.jpg", "clip.mp4"}
    finally:
        os.chmod(locked_jpg, 0o600)


def test_plan_builds_auto_albums_sort_and_delete_policy(tmp_path: Path):
    folder = tmp_path / "Vacation"
    folder.mkdir()
    small = folder / "small.jpg"
    big = folder / "big.jpg"
    small.write_bytes(b"12")
    big.write_bytes(b"12345678")

    scan_res = scan([folder])
    upload_plan = plan(
        scan_res,
        UploadOptions(
            threads=2,
            delete_policy=DeletePolicy.DELETE_VERIFIED,
            album="AUTO",
            saver=True,
            sort_size=True,
        ),
        Credential(email="alice@example.com"),
    )

    assert upload_plan.total_files == 2
    assert upload_plan.total_bytes == 10
    assert upload_plan.threads == 2
    assert upload_plan.album_mode == "auto"
    assert upload_plan.delete_policy == DeletePolicy.DELETE_VERIFIED
    assert "Pixel 2" in upload_plan.quality_label
    assert [Path(pf.path).name for pf in upload_plan.files] == ["big.jpg", "small.jpg"]
    assert all(pf.album_name == "Vacation" for pf in upload_plan.files)


def test_run_safe_delete_rules_and_oserror_handling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    f_committed = tmp_path / "committed.jpg"
    f_sha1_skip = tmp_path / "sha1_skip.jpg"
    f_name_size_skip = tmp_path / "name_size_skip.jpg"
    f_modified = tmp_path / "modified.jpg"
    f_failed = tmp_path / "failed.jpg"
    f_remove_err = tmp_path / "remove_err.jpg"

    for p, content in [
        (f_committed, b"a" * 10),
        (f_sha1_skip, b"b" * 10),
        (f_name_size_skip, b"c" * 10),
        (f_modified, b"d" * 10),
        (f_failed, b"e" * 10),
        (f_remove_err, b"f" * 10),
    ]:
        p.write_bytes(content)

    scan_res = scan([tmp_path])
    upload_plan = plan(
        scan_res,
        UploadOptions(threads=1, delete_policy=DeletePolicy.DELETE_VERIFIED),
        Credential(email="alice@example.com", auth_string=make_auth()),
    )

    class FakeManager:
        def __init__(self, **kwargs):
            self._on_event = kwargs["on_event"]
            self.progress = ProgressTracker()
            self.results: list[UploadResult] = []

        def start(self, paths, files=None):
            # Mutate f_modified during upload so size/mtime differ from scan().
            f_modified.write_bytes(b"d" * 20)

            outcomes = [
                UploadResult(str(f_committed), True, "mk_1", status="uploaded", reason="Uploaded", verification="committed"),
                UploadResult(str(f_sha1_skip), True, "mk_2", status="skipped", reason="Exact SHA-1 match", verification="sha1_match"),
                UploadResult(str(f_name_size_skip), True, "mk_3", status="skipped", reason="Name+size match", verification="name_size_match"),
                UploadResult(str(f_modified), True, "mk_4", status="uploaded", reason="Uploaded", verification="committed"),
                UploadResult(str(f_failed), False, "", error="boom", status="failed", reason="boom", error_code="UPLOAD_FAILED"),
                UploadResult(str(f_remove_err), True, "mk_6", status="uploaded", reason="Uploaded", verification="committed"),
            ]
            for ur in outcomes:
                fp = TrackerFileProgress(Path(ur.file_path).name, 10)
                fp.status = "uploading"
                self.progress.files[ur.file_path] = fp
                self._on_event("file_progress", fp)
                self.results.append(ur)
                self._on_event("file_result", ur)

        def cancel(self):
            pass

    real_remove = os.remove

    def guarded_remove(path):
        if str(path) == str(f_remove_err):
            raise PermissionError("read-only filesystem")
        return real_remove(path)

    monkeypatch.setattr(core_mod.os, "remove", guarded_remove)

    events: list[object] = []
    res = run(upload_plan, observer=events.append, manager_cls=FakeManager)

    assert any(isinstance(e, CoreFileProgress) for e in events)
    assert any(isinstance(e, FileResult) for e in events)
    assert any(isinstance(e, BatchSummary) for e in events)
    assert any(isinstance(e, CoreError) and e.code == "DELETE_FAILED" for e in events)

    by_name = {Path(r.path).name: r for r in res.results}
    assert by_name["committed.jpg"].deleted is True
    assert not f_committed.exists()

    assert by_name["sha1_skip.jpg"].deleted is True
    assert not f_sha1_skip.exists()

    assert by_name["name_size_skip.jpg"].deleted is False
    assert f_name_size_skip.exists()
    assert "SHA-1" in by_name["name_size_skip.jpg"].delete_reason

    assert by_name["modified.jpg"].deleted is False
    assert f_modified.exists()
    assert "modified" in by_name["modified.jpg"].delete_reason.lower()

    assert by_name["failed.jpg"].deleted is False
    assert f_failed.exists()

    assert by_name["remove_err.jpg"].deleted is False
    assert f_remove_err.exists()
    assert "read-only filesystem" in by_name["remove_err.jpg"].delete_reason
    assert by_name["remove_err.jpg"].error_code == "DELETE_FAILED"


def test_cli_no_args_and_status_offline_with_last_run_and_cache(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    cfg_path = isolated_env["cfg_path"]
    cache_path = isolated_env["cache_path"]

    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")
    mgr.save_last_run(
        {
            "timestamp": "2026-12-01T10:00:00+00:00",
            "account_email": "alice@example.com",
            "total_files": 3,
            "uploaded": 2,
            "skipped": 1,
            "failed": 0,
            "cancelled": 0,
            "deleted": 0,
            "total_bytes": 2048,
            "elapsed_seconds": 1.25,
            "status": "completed",
        }
    )

    cache = UploadCache(cache_path=cache_path)
    cache.set("/tmp/video.mp4", "upload-123", 1024)

    monkeypatch.setattr(
        httpx,
        "Client",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("status must be offline")),
    )

    res_root = runner.invoke(cli, [])
    assert res_root.exit_code == 0
    assert "alice@example.com" in res_root.stdout
    assert str(cfg_path) in res_root.stdout
    assert "2 uploaded, 1 skipped, 0 failed" in res_root.stdout
    assert "Resumable sessions: 1" in res_root.stdout
    assert "gpic upload" in res_root.stdout
    _assert_no_secrets(res_root.output)

    res_status = runner.invoke(cli, ["status"])
    assert res_status.exit_code == 0
    assert res_status.stdout == res_root.stdout


def test_cli_config_show_get_set_and_validation(
    runner: CliRunner, isolated_env: dict[str, Path]
):
    cfg_path = isolated_env["cfg_path"]
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.add_credential(make_auth("bob@example.com"))
    mgr.set_active("alice@example.com")

    res_show = runner.invoke(cli, ["config", "show"])
    assert res_show.exit_code == 0
    assert str(cfg_path) in res_show.stdout
    assert str(mgr.last_run_path) in res_show.stdout
    assert str(isolated_env["cache_path"]) in res_show.stdout
    assert "alice@example.com" in res_show.stdout
    _assert_no_secrets(res_show.output)

    assert runner.invoke(cli, ["config", "set", "account", "bob@example.com"]).exit_code == 0
    assert runner.invoke(cli, ["config", "get", "account"]).stdout.strip() == "bob@example.com"

    assert runner.invoke(cli, ["config", "set", "threads", "6"]).exit_code == 0
    assert runner.invoke(cli, ["config", "get", "threads"]).stdout.strip() == "6"

    assert runner.invoke(cli, ["config", "set", "recursive", "true"]).exit_code == 0
    assert runner.invoke(cli, ["config", "get", "recursive"]).stdout.strip() == "true"

    assert runner.invoke(cli, ["config", "set", "quality", "saver"]).exit_code == 0
    assert runner.invoke(cli, ["config", "get", "quality"]).stdout.strip() == "saver"

    assert runner.invoke(cli, ["config", "set", "proxy", "http://127.0.0.1:8080"]).exit_code == 0
    assert runner.invoke(cli, ["config", "get", "proxy"]).stdout.strip() == "http://127.0.0.1:8080"

    assert runner.invoke(cli, ["config", "set", "delete", "delete_verified"]).exit_code == 0
    assert runner.invoke(cli, ["config", "get", "delete"]).stdout.strip() == "delete_verified"

    # Validation failures
    assert runner.invoke(cli, ["config", "set", "threads", "-1"]).exit_code != 0
    assert runner.invoke(cli, ["config", "set", "threads", "abc"]).exit_code != 0
    assert runner.invoke(cli, ["config", "set", "recursive", "maybe"]).exit_code != 0
    assert runner.invoke(cli, ["config", "set", "quality", "raw"]).exit_code != 0
    assert runner.invoke(cli, ["config", "set", "proxy", "not-a-url"]).exit_code != 0
    assert runner.invoke(cli, ["config", "set", "delete", "always"]).exit_code != 0
    assert runner.invoke(cli, ["config", "set", "account", "missing@example.com"]).exit_code == 3
    assert runner.invoke(cli, ["config", "get", "unknown_key"]).exit_code != 0


def test_cli_upload_dry_run_makes_no_network_calls_and_deletes_nothing(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    cfg_path = isolated_env["cfg_path"]
    tmp_path = isolated_env["tmp_path"]
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    photos_dir = tmp_path / "DCIM"
    photos_dir.mkdir()
    img = photos_dir / "shot.jpg"
    img.write_bytes(b"123456")
    txt = photos_dir / "readme.txt"
    txt.write_text("skip", encoding="utf-8")
    missing = tmp_path / "missing_dir"

    monkeypatch.setattr(
        httpx,
        "Client",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("dry-run must not open network")),
    )
    monkeypatch.setattr(
        cli_mod,
        "UploadManager",
        type(
            "FailIfInstantiated",
            (),
            {
                "auto_threads": staticmethod(lambda files: 2),
                "__init__": lambda *a, **kw: (_ for _ in ()).throw(
                    AssertionError("dry-run must not instantiate UploadManager")
                ),
            },
        ),
    )

    res = runner.invoke(
        cli,
        ["upload", "--dry-run", "--delete", "-a", "AUTO", str(photos_dir), str(missing)],
    )
    assert res.exit_code == 0
    assert img.exists()
    assert "Preflight summary:" in res.stdout
    assert "readme.txt" in res.stdout
    assert str(missing) in res.stdout
    assert "alice@example.com" in res.stdout
    assert "AUTO (by folder)" in res.stdout
    assert "DELETE_VERIFIED" in res.stdout
    assert "Dry run:" in res.stdout
    _assert_no_secrets(res.output)


def test_cli_upload_missing_only_exits_4_naming_paths(
    runner: CliRunner, isolated_env: dict[str, Path]
):
    cfg_path = isolated_env["cfg_path"]
    tmp_path = isolated_env["tmp_path"]
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    bad_txt = tmp_path / "note.txt"
    bad_txt.write_text("x", encoding="utf-8")
    missing = tmp_path / "typo.jpg"

    res = runner.invoke(cli, ["upload", str(missing), str(bad_txt)])
    assert res.exit_code == 4
    assert "typo.jpg" in res.stderr
    assert "note.txt" in res.stderr


def test_cli_upload_delete_confirmation_and_final_report_table(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    cfg_path = isolated_env["cfg_path"]
    tmp_path = isolated_env["tmp_path"]
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    dir_path = tmp_path / "Batch"
    dir_path.mkdir()
    img_ok = dir_path / "ok.jpg"
    img_skip = dir_path / "dup.jpg"
    img_fail = dir_path / "bad.jpg"
    for p in (img_ok, img_skip, img_fail):
        p.write_bytes(b"img-data")

    # 1. Declining --delete confirmation aborts before upload or delete
    res_decline = runner.invoke(cli, ["upload", "--delete", str(dir_path)], input="n\n")
    assert res_decline.exit_code != 0
    assert img_ok.exists()
    assert img_skip.exists()
    assert img_fail.exists()

    # 2. Confirming --delete runs upload, deletes verified, keeps unverified/failed, and prints full report table
    class DummyManager:
        def __init__(self, **kwargs):
            self._on_event = kwargs["on_event"]
            self.progress = ProgressTracker()
            self.results: list[UploadResult] = []

        @staticmethod
        def auto_threads(files):
            return 2

        def start(self, paths, files=None):
            outcomes = [
                UploadResult(str(img_ok), True, "KEY_OK", status="uploaded", reason="Uploaded", verification="committed"),
                UploadResult(str(img_skip), True, "KEY_DUP", status="skipped", reason="Name+size only", verification="name_size_match"),
                UploadResult(str(img_fail), False, "", error="Server 500", status="failed", reason="Server 500", error_code="UPLOAD_FAILED"),
            ]
            for ur in outcomes:
                self.results.append(ur)
                self._on_event("file_result", ur)

        def cancel(self):
            pass

    monkeypatch.setattr(cli_mod, "UploadManager", DummyManager)

    res_yes = runner.invoke(cli, ["upload", "--delete", "--yes", str(dir_path)])
    assert res_yes.exit_code == 5  # partial failure: 1 uploaded, 1 skipped, 1 failed
    assert not img_ok.exists()
    assert img_skip.exists()
    assert img_fail.exists()

    out = res_yes.stdout
    assert "Upload Report" in out
    assert "ok.jpg" in out and "KEY_OK" in out and "uploaded" in out
    assert "dup.jpg" in out and "KEY_DUP" in out and "skipped" in out
    assert "bad.jpg" in out and "failed" in out
    assert "DELETED:" in out and str(img_ok) in out
    assert "KEPT:" in out and str(img_skip) in out and str(img_fail) in out
    assert "Totals:" in out

    # last_run.json persisted without secrets
    last_run = ConfigManager(cfg_path).load_last_run()
    assert last_run is not None
    assert last_run["uploaded"] == 1
    assert last_run["skipped"] == 1
    assert last_run["failed"] == 1
    assert last_run["deleted"] == 1
    _assert_no_secrets(json.dumps(last_run))


def test_cli_upload_cancel_prints_partial_results_and_resume_info(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    cfg_path = isolated_env["cfg_path"]
    cache_path = isolated_env["cache_path"]
    tmp_path = isolated_env["tmp_path"]
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    media_dir = tmp_path / "media"
    media_dir.mkdir()
    img1 = media_dir / "one.jpg"
    img2 = media_dir / "two.jpg"
    img1.write_bytes(b"111")
    img2.write_bytes(b"222")

    class CancellingManager:
        def __init__(self, **kwargs):
            self._on_event = kwargs["on_event"]
            self.progress = ProgressTracker()
            self.results: list[UploadResult] = []
            self._cancelled = False

        @staticmethod
        def auto_threads(files):
            return 1

        def start(self, paths, files=None):
            ur1 = UploadResult(str(img1), True, "KEY_1", status="uploaded", reason="Uploaded", verification="committed")
            self.results.append(ur1)
            self._on_event("file_result", ur1)
            self.cancel()

        def cancel(self):
            self._cancelled = True
            self._on_event("cancelled", None)

    monkeypatch.setattr(cli_mod, "UploadManager", CancellingManager)

    res = runner.invoke(cli, ["upload", "-r", str(media_dir)])
    assert res.exit_code == 130
    collapsed = "".join(
        line.replace("│", "").strip() for line in res.stdout.splitlines()
    )
    assert "one.jpg" in collapsed
    assert "two.jpg" in collapsed
    assert "cancelled" in res.stdout
    assert str(cache_path) in res.stdout
    assert "gpic upload -r" in res.stdout


def test_cli_upload_tty_confirmation_prompt_can_abort_or_bypass_with_yes(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    cfg_path = isolated_env["cfg_path"]
    tmp_path = isolated_env["tmp_path"]
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    img = tmp_path / "pic.jpg"
    img.write_bytes(b"abc")

    monkeypatch.setattr(cli_mod, "_is_interactive_tty", lambda: True)

    res_abort = runner.invoke(cli, ["upload", str(img)], input="n\n")
    assert res_abort.exit_code != 0
    assert "Proceed with upload?" in res_abort.stdout

    class DummyManager:
        def __init__(self, **kwargs):
            self._on_event = kwargs["on_event"]
            self.progress = ProgressTracker()
            self.results: list[UploadResult] = []

        @staticmethod
        def auto_threads(files):
            return 1

        def start(self, paths, files=None):
            ur = UploadResult(str(img), True, "KEY_TTY", status="uploaded", reason="Uploaded", verification="committed")
            self.results.append(ur)
            self._on_event("file_result", ur)

        def cancel(self):
            pass

    monkeypatch.setattr(cli_mod, "UploadManager", DummyManager)

    res_yes = runner.invoke(cli, ["upload", "--yes", str(img)])
    assert res_yes.exit_code == 0
    assert "Proceed with upload?" not in res_yes.stdout
    assert "KEY_TTY" in res_yes.stdout


def test_cli_upload_json_mode_keeps_stdout_valid_json(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    cfg_path = isolated_env["cfg_path"]
    tmp_path = isolated_env["tmp_path"]
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    img = tmp_path / "pic.jpg"
    img.write_bytes(b"abc")

    class DummyManager:
        def __init__(self, **kwargs):
            self._on_event = kwargs["on_event"]
            self.progress = ProgressTracker()
            self.results: list[UploadResult] = []

        @staticmethod
        def auto_threads(files):
            return 1

        def start(self, paths, files=None):
            ur = UploadResult(str(img), True, "KEY_JSON", status="uploaded", reason="Uploaded", verification="committed")
            self.results.append(ur)
            self._on_event("file_result", ur)

        def cancel(self):
            pass

    monkeypatch.setattr(cli_mod, "UploadManager", DummyManager)

    res = runner.invoke(cli, ["upload", "--json", str(img)])
    assert res.exit_code == 0
    payload = json.loads(res.stdout)
    assert payload["schema_version"] == 1
    assert payload["command"] == "upload"
    assert payload["ok"] is True
    assert payload["totals"]["total"] == 1
    assert payload["totals"]["uploaded"] == 1
    assert payload["results"][0]["media_key"] == "KEY_JSON"
    assert payload["error"] is None
    assert "Preflight summary:" in res.stderr
