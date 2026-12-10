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
    report_part = out.split("Upload Report", 1)[1]
    assert "ok.jpg" in report_part and "KEY_OK" in report_part and "uploaded" in report_part
    assert "dup.jpg" in report_part and "KEY_DUP" in report_part and "skipped" in report_part
    assert "bad.jpg" in report_part and "failed" in report_part
    assert "deleted" in report_part and "kept" in report_part
    assert "Delete summary: 1 deleted, 2 kept" in out
    assert "Delete report:" not in out
    assert report_part.count("ok.jpg") == 1
    assert report_part.count("dup.jpg") == 1
    assert report_part.count("bad.jpg") == 1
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


def test_scan_expands_tilde_and_intersects_extensions_with_supported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    home_dir = tmp_path / "home"
    photos = home_dir / "Photos"
    photos.mkdir(parents=True)
    jpg = photos / "pic.jpg"
    txt = photos / "readme.txt"
    jpg.write_bytes(b"jpg")
    txt.write_text("txt", encoding="utf-8")

    monkeypatch.setenv("HOME", str(home_dir))
    res = scan(["~/Photos"], extensions=[".jpg", ".txt"])
    assert [f.path for f in res.files] == [str(jpg.absolute())]
    assert any(i.kind == "unsupported" and ".txt" in i.message for i in res.issues)

    res_txt_only = scan([photos], extensions=["txt"])
    assert res_txt_only.files == ()
    assert any(i.kind == "unsupported" and ".txt" in i.message for i in res_txt_only.issues)


def test_rich_display_tracks_bytes_escapes_markup_dedupes_paths_and_scales_80col():
    import io
    from rich.console import Console
    from gphotos.rich_display import RichUploadDisplay

    buf = io.StringIO()
    console = Console(file=buf, width=80, force_terminal=True, color_system=None)

    tracker = ProgressTracker()
    p1 = "/tmp/dir1/photo[1].jpg"
    p2 = "/tmp/dir2/photo[1].jpg"
    p3 = "/tmp/dir3/skip.jpg"
    tracker.add_file(p1, 1000)
    tracker.add_file(p2, 2000)
    tracker.add_file(p3, 5000)

    with RichUploadDisplay(tracker, 3, 8000, console=console, use_live=True) as disp:
        # 80-col console leaves reasonable filename width for bar column
        assert disp._name_width <= 26

        # Duplicate basenames across subdirectories get distinct task IDs
        fp1 = CoreFileProgress(p1, "photo[1].jpg", "uploading", bytes_uploaded=400, total_bytes=1000, attempt=2)
        fp2 = CoreFileProgress(p2, "photo[1].jpg", "resuming", bytes_uploaded=1200, total_bytes=2000, resume_offset=1000)
        disp.update_file(fp1)
        disp.update_file(fp2)
        assert len(disp._file_tasks) == 2
        assert p1 in disp._file_tasks and p2 in disp._file_tasks

        # Retry badge is escaped and filename with [1] is preserved
        rendered = console.export_text if hasattr(console, "export_text") else None
        _ = rendered
        with console.capture() as cap:
            console.print(disp._build_renderable())
        snap = cap.get()
        assert "photo[1].jpg" in snap
        assert "[retry 2]" in snap
        assert "0/3 files" in snap

        # Skipped and resume_offset bytes are excluded from newly transferred bytes & effective_total
        fp3_skip = CoreFileProgress(p3, "skip.jpg", "skipped", bytes_uploaded=0, total_bytes=5000)
        disp.update_file(fp3_skip)
        tracker.skipped += 1
        disp.note_result(FileResult(path=p3, status="skipped", size_bytes=5000))

        # p1 newly transferred = 400; p2 newly transferred = 1200 - 1000 = 200 -> 600 total
        # effective_total = 8000 - 5000 (skipped) - 1000 (resumed) = 2000
        completed_b, eff_total_b = disp._overall_byte_progress()
        assert completed_b == 600
        assert eff_total_b == 2000

        # Terminal updates + note_result drive overall progress cleanly to 100% and 3/3 files
        disp.update_file(CoreFileProgress(p1, "photo[1].jpg", "completed", bytes_uploaded=1000, total_bytes=1000))
        tracker.completed += 1
        disp.note_result(FileResult(path=p1, status="uploaded", size_bytes=1000))

        disp.update_file(CoreFileProgress(p2, "photo[1].jpg", "completed", bytes_uploaded=2000, total_bytes=2000, resume_offset=1000))
        tracker.completed += 1
        disp.note_result(FileResult(path=p2, status="uploaded", size_bytes=2000))

        overall_task = disp._overall.tasks[0]
        assert overall_task.description == "3/3 files"
        assert overall_task.completed == overall_task.total
        assert overall_task.percentage == pytest.approx(100.0)


def test_resume_command_redacts_proxy_credentials():
    cmd = cli_mod._format_resume_command(
        paths=("/tmp/photos",),
        recursive=True,
        threads=4,
        force=False,
        delete=False,
        album="",
        account="",
        saver=False,
        quota=False,
        proxy="http://alice:supersecretpass@proxy.local:8080",
        sort_size=False,
    )
    assert "supersecretpass" not in cmd
    assert "[REDACTED]:[REDACTED]@proxy.local:8080" in cmd


def test_large_batch_report_capping_all_flag_and_recovery_hints(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    cfg_path = isolated_env["cfg_path"]
    tmp_path = isolated_env["tmp_path"]
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    batch_dir = tmp_path / "Large"
    batch_dir.mkdir()
    media_paths: list[Path] = []
    for i in range(30):
        p = batch_dir / f"img_{i:02d}.jpg"
        p.write_bytes(b"x")
        media_paths.append(p)
    for i in range(12):
        (batch_dir / f"skip_{i:02d}.txt").write_text("txt", encoding="utf-8")

    class BatchManager:
        def __init__(self, **kwargs):
            self._on_event = kwargs["on_event"]
            self.progress = ProgressTracker()
            self.results: list[UploadResult] = []

        @staticmethod
        def auto_threads(files):
            return 2

        def start(self, paths, files=None):
            for idx, p in enumerate(files or []):
                if idx == 29:
                    ur = UploadResult(
                        p, False, "",
                        error="HTTP 429 Too Many Requests",
                        status="failed",
                        reason="HTTP 429 Too Many Requests",
                        error_code="rate_limited",
                    )
                else:
                    ur = UploadResult(
                        p, True, f"MK_{idx:02d}",
                        status="uploaded",
                        reason="Uploaded",
                        verification="committed",
                    )
                self.results.append(ur)
                self._on_event("file_result", ur)

        def cancel(self):
            pass

    monkeypatch.setattr(cli_mod, "UploadManager", BatchManager)

    # Default run caps preflight issues (10) and ok table rows (25), but ALWAYS shows failed row + hints
    res_capped = runner.invoke(cli, ["upload", "--yes", str(batch_dir)])
    assert res_capped.exit_code == 5
    assert "more skipped input(s)" in res_capped.stdout
    assert "4 more uploaded/skipped row(s) omitted" in res_capped.stdout
    report_capped = res_capped.stdout.split("Upload Report", 1)[1]
    assert "MK_28" not in report_capped
    assert "img_29.jpg" in report_capped
    assert "Recovery hints:" in res_capped.stdout
    assert "[rate_limited]" in res_capped.stdout
    assert "-t/--threads" in res_capped.stdout

    # --all / -v shows every row and every skipped input
    res_all = runner.invoke(cli, ["upload", "--yes", "--all", str(batch_dir)])
    assert res_all.exit_code == 5
    assert "omitted" not in res_all.stdout
    assert "more skipped input(s)" not in res_all.stdout
    report_all = res_all.stdout.split("Upload Report", 1)[1]
    assert "MK_28" in report_all


def test_status_diagnostics_and_doctor_offline_and_online(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    cfg_path = isolated_env["cfg_path"]
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")
    mgr.set_setting("delete", "true")
    mgr.set_setting("proxy", "http://u:secretpw@127.0.0.1:8080")
    mgr.save_last_run(
        {
            "timestamp": "2026-12-01T10:00:00+00:00",
            "account_email": "alice@example.com",
            "total_files": 2,
            "uploaded": 1,
            "skipped": 0,
            "failed": 1,
            "cancelled": 0,
            "deleted": 0,
            "total_bytes": 100,
            "elapsed_seconds": 0.5,
            "status": "completed_with_errors",
        }
    )
    os.chmod(cfg_path, 0o644)

    real_client_cls = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("offline status/doctor must not open network")),
    )

    res_status = runner.invoke(cli, ["status"])
    assert res_status.exit_code == 0
    assert "photos.native valid" in res_status.stdout
    assert "1 saved" in res_status.stdout
    assert "0o644" in res_status.stdout
    assert "delete=delete_verified" in res_status.stdout
    assert "secretpw" not in res_status.stdout
    assert "[REDACTED]:[REDACTED]@127.0.0.1:8080" in res_status.stdout
    assert "Retry hint:" in res_status.stdout
    assert "gpic tui" in res_status.stdout

    res_doc_off = runner.invoke(cli, ["doctor"])
    assert res_doc_off.exit_code == 0
    assert "[OK] accounts:" in res_doc_off.stdout
    assert "[WARN] config_permissions:" in res_doc_off.stdout

    # Online doctor probe with mocked httpx.Client
    os.chmod(cfg_path, 0o600)

    def _mock_client(*args, **kwargs):
        return real_client_cls(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, text="Auth=SYNTH_TOK\nExpiry=9999999999\n")
            )
        )

    monkeypatch.setattr(httpx, "Client", _mock_client)
    res_doc_on = runner.invoke(cli, ["doctor", "--online"])
    assert res_doc_on.exit_code == 0
    assert "[OK] online_auth:" in res_doc_on.stdout

    def _mock_bad_auth(*args, **kwargs):
        return real_client_cls(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(403, text="Error=BadAuthentication\n")
            )
        )

    monkeypatch.setattr(httpx, "Client", _mock_bad_auth)
    res_doc_fail = runner.invoke(cli, ["doctor", "--online"])
    assert res_doc_fail.exit_code == 3
    assert "[ERROR] online_auth:" in res_doc_fail.stdout
    _assert_no_secrets(res_doc_fail.output)


def test_tui_accepts_short_f_and_rejects_saver_quota_conflict(
    runner: CliRunner, isolated_env: dict[str, Path]
):
    res_help = runner.invoke(cli, ["tui", "--help"])
    assert res_help.exit_code == 0
    assert "-f, --force" in res_help.stdout

    res_conflict = runner.invoke(cli, ["tui", "--saver", "--quota"])
    assert res_conflict.exit_code == 2
    assert "cannot be used together" in res_conflict.stderr


def test_cli_history_human_empty_and_table(
    runner: CliRunner, isolated_env: dict[str, Path]
):
    cfg_path = isolated_env["cfg_path"]
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    res_empty = runner.invoke(cli, ["history"])
    assert res_empty.exit_code == 0
    assert "No run history yet." in res_empty.stdout

    mgr.append_run_history(
        {
            "timestamp": "2026-12-01T10:00:00+00:00",
            "account_email": "alice@example.com",
            "total_files": 5,
            "uploaded": 4,
            "skipped": 1,
            "failed": 0,
            "cancelled": 0,
            "deleted": 2,
            "total_bytes": 2048,
            "elapsed_seconds": 1.5,
            "status": "completed",
            "roots": ["/tmp/dcim"],
            "failed_paths": [],
            "output_dir": "/tmp/dcim",
        }
    )
    mgr.append_run_history(
        {
            "timestamp": "2026-12-02T12:30:00+00:00",
            "account_email": "alice@example.com",
            "total_files": 3,
            "uploaded": 2,
            "skipped": 0,
            "failed": 1,
            "cancelled": 0,
            "deleted": 0,
            "total_bytes": 4096,
            "elapsed_seconds": 2.25,
            "status": "completed_with_errors",
            "roots": ["/tmp/trip"],
            "failed_paths": ["/tmp/trip/bad.jpg"],
            "output_dir": "/tmp/trip",
        }
    )

    res_all = runner.invoke(cli, ["history"])
    assert res_all.exit_code == 0
    assert "Run History" in res_all.stdout
    for hdr in ("Timestamp", "Account", "Status", "U/S/F/D", "Bytes", "Duration"):
        assert hdr in res_all.stdout
    assert "…" not in res_all.stdout
    assert "2026-12-02 12:30" in res_all.stdout
    assert "2026-12-01 10:00" in res_all.stdout
    assert "alice@example" in res_all.stdout
    assert "completed" in res_all.stdout
    assert "2/0/1/0" in res_all.stdout
    assert "4/1/0/2" in res_all.stdout
    assert "4.0KB" in res_all.stdout
    assert "2.25s" in res_all.stdout
    _assert_no_secrets(res_all.output)

    res_wide = runner.invoke(cli, ["history"], env={"COLUMNS": "120"})
    assert res_wide.exit_code == 0
    assert "alice@example.com" in res_wide.stdout
    assert "completed_with_errors" in res_wide.stdout

    res_lim = runner.invoke(cli, ["history", "--limit", "1"])
    assert res_lim.exit_code == 0
    assert "2026-12-02 12:30" in res_lim.stdout
    assert "2026-12-01 10:00" not in res_lim.stdout


def test_cli_ui_macos_launch_missing_and_non_macos(
    runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    popen_calls: list[list[str]] = []

    def fake_popen(cmd, *args, **kwargs):
        popen_calls.append(list(cmd))
        return object()

    monkeypatch.setattr(cli_mod.subprocess, "Popen", fake_popen)

    # 1. macOS search order includes GPIC_APP_PATH, /Applications, ~/Applications, repo macos/build
    fake_app = tmp_path / "CustomGPic.app"
    fake_app.mkdir()
    monkeypatch.setenv("GPIC_APP_PATH", str(fake_app))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    candidates = cli_mod._macos_app_candidates()
    assert candidates[0] == fake_app
    assert candidates[1] == Path("/Applications/GPic.app")
    assert candidates[2] == tmp_path / "home" / "Applications" / "GPic.app"
    assert candidates[3] == Path(cli_mod.__file__).resolve().parent.parent / "macos" / "build" / "GPic.app"

    # 2. macOS app found (no paths and with paths)
    monkeypatch.setattr(cli_mod.platform, "system", lambda: "Darwin")
    res_no_paths = runner.invoke(cli, ["ui"])
    assert res_no_paths.exit_code == 0
    assert "Launching GPic.app..." in res_no_paths.stdout
    assert popen_calls[-1] == ["open", str(fake_app)]

    res_with_paths = runner.invoke(cli, ["ui", "/tmp/a.jpg", "/tmp/folder"])
    assert res_with_paths.exit_code == 0
    assert "Launching GPic.app..." in res_with_paths.stdout
    assert popen_calls[-1] == ["open", "-a", str(fake_app), "/tmp/a.jpg", "/tmp/folder"]

    # 3. macOS app missing -> clear build + tui hint, exit 2
    popen_calls.clear()
    monkeypatch.setattr(cli_mod, "_macos_app_candidates", lambda: [tmp_path / "missing.app"])
    res_missing = runner.invoke(cli, ["ui"])
    assert res_missing.exit_code == 2
    assert "./macos/scripts/build_app.sh" in res_missing.stderr
    assert "gpic tui" in res_missing.stderr
    assert popen_calls == []

    # 4. Non-macOS -> exact hint to stderr, exit 2
    monkeypatch.setattr(cli_mod.platform, "system", lambda: "Linux")
    res_linux = runner.invoke(cli, ["ui"])
    assert res_linux.exit_code == 2
    assert (
        "Native GPic.app is currently macOS-only. Run 'gpic tui' for the interactive terminal UI."
        in res_linux.stderr
    )
    assert popen_calls == []

    # 5. gpic tui still coexists cleanly
    assert runner.invoke(cli, ["tui", "--help"]).exit_code == 0
