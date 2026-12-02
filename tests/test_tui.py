from __future__ import annotations

import ast
import asyncio
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
from click.testing import CliRunner

import gphotos.cli as cli_mod
import gphotos.rich_display as rich_display_mod
from gphotos.cli import cli
from gphotos.config import ConfigManager
from gphotos.core import DeletePolicy, UploadOptions, plan as core_plan, run as core_run, scan as core_scan
from gphotos.progress import FileProgress as TrackerFileProgress, ProgressTracker
from gphotos.tui import ConfirmDeleteModal, GpicTuiApp, HelpModal
from gphotos.upload import UploadResult
from gphotos.upload_cache import UploadCache


SECRET_ANDROID_ID = "3f9a1b2c4d5e6f70"
SECRET_TOKEN = "aas_et/AKppIN-TUI-SUPER-SECRET-TOKEN"
SERVICE_PHOTOS = "oauth2:https://www.googleapis.com/auth/photos.native"
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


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
    assert "aas_et/" not in text


def _table_text(table) -> str:
    lines: list[str] = []
    for row_key in table.rows.keys():
        vals = table.get_row(row_key)
        lines.append(" | ".join(str(v) for v in vals))
    return "\n".join(lines)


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


def test_tui_has_no_private_upload_manager_access():
    tui_source = Path(__file__).resolve().parent.parent / "gphotos" / "tui.py"
    tree = ast.parse(tui_source.read_text(encoding="utf-8"))
    forbidden = {"_scan_files", "_threads", "_on_event"}
    found = [
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and node.attr in forbidden
    ]
    assert found == []


def test_base_cli_does_not_import_textual():
    repo_root = Path(__file__).resolve().parent.parent
    code = """
import sys
sys.modules["textual"] = None
from click.testing import CliRunner
from gphotos.cli import cli
res = CliRunner().invoke(cli, ["--help"])
assert res.exit_code == 0
"""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_tui_queue_plan_run_flow_and_core_parity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    cfg_path = tmp_path / "config" / "config.json"
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    album_dir = tmp_path / "Holiday"
    album_dir.mkdir()
    img_ok = album_dir / "a_ok.jpg"
    img_skip = album_dir / "b_skip.jpg"
    img_fail = album_dir / "c_fail.jpg"
    txt_bad = album_dir / "notes.txt"
    missing = tmp_path / "missing_folder"
    for p in (img_ok, img_skip, img_fail):
        p.write_bytes(b"img-bytes-1234")
    txt_bad.write_text("not media", encoding="utf-8")

    monkeypatch.setattr(
        httpx,
        "Client",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("TUI must not open network before Start")),
    )

    class FakeManager:
        instantiated = 0

        def __init__(self, **kwargs):
            FakeManager.instantiated += 1
            self._on_event = kwargs["on_event"]
            self.progress = ProgressTracker()
            self.results: list[UploadResult] = []

        @staticmethod
        def auto_threads(files):
            return 2

        def start(self, paths, files=None):
            outcomes = [
                UploadResult(str(img_ok), True, "MK_OK", status="uploaded", reason="Uploaded", verification="committed"),
                UploadResult(str(img_skip), True, "MK_SKIP", status="skipped", reason="Exact SHA-1 match", verification="sha1_match"),
                UploadResult(str(img_fail), False, "", error="Server 500", status="failed", reason="Server 500", error_code="UPLOAD_FAILED"),
            ]
            for ur in outcomes:
                fp = TrackerFileProgress(Path(ur.file_path).name, 14)
                fp.status = "uploading"
                fp.bytes_uploaded = 7
                self.progress.files[ur.file_path] = fp
                self._on_event("file_progress", fp)
                self.results.append(ur)
                self._on_event("file_result", ur)

        def cancel(self):
            pass

    async def _run() -> None:
        app = GpicTuiApp(
            config=mgr,
            album="AUTO",
            manager_cls=FakeManager,
            auto_threads_fn=FakeManager.auto_threads,
        )
        async with app.run_test(size=(80, 24)) as pilot:
            # Queue: add folder via Add button and missing path via Enter submit
            inp = app.query_one("#queue-path-input")
            inp.value = str(album_dir)
            await pilot.click("#btn-queue-add")
            await pilot.pause()
            inp.value = str(missing)
            inp.focus()
            await pilot.press("enter")
            await pilot.pause()

            # No network or UploadManager instantiated during scan/plan
            assert FakeManager.instantiated == 0
            assert len(app.scan_result.files) == 3

            # Switch to Plan tab and verify warnings & AUTO album preview
            await pilot.press("tab")
            await pilot.pause()
            assert app.query_one("#main-tabs").active == "tab-plan"
            plan_warn = str(app.query_one("#plan-warnings").render())
            assert "missing" in plan_warn
            assert "unsupported" in plan_warn
            plan_preview = _table_text(app.query_one("#plan-preview-table"))
            assert "Holiday" in plan_preview

            # Start upload
            await pilot.click("#btn-plan-start")
            await app.wait_for_run()
            await pilot.pause()

            assert app.query_one("#main-tabs").active == "tab-run"
            assert FakeManager.instantiated == 1
            assert app.last_run_result is not None

            # Verify completed/skipped/failed items STAY visible with media_key & reason
            run_table = app.query_one("#run-files-table")
            full_text = _table_text(run_table)
            assert "a_ok.jpg" in full_text and "uploaded" in full_text and "MK_OK" in full_text
            assert "b_skip.jpg" in full_text and "skipped" in full_text and "MK_SKIP" in full_text
            assert "c_fail.jpg" in full_text and "failed" in full_text and "Server 500" in full_text

            # Verify filters work cleanly and All restores all items
            await pilot.click("#filter-uploaded")
            await pilot.pause()
            assert "a_ok.jpg" in _table_text(run_table)
            assert "c_fail.jpg" not in _table_text(run_table)
            await pilot.click("#filter-failed")
            await pilot.pause()
            assert "c_fail.jpg" in _table_text(run_table)
            assert "a_ok.jpg" not in _table_text(run_table)
            await pilot.click("#filter-all")
            await pilot.pause()
            assert "a_ok.jpg" in _table_text(run_table)
            assert "c_fail.jpg" in _table_text(run_table)

            # Compare TUI RunResult with direct core.run() result
            direct_scan = core_scan([str(album_dir), str(missing)])
            direct_plan = core_plan(
                direct_scan,
                UploadOptions(threads=0, album="AUTO", delete_policy=DeletePolicy.KEEP),
                mgr.get_credential("alice@example.com"),
                auto_threads_fn=FakeManager.auto_threads,
            )
            direct_res = core_run(direct_plan, manager_cls=FakeManager)
            assert [
                (r.path, r.status, r.media_key, r.reason, r.deleted, r.error_code)
                for r in app.last_run_result.results
            ] == [
                (r.path, r.status, r.media_key, r.reason, r.deleted, r.error_code)
                for r in direct_res.results
            ]

            # History pane updated and Retry Failed populates Queue
            history = mgr.load_run_history()
            assert len(history) == 1
            assert history[0]["failed_paths"] == [str(img_fail)]

    asyncio.run(_run())


def test_tui_accounts_pane_never_renders_tokens_or_android_id(tmp_path: Path):
    cfg_path = tmp_path / "config" / "config.json"
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    async def _run() -> None:
        app = GpicTuiApp(config=mgr)
        async with app.run_test(size=(80, 24)) as pilot:
            # Switch to Accounts tab (Queue -> Plan -> Run -> Accounts)
            await pilot.press("tab", "tab", "tab")
            await pilot.pause()
            assert app.query_one("#main-tabs").active == "tab-accounts"

            acct_inp = app.query_one("#acct-auth-input")
            assert acct_inp.password is True

            acct_table_text = _table_text(app.query_one("#accounts-table"))
            assert "alice@example.com" in acct_table_text
            assert "active" in acct_table_text
            assert "present" in acct_table_text
            _assert_no_secrets(acct_table_text)

            # Add second account via masked input
            acct_inp.value = make_auth("bob@example.com")
            await pilot.click("#btn-acct-add")
            await pilot.pause()

            acct_table_text = _table_text(app.query_one("#accounts-table"))
            assert "bob@example.com" in acct_table_text
            _assert_no_secrets(acct_table_text)
            _assert_no_secrets(str(app.query_one("#accounts-status").render()))
            _assert_no_secrets(acct_inp.value)

            # Switch active to bob (row 1)
            tbl = app.query_one("#accounts-table")
            tbl.move_cursor(row=1)
            await pilot.click("#btn-acct-activate")
            await pilot.pause()
            assert mgr.config.selected_email == "bob@example.com"

            # Remove bob
            tbl.move_cursor(row=1)
            await pilot.click("#btn-acct-remove")
            await pilot.pause()
            assert mgr.get_credential("bob@example.com") is None
            assert "alice@example.com" in _table_text(tbl)

    asyncio.run(_run())


def test_tui_keyboard_bindings_and_cancel_and_never_delete_on_quit(tmp_path: Path):
    cfg_path = tmp_path / "config" / "config.json"
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    img = tmp_path / "shot.jpg"
    img.write_bytes(b"123456")

    mgr.append_run_history(
        {
            "timestamp": "2026-12-01T10:00:00+00:00",
            "account_email": "alice@example.com",
            "total_files": 1,
            "uploaded": 0,
            "skipped": 0,
            "failed": 1,
            "cancelled": 0,
            "deleted": 0,
            "total_bytes": 6,
            "elapsed_seconds": 0.2,
            "status": "completed_with_errors",
            "roots": [str(tmp_path)],
            "failed_paths": [str(img)],
            "output_dir": str(tmp_path),
        }
    )

    started_evt = threading.Event()
    cancelled_evt = threading.Event()

    class SlowCancelManager:
        def __init__(self, **kwargs):
            self._on_event = kwargs["on_event"]
            self.progress = ProgressTracker()
            self.results: list[UploadResult] = []

        @staticmethod
        def auto_threads(files):
            return 1

        def start(self, paths, files=None):
            started_evt.set()
            cancelled_evt.wait(timeout=3.0)

        def cancel(self):
            cancelled_evt.set()
            self._on_event("cancelled", None)

    async def _run() -> None:
        app = GpicTuiApp(
            config=mgr,
            delete=True,
            manager_cls=SlowCancelManager,
            auto_threads_fn=SlowCancelManager.auto_threads,
        )
        async with app.run_test(size=(80, 24)) as pilot:
            tabs = app.query_one("#main-tabs")
            assert tabs.active == "tab-queue"

            # 'tab' switches through all 5 panes and wraps
            await pilot.press("tab")
            assert tabs.active == "tab-plan"
            await pilot.press("tab")
            assert tabs.active == "tab-run"
            await pilot.press("tab")
            assert tabs.active == "tab-accounts"
            await pilot.press("tab")
            assert tabs.active == "tab-history"
            await pilot.press("tab")
            assert tabs.active == "tab-queue"

            # '?' opens HelpModal and Escape closes it
            await pilot.press("question_mark")
            await pilot.pause()
            assert isinstance(app.screen, HelpModal)
            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, HelpModal)

            # 'a' focuses add-path input
            await pilot.press("tab")
            await pilot.press("a")
            await pilot.pause()
            assert tabs.active == "tab-queue"
            assert app.focused.id == "queue-path-input"

            # 'r' loads failed files from history into Queue
            app.set_focus(None)
            await pilot.press("r")
            await pilot.pause()
            assert tabs.active == "tab-queue"
            assert str(img) in _table_text(app.query_one("#queue-roots-table"))

            # 'space' with delete=True opens ConfirmDeleteModal (not silent delete!)
            app.set_focus(None)
            await pilot.press("space")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmDeleteModal)
            await pilot.click("#btn-del-cancel")
            await pilot.pause()
            assert not isinstance(app.screen, ConfirmDeleteModal)
            assert img.exists()

            # Confirm delete -> starts run -> 'space' cancels -> 'q' quits without deleting
            await pilot.press("space")
            await pilot.pause()
            await pilot.click("#btn-del-confirm")
            await pilot.pause()
            assert started_evt.wait(timeout=2.0)

            app.set_focus(None)
            await pilot.press("space")
            await app.wait_for_run()
            await pilot.pause()
            assert app.last_run_result is not None
            assert app.last_run_result.cancelled is True
            assert img.exists()

            await pilot.press("q")
            await pilot.pause()

        assert img.exists()

    asyncio.run(_run())


def test_tui_delete_modal_confirm_deletes_verified_only(tmp_path: Path):
    cfg_path = tmp_path / "config" / "config.json"
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    img_ok = tmp_path / "ok.jpg"
    img_fail = tmp_path / "fail.jpg"
    img_ok.write_bytes(b"ok-bytes")
    img_fail.write_bytes(b"fail-bytes")

    class DeleteFakeManager:
        def __init__(self, **kwargs):
            self._on_event = kwargs["on_event"]
            self.progress = ProgressTracker()
            self.results: list[UploadResult] = []

        @staticmethod
        def auto_threads(files):
            return 1

        def start(self, paths, files=None):
            for ur in (
                UploadResult(str(img_ok), True, "MK_DEL", status="uploaded", reason="Uploaded", verification="committed"),
                UploadResult(str(img_fail), False, "", error="Net err", status="failed", reason="Net err", error_code="NETWORK_ERROR"),
            ):
                self.results.append(ur)
                self._on_event("file_result", ur)

        def cancel(self):
            pass

    async def _run() -> None:
        app = GpicTuiApp(
            config=mgr,
            initial_paths=[str(tmp_path)],
            delete=True,
            manager_cls=DeleteFakeManager,
            auto_threads_fn=DeleteFakeManager.auto_threads,
        )
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("tab")
            await pilot.click("#btn-plan-start")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmDeleteModal)
            await pilot.click("#btn-del-confirm")
            await app.wait_for_run()
            await pilot.pause()

            assert not img_ok.exists()
            assert img_fail.exists()

    asyncio.run(_run())


def test_cli_tui_non_tty_and_term_dumb_fallbacks(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    cfg_path = isolated_env["cfg_path"]
    tmp_path = isolated_env["tmp_path"]
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    img = tmp_path / "photo.jpg"
    img.write_bytes(b"12345")

    # 1. Non-TTY without --yes exits cleanly with status 2 and no ANSI escapes
    res_nontty = runner.invoke(cli, ["tui"])
    assert res_nontty.exit_code == 2
    assert "TTY" in res_nontty.stderr
    assert not ANSI_RE.search(res_nontty.stdout)
    assert not ANSI_RE.search(res_nontty.stderr)

    # 2. TERM=dumb even when TTY is True exits cleanly with status 2 and no ANSI escapes
    monkeypatch.setattr(cli_mod, "_is_interactive_tty", lambda: True)
    res_dumb = runner.invoke(cli, ["tui", str(img)], env={"TERM": "dumb"})
    assert res_dumb.exit_code == 2
    assert "TERM=dumb" in res_dumb.stderr
    assert not ANSI_RE.search(res_dumb.stdout)
    assert not ANSI_RE.search(res_dumb.stderr)

    # 3. Non-TTY / TERM=dumb with PATHS and --yes falls back to plain line upload
    monkeypatch.setattr(
        rich_display_mod,
        "Live",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("rich.Live must not run in fallback")),
    )

    class FallbackManager:
        def __init__(self, **kwargs):
            self._on_event = kwargs["on_event"]
            self.progress = ProgressTracker()
            self.results: list[UploadResult] = []

        @staticmethod
        def auto_threads(files):
            return 1

        def start(self, paths, files=None):
            ur = UploadResult(str(img), True, "MK_FALLBACK", status="uploaded", reason="Uploaded", verification="committed")
            self.results.append(ur)
            self._on_event("file_result", ur)

        def cancel(self):
            pass

    monkeypatch.setattr(cli_mod, "UploadManager", FallbackManager)
    res_fallback = runner.invoke(cli, ["tui", "--yes", str(img)], env={"TERM": "dumb"})
    assert res_fallback.exit_code == 0
    assert "falling back to plain line upload" in res_fallback.stderr
    assert "MK_FALLBACK" in res_fallback.stdout
    assert not ANSI_RE.search(res_fallback.stdout)
    assert not ANSI_RE.search(res_fallback.stderr)


def test_cli_tui_missing_textual_prints_install_hint(
    runner: CliRunner, isolated_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(cli_mod, "_is_interactive_tty", lambda: True)
    monkeypatch.setitem(sys.modules, "textual", None)

    res = runner.invoke(cli, ["tui"], env={"TERM": "xterm-256color"})
    assert res.exit_code == 2
    assert "pip install 'gpic-desktop[tui]'" in res.stderr


def test_tui_queue_ext_filter_and_history_last_run_fallback(tmp_path: Path):
    cfg_path = tmp_path / "config" / "config.json"
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")
    # Seed only last_run.json (no run_history.json) to test fallback
    mgr.save_last_run(
        {
            "timestamp": "2026-12-01T09:00:00+00:00",
            "account_email": "alice@example.com",
            "total_files": 2,
            "uploaded": 2,
            "skipped": 0,
            "failed": 0,
            "cancelled": 0,
            "deleted": 0,
            "total_bytes": 100,
            "elapsed_seconds": 0.5,
            "status": "completed",
        }
    )

    media_dir = tmp_path / "Mix"
    sub_dir = media_dir / "Sub"
    sub_dir.mkdir(parents=True)
    (media_dir / "a.jpg").write_bytes(b"111")
    (media_dir / "b.png").write_bytes(b"222")
    (sub_dir / "c.jpg").write_bytes(b"333")

    async def _run() -> None:
        app = GpicTuiApp(config=mgr, initial_paths=[str(media_dir)])
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            assert len(app.scan_result.files) == 2

            # Toggle recursive ON -> picks up Sub/c.jpg
            await pilot.click("#chk-recursive")
            await pilot.pause()
            assert len(app.scan_result.files) == 3

            # Extension filter .jpg -> only 2 jpg files
            ext_inp = app.query_one("#queue-ext-input")
            ext_inp.value = ".jpg"
            await pilot.click("#btn-queue-rescan")
            await pilot.pause()
            assert len(app.scan_result.files) == 2
            assert all(f.path.endswith(".jpg") for f in app.scan_result.files)

            # History tab shows last_run.json fallback row
            hist_text = _table_text(app.query_one("#history-table"))
            assert "alice@example.com" in hist_text
            assert "2up/0sk/0fl" in hist_text

    asyncio.run(_run())
