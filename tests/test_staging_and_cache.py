from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner

from gphotos.cli import cli
from gphotos.config import Credential
from gphotos.upload import UploadManager
from gphotos.upload_cache import MediaHashCache


class _FakeUploadAPI:
    def __init__(self, *, existing_hashes: set[bytes] | None = None):
        self.existing_hashes = set(existing_hashes or set())
        self.find_calls: list[bytes] = []
        self.upload_paths: list[str] = []
        self.commit_calls: list[tuple[str, bytes, int]] = []
        self.sha1_calls: list[str] = []

    def cancel(self):
        pass

    def calculate_sha1(self, file_path: str) -> bytes:
        self.sha1_calls.append(file_path)
        return hashlib.sha1(Path(file_path).read_bytes()).digest()

    def find_media_by_hash(self, sha1_hash: bytes) -> str:
        self.find_calls.append(sha1_hash)
        if sha1_hash in self.existing_hashes:
            return "AF1QipEXISTING"
        return ""

    def get_upload_token(self, sha1_b64: str, file_size: int) -> str:
        return "upload-id-123"

    def try_resume_session(self, upload_id: str, file_size: int):
        return (None, None)

    def upload_file(self, file_path: str, upload_id: str, on_progress=None, resume_offset=0, **kwargs):
        self.upload_paths.append(file_path)
        data = Path(file_path).read_bytes()
        if on_progress:
            on_progress(len(data), len(data))
        return "commit-token-123"

    def commit_upload(self, commit_token, file_name: str, sha1: bytes, timestamp: int) -> str:
        self.commit_calls.append((file_name, sha1, timestamp))
        self.existing_hashes.add(sha1)
        return "AF1QipNEWKEY"


def _make_cred(email: str = "alice@example.com") -> Credential:
    return Credential(
        email=email,
        auth_string=f"androidId=1234&Email={email}&Token=aas_et/test&service=oauth2:https://www.googleapis.com/auth/photos.native",
    )


def test_media_hash_cache_persists_invalidates_and_isolates_accounts(tmp_path: Path):
    cache_file = tmp_path / "media_cache.json"
    c1 = MediaHashCache(cache_path=cache_file, flush_every=10)
    c1.set_sha1("/Volumes/DJI/DCIM/IMG_0001.JPG", 1024, 111111, "AAAA")
    c1.mark_checked("/Volumes/DJI/DCIM/IMG_0001.JPG", 1024, 111111, "Alice@Example.com", "MK1", "AAAA")
    c1.flush()

    c2 = MediaHashCache(cache_path=cache_file)
    # Re-mounted under a different path with identical basename/size/mtime_ns still hits.
    assert c2.get_sha1_b64("/Volumes/DJI_2/IMG_0001.JPG", 1024, 111111) == "AAAA"
    assert c2.get_checked_media_key("/Volumes/DJI_2/IMG_0001.JPG", 1024, 111111, "alice@example.com") == "MK1"
    # Different account is isolated.
    assert c2.get_checked_media_key("/Volumes/DJI_2/IMG_0001.JPG", 1024, 111111, "bob@example.com") is None
    # Changed size or mtime invalidates immediately.
    assert c2.get_sha1_b64("/Volumes/DJI_2/IMG_0001.JPG", 2048, 111111) is None
    assert c2.get_sha1_b64("/Volumes/DJI_2/IMG_0001.JPG", 1024, 222222) is None


def test_single_pass_staging_copies_hashes_uploads_and_cleans_up(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("gphotos.upload.get_data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr("gphotos.upload_cache.get_data_dir", lambda: tmp_path / "data")

    src_dir = tmp_path / "camera"
    src_dir.mkdir()
    photo = src_dir / "DJI_0001.JPG"
    payload = b"\xff\xd8\xff\xe0" + (b"camera-frame-bytes" * 1024)
    photo.write_bytes(payload)
    expected_sha1 = hashlib.sha1(payload).digest()

    stage_root = tmp_path / "staging"
    cache = MediaHashCache(cache_path=tmp_path / "data" / "media_cache.json")
    fake_api = _FakeUploadAPI()
    seen_statuses: list[str] = []
    staging_bytes: list[int] = []

    def on_event(ev: str, data: object):
        if ev == "file_progress":
            status = getattr(data, "status", "")
            seen_statuses.append(status)
            if status == "staging":
                staging_bytes.append(getattr(data, "bytes_uploaded", 0))

    mgr = UploadManager(
        credential=_make_cred(),
        threads=2,
        stage=True,
        staging_dir=stage_root,
        media_cache=cache,
        on_event=on_event,
    )
    with patch("gphotos.upload.GooglePhotosAPI", return_value=fake_api):
        mgr.start([], [str(photo)])

    assert len(mgr.results) == 1
    assert mgr.results[0].status == "uploaded"
    assert mgr.results[0].file_path == str(photo)
    assert mgr.results[0].media_key == "AF1QipNEWKEY"

    # Single-pass: calculate_sha1 was never called separately; upload_file read from staging dir.
    assert fake_api.sha1_calls == []
    assert len(fake_api.upload_paths) == 1
    assert fake_api.upload_paths[0] != str(photo)
    assert str(stage_root) in fake_api.upload_paths[0]
    assert "staging" in seen_statuses
    assert max(staging_bytes) == len(payload)

    # Commit used original basename and exact SHA-1 computed during copy.
    assert len(fake_api.commit_calls) == 1
    assert fake_api.commit_calls[0][0] == "DJI_0001.JPG"
    assert fake_api.commit_calls[0][1] == expected_sha1

    # Staging files & run directory are cleaned up completely.
    assert not any(stage_root.rglob("*"))

    # Repeat run hits MediaHashCache and skips with 0 copies and 0 network calls.
    fake_api2 = _FakeUploadAPI(existing_hashes={expected_sha1})
    mgr2 = UploadManager(
        credential=_make_cred(),
        threads=2,
        stage=True,
        staging_dir=stage_root,
        media_cache=MediaHashCache(cache_path=tmp_path / "data" / "media_cache.json"),
    )
    with patch("gphotos.upload.GooglePhotosAPI", return_value=fake_api2):
        mgr2.start([], [str(photo)])

    assert len(mgr2.results) == 1
    assert mgr2.results[0].status == "skipped"
    assert fake_api2.find_calls == []
    assert fake_api2.upload_paths == []

    # With verify_remote=True (DELETE_VERIFIED safety), cached SHA-1 avoids USB copy but still verifies remotely.
    fake_api3 = _FakeUploadAPI(existing_hashes={expected_sha1})
    mgr3 = UploadManager(
        credential=_make_cred(),
        threads=2,
        stage=True,
        verify_remote=True,
        staging_dir=stage_root,
        media_cache=MediaHashCache(cache_path=tmp_path / "data" / "media_cache.json"),
    )
    with patch("gphotos.upload.GooglePhotosAPI", return_value=fake_api3):
        mgr3.start([], [str(photo)])

    assert len(mgr3.results) == 1
    assert mgr3.results[0].status == "skipped"
    assert fake_api3.find_calls == [expected_sha1]
    assert fake_api3.upload_paths == []


def test_cli_upload_accepts_stage_flag_on_dry_run(tmp_path: Path, monkeypatch):
    cfg_dir = tmp_path / "cfg"
    monkeypatch.setenv("GPIC_CONFIG_DIR", str(cfg_dir))
    media_dir = tmp_path / "media"
    media_dir.mkdir()
    (media_dir / "IMG_1.JPG").write_bytes(b"\xff\xd8\xff\xe0test")

    runner = CliRunner()
    add_res = runner.invoke(
        cli,
        ["creds", "add", "--stdin"],
        input=_make_cred().auth_string + "\n",
    )
    assert add_res.exit_code == 0

    res = runner.invoke(cli, ["upload", "--dry-run", "--stage", str(media_dir)])
    assert res.exit_code == 0, res.output
    assert "Staging: single-pass local copy + hash enabled" in res.output
