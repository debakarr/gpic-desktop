from __future__ import annotations

import ast
import asyncio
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
from gphotos.tui import (
    BrowseFolderModal,
    ConfirmActionModal,
    ConfirmDeleteModal,
    GpicTuiApp,
    HelpModal,
)
from gphotos.upload import UploadResult
from gphotos.upload_cache import UploadCache


SECRET_ANDROID_ID = "3f9a1b2c4d5e6f70"
SECRET_TOKEN = "aas_et/AKppIN-TUI-SUPER-SECRET-TOKEN"
SERVICE_PHOTOS = "oauth2:https://www.googleapis.com/auth/photos.native"
SERVICE_USERINFO = "oauth2:https://www.googleapis.com/auth/userinfo.profile"
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


def make_auth(email: str = "alice@example.com", service: str = SERVICE_PHOTOS) -> str:
    return (
        f"androidId={SECRET_ANDROID_ID}"
        f"&Email={email}"
        f"&Token={SECRET_TOKEN}"
        f"&service={service}"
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


@pytest.mark.parametrize("size", [(80, 24), (140, 40)])
def test_tui_layout_no_clipping_and_footer_visible(tmp_path: Path, size: tuple[int, int]):
    cfg_path = tmp_path / "config" / "config.json"
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    async def _run() -> None:
        app = GpicTuiApp(config=mgr)
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            w_max, h_max = size
            tabs = app.query_one("#main-tabs")

            # Queue row 1 & 2 fit cleanly
            tabs.active = "tab-queue"
            await pilot.pause()
            for wid in (
                "#queue-path-input",
                "#btn-queue-add",
                "#btn-queue-browse",
                "#btn-queue-remove",
                "#btn-queue-clear",
                "#btn-queue-rescan",
            ):
                r = app.query_one(wid).region
                assert r.width > 0 and r.height > 0
                assert r.right <= w_max and r.bottom <= h_max

            # Plan quality does not collapse to height=0; threads has fixed width 10
            tabs.active = "tab-plan"
            await pilot.pause()
            qual_r = app.query_one("#plan-quality").region
            thr_r = app.query_one("#plan-threads").region
            assert qual_r.height > 0 and qual_r.width > 10
            assert thr_r.width == 10 and thr_r.right <= w_max

            # Run filter buttons, Copy Error, and ProgressBar Bar fit cleanly
            tabs.active = "tab-run"
            await pilot.pause()
            for wid in (
                "#filter-all",
                "#filter-active",
                "#filter-uploaded",
                "#filter-skipped",
                "#filter-failed",
                "#btn-run-copy-error",
                "#run-overall-progress",
            ):
                r = app.query_one(wid).region
                assert r.width > 0 and r.height > 0
                assert r.right <= w_max and r.bottom <= h_max

            bar_r = app.query_one("#run-overall-progress Bar").region
            assert bar_r.width >= (w_max - 15)

            # Footer shows q Quit unclipped
            assert app.ENABLE_COMMAND_PALETTE is False
            footer_keys = list(app.query("Footer FooterKey"))
            quit_keys = [fk for fk in footer_keys if "Quit" in str(fk.render())]
            assert quit_keys, "Footer must display Quit binding"
            assert quit_keys[0].region.width > 0
            assert quit_keys[0].region.right <= w_max

    asyncio.run(_run())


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
            self.album_results = [{"album": "Holiday", "added": 2, "status": "ok"}]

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
            self._on_event("album_done", {"album": "Holiday", "added": 2, "status": "ok"})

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
            await app.wait_for_scan()
            await pilot.pause()

            inp.value = str(missing)
            inp.focus()
            await pilot.press("enter")
            await app.wait_for_scan()
            await pilot.pause()

            # No network or UploadManager instantiated during scan/plan
            assert FakeManager.instantiated == 0
            assert len(app.scan_result.files) == 3

            # Inspectable scan issues panel shows missing and unsupported paths
            issues_text = str(app.query_one("#queue-issues-panel").render())
            assert "PATH_MISSING" in issues_text
            assert str(missing) in issues_text
            assert "notes.txt" in issues_text

            # Switch to Plan tab via '2' and verify warnings & grouped AUTO album preview
            app.set_focus(None)
            await pilot.press("2")
            await pilot.pause()
            assert app.query_one("#main-tabs").active == "tab-plan"
            plan_warn = str(app.query_one("#plan-warnings").render())
            assert "missing" in plan_warn
            assert "unsupported" in plan_warn
            plan_summary = str(app.query_one("#plan-summary").render())
            assert "1 album(s): Holiday (3)" in plan_summary
            plan_preview = _table_text(app.query_one("#plan-preview-table"))
            assert "Holiday" in plan_preview

            # Start upload
            await pilot.click("#btn-plan-start")
            await app.wait_for_run()
            await pilot.pause()

            assert app.query_one("#main-tabs").active == "tab-run"
            assert FakeManager.instantiated == 1
            assert app.last_run_result is not None

            # Filter buttons display live counts
            assert app.query_one("#filter-all").label.plain == "All (3)"
            assert app.query_one("#filter-uploaded").label.plain == "Done (1)"
            assert app.query_one("#filter-skipped").label.plain == "Skipped (1)"
            assert app.query_one("#filter-failed").label.plain == "Failed (1)"

            # Verify completed/skipped/failed items STAY visible with media_key & reason
            run_table = app.query_one("#run-files-table")
            full_text = _table_text(run_table)
            assert "a_ok.jpg" in full_text and "uploaded" in full_text and "MK_OK" in full_text
            assert "b_skip.jpg" in full_text and "skipped" in full_text and "MK_SKIP" in full_text
            assert "c_fail.jpg" in full_text and "failed" in full_text and "Server 500" in full_text

            # Verify filters & search work cleanly and All restores all items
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

            search_inp = app.query_one("#run-search-input")
            search_inp.value = "b_skip"
            await pilot.pause()
            assert "b_skip.jpg" in _table_text(run_table)
            assert "a_ok.jpg" not in _table_text(run_table)
            search_inp.value = ""
            await pilot.pause()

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

            # History pane updated and Retry Failed targets selected row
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
            # Switch to Accounts tab via '4'
            await pilot.press("4")
            await pilot.pause()
            assert app.query_one("#main-tabs").active == "tab-accounts"

            acct_inp = app.query_one("#acct-auth-input")
            assert acct_inp.password is True

            acct_table_text = _table_text(app.query_one("#accounts-table"))
            assert "alice@example.com" in acct_table_text
            assert "active" in acct_table_text
            assert "present" in acct_table_text
            # Service column is compact 'photos.native', not full URL
            assert "photos.native" in acct_table_text
            assert "googleapis.com" not in acct_table_text
            _assert_no_secrets(acct_table_text)

            # Live inline validation preview: bad userinfo.profile vs valid photos.native
            acct_inp.value = make_auth("bob@example.com", service=SERVICE_USERINFO)
            await pilot.pause()
            preview = app.query_one("#acct-validation-preview")
            preview_text = str(preview.render())
            assert "userinfo.profile" in preview_text
            assert preview.has_class("error-line")
            _assert_no_secrets(preview_text)

            acct_inp.value = make_auth("bob@example.com")
            await pilot.pause()
            preview_text = str(preview.render())
            assert "bob@example.com" in preview_text
            assert "photos.native OK" in preview_text
            assert not preview.has_class("error-line")
            _assert_no_secrets(preview_text)

            # Add second account via masked input
            await pilot.click("#btn-acct-add")
            await pilot.pause()

            acct_table_text = _table_text(app.query_one("#accounts-table"))
            assert "bob@example.com" in acct_table_text
            _assert_no_secrets(acct_table_text)
            _assert_no_secrets(str(app.query_one("#accounts-status").render()))
            _assert_no_secrets(acct_inp.value)

            # Switch active to bob (row 1) and keep cursor stable on row 1
            tbl = app.query_one("#accounts-table")
            tbl.move_cursor(row=1)
            await pilot.click("#btn-acct-activate")
            await pilot.pause()
            assert mgr.config.selected_email == "bob@example.com"
            assert tbl.cursor_row == 1

            # Remove bob: opens confirmation modal, Cancel keeps bob, Confirm removes bob
            tbl.move_cursor(row=1)
            await pilot.click("#btn-acct-remove")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmActionModal)
            assert app.focused.id == "btn-remove-acct-cancel"
            await pilot.click("#btn-remove-acct-cancel")
            await pilot.pause()
            assert mgr.get_credential("bob@example.com") is not None

            await pilot.click("#btn-acct-remove")
            await pilot.pause()
            await pilot.click("#btn-remove-acct-confirm")
            await pilot.pause()
            assert mgr.get_credential("bob@example.com") is None
            assert "alice@example.com" in _table_text(tbl)

            # Removing last account disables Set Active/Remove and shows adb hint
            tbl.move_cursor(row=0)
            await pilot.click("#btn-acct-remove")
            await pilot.pause()
            await pilot.click("#btn-remove-acct-confirm")
            await pilot.pause()
            assert app.query_one("#btn-acct-activate").disabled is True
            assert app.query_one("#btn-acct-remove").disabled is True
            assert "adb logcat | grep photos.native" in str(app.query_one("#accounts-status").render())

    asyncio.run(_run())


def test_tui_keyboard_bindings_focus_modal_safety_and_cancel_on_quit(tmp_path: Path):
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

            # '1'-'5' and '[' / ']' switch panes cleanly
            await pilot.press("2")
            assert tabs.active == "tab-plan"
            await pilot.press("3")
            assert tabs.active == "tab-run"
            await pilot.press("4")
            assert tabs.active == "tab-accounts"
            await pilot.press("5")
            assert tabs.active == "tab-history"
            await pilot.press("1")
            assert tabs.active == "tab-queue"
            await pilot.press("]")
            assert tabs.active == "tab-plan"
            await pilot.press("[")
            assert tabs.active == "tab-queue"

            # Space on DataTable or Checkbox must NOT hijack and start upload
            app.query_one("#queue-roots-table").focus()
            await pilot.press("space")
            await pilot.pause()
            assert not app._is_running
            assert not isinstance(app.screen, ConfirmDeleteModal)

            chk_rec = app.query_one("#chk-recursive")
            before_rec = chk_rec.value
            chk_rec.focus()
            await pilot.press("space")
            await pilot.pause()
            assert chk_rec.value is (not before_rec)
            assert not app._is_running

            # '?' opens HelpModal (text reflects '1-5' and 's' / 'c') and Escape closes it
            app.set_focus(None)
            await pilot.press("question_mark")
            await pilot.pause()
            assert isinstance(app.screen, HelpModal)
            help_text = str(app.screen.query_one("#help-body").render())
            assert "1-5" in help_text and "s           Start" in help_text
            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, HelpModal)

            # 'a' focuses add-path input; typing '2qrs' inside Input does not trigger shortcuts; Escape blurs
            await pilot.press("2")
            await pilot.press("a")
            await pilot.pause()
            assert tabs.active == "tab-queue"
            assert app.focused.id == "queue-path-input"
            await pilot.press("2", "q", "r", "s")
            await pilot.pause()
            assert tabs.active == "tab-queue"
            assert app.query_one("#queue-path-input").value == "2qrs"
            app.query_one("#queue-path-input").value = ""
            await pilot.press("escape")
            await pilot.pause()
            assert app.focused is None

            # 'r' loads failed files from history into Queue
            await pilot.press("r")
            await app.wait_for_scan()
            await pilot.pause()
            assert tabs.active == "tab-queue"
            assert str(img) in _table_text(app.query_one("#queue-roots-table"))

            # 's' with delete=True opens ConfirmDeleteModal with #btn-del-cancel focused by default
            app.set_focus(None)
            await pilot.press("s")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmDeleteModal)
            assert app.focused.id == "btn-del-cancel"

            # Tab / Shift+Tab move focus inside ConfirmDeleteModal
            await pilot.press("tab")
            await pilot.pause()
            assert app.focused.id == "btn-del-confirm"
            await pilot.press("shift+tab")
            await pilot.pause()
            assert app.focused.id == "btn-del-cancel"
            await pilot.press("shift+tab")
            await pilot.pause()
            assert app.focused.id == "btn-del-keep"

            await pilot.click("#btn-del-cancel")
            await pilot.pause()
            assert not isinstance(app.screen, ConfirmDeleteModal)
            assert img.exists()

            # Confirm delete -> starts run -> 'c' prompts cancel confirm -> confirms cancel
            await pilot.press("s")
            await pilot.pause()
            await pilot.click("#btn-del-confirm")
            await pilot.pause()
            assert started_evt.wait(timeout=2.0)

            app.set_focus(None)
            await pilot.press("c")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmActionModal)
            await pilot.click("#btn-cancel-run-confirm")
            await app.wait_for_run()
            await pilot.pause()
            assert app.last_run_result is not None
            assert app.last_run_result.cancelled is True
            assert img.exists()
            assert "Press 'r'" in str(app.query_one("#run-error-detail").render())

            await pilot.press("q")
            await pilot.pause()

        assert img.exists()

    asyncio.run(_run())


def test_tui_quit_during_active_run_confirms_cancels_and_persists_history(tmp_path: Path):
    cfg_path = tmp_path / "config" / "config.json"
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    img = tmp_path / "shot.jpg"
    img.write_bytes(b"123456")

    started_evt = threading.Event()
    cancelled_evt = threading.Event()

    class SlowRunManager:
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
            initial_paths=[str(tmp_path)],
            manager_cls=SlowRunManager,
            auto_threads_fn=SlowRunManager.auto_threads,
        )
        async with app.run_test(size=(80, 24)) as pilot:
            await app.wait_for_scan()
            await pilot.press("s")
            await pilot.pause()
            assert started_evt.wait(timeout=2.0)

            app.set_focus(None)
            await pilot.press("q")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmActionModal)
            assert app.focused.id == "btn-quit-cancel"
            await pilot.click("#btn-quit-confirm")
            await pilot.pause()

        assert img.exists()
        history = mgr.load_run_history()
        assert len(history) == 1
        assert history[0]["status"] == "cancelled"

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
            await app.wait_for_scan()
            await pilot.press("2")
            await pilot.pause()
            # Plan delete danger banner must be visible with error-line
            danger = app.query_one("#plan-delete-danger")
            assert danger.display is True
            assert danger.has_class("error-line")
            assert "permanently deleted" in str(danger.render())

            await pilot.click("#btn-plan-start")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmDeleteModal)
            await pilot.click("#btn-del-confirm")
            await app.wait_for_run()
            await pilot.pause()

            assert not img_ok.exists()
            assert img_fail.exists()

    asyncio.run(_run())


def test_tui_queue_normalization_live_ext_browse_and_delete_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    fake_home = tmp_path / "fakehome"
    photos = fake_home / "Photos"
    sub = photos / "Sub"
    sub.mkdir(parents=True)
    (photos / "a.jpg").write_bytes(b"111")
    (photos / "b.png").write_bytes(b"222")
    (sub / "c.jpg").write_bytes(b"333")
    monkeypatch.setenv("HOME", str(fake_home))

    cfg_path = tmp_path / "config" / "config.json"
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    async def _run() -> None:
        app = GpicTuiApp(config=mgr)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            inp = app.query_one("#queue-path-input")

            # Add ~/Photos and trailing-slash absolute path -> normalized and deduped
            inp.value = "~/Photos"
            await pilot.click("#btn-queue-add")
            await app.wait_for_scan()
            await pilot.pause()
            assert len(app._roots) == 1

            inp.value = f"{photos}/"
            await pilot.click("#btn-queue-add")
            await app.wait_for_scan()
            await pilot.pause()
            assert len(app._roots) == 1

            # Live-sync #queue-ext-input without pressing Enter/Rescan, then toggle Recursive
            ext_inp = app.query_one("#queue-ext-input")
            ext_inp.value = ".jpg"
            await pilot.click("#chk-recursive")
            await app.wait_for_scan()
            await pilot.pause()
            assert len(app.scan_result.files) == 2
            assert all(f.path.endswith(".jpg") for f in app.scan_result.files)

            # Browse modal opens on #btn-queue-browse and adds folder on Select
            extra = tmp_path / "Extra"
            extra.mkdir()
            (extra / "d.jpg").write_bytes(b"444")
            await pilot.click("#btn-queue-browse")
            await pilot.pause()
            assert isinstance(app.screen, BrowseFolderModal)
            app.screen._selected_path = str(extra)
            await pilot.click("#btn-browse-select")
            await app.wait_for_scan()
            await pilot.pause()
            assert len(app._roots) == 2

            # Delete key on #queue-roots-table removes selected root
            tbl = app.query_one("#queue-roots-table")
            tbl.focus()
            tbl.move_cursor(row=1)
            await pilot.press("delete")
            await app.wait_for_scan()
            await pilot.pause()
            assert len(app._roots) == 1

    asyncio.run(_run())


def test_tui_plan_controls_validation_cap_notice_and_proxy_redaction(tmp_path: Path):
    cfg_path = tmp_path / "config" / "config.json"
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    trip = tmp_path / "Trip"
    beach = tmp_path / "Beach"
    trip.mkdir()
    beach.mkdir()
    for i in range(205):
        (trip / f"img_{i:03d}.jpg").write_bytes(b"x")
    (beach / "b.jpg").write_bytes(b"y")

    async def _run() -> None:
        app = GpicTuiApp(
            config=mgr,
            initial_paths=[str(trip), str(beach)],
            album="AUTO",
            proxy="http://user:secretpass@proxy.local:8080",
        )
        async with app.run_test(size=(80, 24)) as pilot:
            await app.wait_for_scan()
            await pilot.press("2")
            await pilot.pause()

            # #plan-account disallows blank when accounts exist
            acct_sel = app.query_one("#plan-account")
            assert acct_sel._allow_blank is False

            # Grouped AUTO album preview & 200-row cap notice & redacted proxy
            summary_text = str(app.query_one("#plan-summary").render())
            assert "2 album(s): Trip (205), Beach (1)" in summary_text
            assert "secretpass" not in summary_text
            assert "[REDACTED]" in summary_text

            note = app.query_one("#plan-preview-note")
            assert note.display is True
            assert "Showing first 200 of 206 files" in str(note.render())

            # Invalid #plan-threads shows inline error and clears when valid
            thr_inp = app.query_one("#plan-threads")
            thr_err = app.query_one("#plan-threads-error")
            thr_inp.value = "abc"
            await pilot.pause()
            assert thr_err.display is True
            thr_inp.value = "99"
            await pilot.pause()
            assert thr_err.display is True
            thr_inp.value = "4"
            await pilot.pause()
            assert thr_err.display is False
            assert app._thread_count == 4

    asyncio.run(_run())


def test_tui_run_byte_speed_resume_exclusion_and_neutral_detail(tmp_path: Path):
    cfg_path = tmp_path / "config" / "config.json"
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    f_skip = tmp_path / "skip.jpg"
    f_res = tmp_path / "resume.jpg"
    f_skip.write_bytes(b"a" * 1000)
    f_res.write_bytes(b"b" * 1000)

    async def _run() -> None:
        app = GpicTuiApp(config=mgr, initial_paths=[str(tmp_path)])
        async with app.run_test(size=(80, 24)) as pilot:
            await app.wait_for_scan()
            await pilot.press("3")
            await pilot.pause()

            # Idle empty state
            assert "Queue files" in str(app.query_one("#run-status-header").render())
            assert not app.query_one("#run-error-detail").has_class("error-line")

            # Simulate active run state with 1 skipped (1000B) and 1 resumed (600B resumed, 800B total uploaded -> 200B new)
            app._is_running = True
            app._run_start_mono = time.monotonic() - 2.0
            app._run_order = [str(f_skip), str(f_res)]
            app._run_rows = {}
            from gphotos.tui import _RunFileState
            app._run_rows[str(f_skip)] = _RunFileState(str(f_skip), "skip.jpg", 1000, status="queued", total_bytes=1000)
            app._run_rows[str(f_res)] = _RunFileState(str(f_res), "resume.jpg", 1000, status="queued", total_bytes=1000)
            app._rebuild_run_table()

            app._handle_core_event(
                TrackerFileProgress  # verify via CoreFileProgress
                if False
                else __import__("gphotos.core", fromlist=["FileProgress"]).FileProgress(
                    file_path=str(f_skip),
                    file_name="skip.jpg",
                    status="skipped",
                    bytes_uploaded=1000,
                    total_bytes=1000,
                )
            )
            app._handle_core_event(
                __import__("gphotos.core", fromlist=["FileProgress"]).FileProgress(
                    file_path=str(f_res),
                    file_name="resume.jpg",
                    status="uploading",
                    bytes_uploaded=800,
                    total_bytes=1000,
                    resume_offset=600,
                )
            )
            await pilot.pause()

            transferred, effective_total = app._overall_byte_progress()
            assert transferred == 200
            assert effective_total == 400
            header_text = str(app.query_one("#run-status-header").render())
            assert "50%" in header_text
            assert "200.0B/400.0B" in header_text

            # Selecting non-error row keeps #run-error-detail neutrally styled
            tbl = app.query_one("#run-files-table")
            tbl.move_cursor(row=0)
            await pilot.pause()
            detail = app.query_one("#run-error-detail")
            assert not detail.has_class("error-line")

            # Failed row styles #run-error-detail with error-line + error_code + hint + full path
            app._handle_core_event(
                __import__("gphotos.core", fromlist=["FileResult"]).FileResult(
                    path=str(f_res),
                    status="failed",
                    reason="Rate limit exceeded",
                    error="Rate limit exceeded",
                    error_code="rate_limited",
                )
            )
            await pilot.pause()
            assert detail.has_class("error-line")
            detail_text = str(detail.render())
            assert "[rate_limited]" in detail_text
            assert str(f_res) in detail_text
            assert "Hint:" in detail_text
            app._is_running = False

    asyncio.run(_run())


def test_tui_history_retry_targets_selected_row_only_and_open_does_not_clobber_detail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    cfg_path = tmp_path / "config" / "config.json"
    mgr = ConfigManager(cfg_path)
    mgr.add_credential(make_auth("alice@example.com"))
    mgr.set_active("alice@example.com")

    img1 = tmp_path / "old_fail.jpg"
    img1.write_bytes(b"111")

    # Oldest entry (row 1 after prepending newest) has failed_paths
    mgr.append_run_history(
        {
            "timestamp": "2026-12-01T08:00:00+00:00",
            "account_email": "alice@example.com",
            "total_files": 1,
            "uploaded": 0,
            "skipped": 0,
            "failed": 1,
            "cancelled": 0,
            "deleted": 0,
            "total_bytes": 10,
            "elapsed_seconds": 1.25,
            "status": "completed_with_errors",
            "roots": [str(tmp_path)],
            "failed_paths": [str(img1)],
            "output_dir": str(tmp_path),
        }
    )
    # Newest entry (row 0) has 0 failures
    mgr.append_run_history(
        {
            "timestamp": "2026-12-01T09:00:00+00:00",
            "account_email": "alice@example.com",
            "total_files": 2,
            "uploaded": 1,
            "skipped": 0,
            "failed": 0,
            "cancelled": 1,
            "deleted": 1,
            "total_bytes": 20,
            "elapsed_seconds": 2.5,
            "status": "cancelled",
            "roots": [str(tmp_path)],
            "failed_paths": [],
            "output_dir": str(tmp_path),
        }
    )

    monkeypatch.setattr("gphotos.tui._open_folder", lambda p: (True, f"Opened {p}"))

    async def _run() -> None:
        app = GpicTuiApp(config=mgr)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("5")
            await pilot.pause()

            hist_tbl = app.query_one("#history-table")
            hist_text = _table_text(hist_tbl)
            assert "2026-12-01 09:00" in hist_text
            assert "1up/0sk/0fl/1cn/1dl" in hist_text

            detail_before = str(app.query_one("#history-detail").render())
            assert "Duration: 2.50s" in detail_before
            assert "Deleted: 1" in detail_before

            # Open Folder must not overwrite #history-detail
            await pilot.click("#btn-hist-open")
            await pilot.pause()
            assert str(app.query_one("#history-detail").render()) == detail_before

            # Row 0 has 0 failures -> Retry Failed button must NOT load row 1's failures!
            hist_tbl.move_cursor(row=0)
            await pilot.click("#btn-hist-retry")
            await pilot.pause()
            assert app.query_one("#main-tabs").active == "tab-history"
            assert app._roots == []

            # Selecting row 1 (which has old_fail.jpg) loads old_fail.jpg into Queue
            hist_tbl.move_cursor(row=1)
            await pilot.pause(0.35)
            assert "old_fail.jpg" in str(app.query_one("#history-detail").render())
            await pilot.click("#btn-hist-retry")
            await app.wait_for_scan()
            await pilot.pause()
            assert app.query_one("#main-tabs").active == "tab-queue"
            assert app._roots == [str(img1)]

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

    res_nontty = runner.invoke(cli, ["tui"])
    assert res_nontty.exit_code == 2
    assert "TTY" in res_nontty.stderr
    assert not ANSI_RE.search(res_nontty.stdout)
    assert not ANSI_RE.search(res_nontty.stderr)

    monkeypatch.setattr(cli_mod, "_is_interactive_tty", lambda: True)
    res_dumb = runner.invoke(cli, ["tui", str(img)], env={"TERM": "dumb"})
    assert res_dumb.exit_code == 2
    assert "TERM=dumb" in res_dumb.stderr
    assert not ANSI_RE.search(res_dumb.stdout)
    assert not ANSI_RE.search(res_dumb.stderr)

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
            await app.wait_for_scan()
            await pilot.pause()
            assert len(app.scan_result.files) == 2

            await pilot.click("#chk-recursive")
            await app.wait_for_scan()
            await pilot.pause()
            assert len(app.scan_result.files) == 3

            ext_inp = app.query_one("#queue-ext-input")
            ext_inp.value = ".jpg"
            await pilot.click("#btn-queue-rescan")
            await app.wait_for_scan()
            await pilot.pause()
            assert len(app.scan_result.files) == 2
            assert all(f.path.endswith(".jpg") for f in app.scan_result.files)

            hist_text = _table_text(app.query_one("#history-table"))
            assert "alice@example.com" in hist_text
            assert "2up/0sk/0fl" in hist_text

    asyncio.run(_run())
