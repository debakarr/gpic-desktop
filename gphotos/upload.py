from __future__ import annotations

import base64
import hashlib
import os
import shutil
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path
from typing import Callable, Optional, Set

from gphotos.api import GooglePhotosAPI
from gphotos.config import Credential, get_data_dir
from gphotos.progress import FileProgress, ProgressTracker
from gphotos.retry import ERROR_CODES, ProtocolError, classify_http_error
from gphotos.upload_cache import MediaHashCache, UploadCache


# (orig_path, sha1_bytes, sha1_b64, staged_path_or_none, cached_media_key_or_empty)
_HashedFile = tuple[str, bytes, str, Optional[str], str]

# Default rolling local staging budget (8 GiB) and minimum free space reserve (512 MiB)
DEFAULT_STAGING_MAX_BYTES = 8 * 1024 * 1024 * 1024
STAGING_MIN_FREE_RESERVE = 512 * 1024 * 1024
_STAGE_CHUNK_SIZE = 1024 * 1024  # 1 MiB sequential I/O


def is_external_path(file_path: str) -> bool:
    """Best-effort check whether path resides on an external / removable volume."""
    try:
        resolved = os.path.realpath(file_path)
    except OSError:
        resolved = os.path.abspath(file_path)

    if sys.platform == "darwin":
        if resolved.startswith("/Volumes/"):
            parts = resolved.split("/")
            if len(parts) >= 3:
                vol_root = f"/Volumes/{parts[2]}"
                try:
                    # Exclude root boot volume symlink (e.g. /Volumes/Macintosh HD -> /)
                    if os.path.realpath(vol_root) == "/":
                        return False
                except OSError:
                    pass
            return True
        return False

    if sys.platform.startswith("linux"):
        return resolved.startswith(("/media/", "/mnt/", "/run/media/"))

    return False


def classify_error(err: Exception | str) -> str:
    """Map an exception or error message to a canonical gpic-core error code."""
    code = getattr(err, "code", "")
    if isinstance(code, str) and code in ERROR_CODES:
        return code

    if isinstance(err, ProtocolError):
        return err.code

    resp = getattr(err, "response", None)
    status_code = getattr(resp, "status_code", None)
    if isinstance(status_code, int):
        body = ""
        try:
            body = resp.text
        except Exception:
            pass
        return classify_http_error(status_code, body)

    msg = str(err).lower()
    if "cancelled" in msg or "canceled" in msg:
        return "cancelled"
    if "429" in msg or "rate" in msg or "too many requests" in msg:
        return "rate_limited"
    if "upload_expired" in msg or "session expired" in msg:
        return "upload_expired"
    if "no media key" in msg or "no_media_key" in msg or "empty media key" in msg:
        return "no_media_key"
    if "userinfo.profile" in msg or "photos.native" in msg or "403" in msg or "forbidden" in msg:
        return "auth_scope"
    if (
        "unregistered_on_api_console" in msg
        or "401" in msg
        or "unauthorized" in msg
        or "auth" in msg
        or "missing required field" in msg
    ):
        return "auth_invalid"
    if "rejected" in msg or "400" in msg or "415" in msg or "422" in msg:
        return "media_rejected"
    if (
        "500" in msg
        or "502" in msg
        or "503" in msg
        or "504" in msg
        or "timed out" in msg
        or "timeout" in msg
        or "connect" in msg
        or "network" in msg
        or "dns" in msg
        or "ssl" in msg
    ):
        return "network"
    if isinstance(err, OSError):
        return "network"
    return "network"


class UploadResult:
    def __init__(
        self,
        file_path: str,
        success: bool,
        media_key: str = "",
        error: str = "",
        status: str = "",
        reason: str = "",
        verification: str = "",
        error_code: str = "",
        deleted: bool = False,
        delete_reason: str = "",
    ):
        self.file_path = file_path
        self.success = success
        self.media_key = media_key
        self.error = error
        if status:
            self.status = status
        elif success:
            self.status = "uploaded"
        elif error == "Cancelled":
            self.status = "cancelled"
        else:
            self.status = "failed"
        self.reason = reason or error or ("Uploaded" if self.status == "uploaded" else "")
        self.verification = verification or ("committed" if self.status == "uploaded" else "none")
        self.error_code = error_code or ("" if success else classify_error(error or "failed"))
        self.deleted = deleted
        self.delete_reason = delete_reason


class UploadManager:
    @staticmethod
    def auto_threads(files: list[str]) -> int:
        """Auto-detect optimal thread count based on file sizes.

        Returns a value between 1 and 12, tuned for bandwidth utilisation.
        """
        if not files:
            return 4

        sizes = []
        for f in files:
            try:
                sizes.append(os.path.getsize(f))
            except OSError:
                sizes.append(0)

        if not sizes:
            return 4

        count = len(sizes)
        total = sum(sizes)
        avg = total / count if count else 0
        biggest = max(sizes)

        # Score system: start neutral, adjust for conditions
        score = 4  # base (raised from 3)

        # Factor 1: Average file size (bandwidth saturation risk)
        if avg > 500_000_000:       # >500MB avg → big files, few threads
            score -= 2
        elif avg > 50_000_000:      # >50MB avg → moderate
            pass  # score stays at 4
        elif avg > 5_000_000:       # 5-50MB → more threads help
            score += 2
        else:                       # <5MB avg → many small files, maximise concurrency
            score += 4

        # Factor 2: Largest file (head-of-line blocking risk)
        if biggest > 5_000_000_000:  # >5GB file present → very conservative
            score = max(score - 1, 1)
        elif biggest > 1_000_000_000:  # >1GB file present
            score = max(score - 1, 2)

        # Factor 3: File count (concurrency opportunity)
        if count >= 100:
            score += 2
        elif count >= 50:
            score += 1
        elif count <= 3 and avg > 100_000_000:
            score = min(score, 2)  # few big files → don't overload

        return max(1, min(score, 12))

    def __init__(
        self,
        credential: Credential,
        threads: int = 3,
        force: bool = False,
        recursive: bool = False,
        saver: bool = False,
        use_quota: bool = False,
        proxy: str = "",
        album_name: str = "",
        album_auto: bool = False,
        delete_after: bool = False,
        verify_remote: bool = False,
        stage: bool = False,
        staging_dir: Optional[Path] = None,
        staging_max_bytes: int = DEFAULT_STAGING_MAX_BYTES,
        media_cache: Optional[MediaHashCache] = None,
        on_event: Optional[Callable[[str, object], None]] = None,
    ):
        self._credential = credential
        self._threads = max(1, threads)
        self._force = force
        self._recursive = recursive
        self._saver = saver
        self._use_quota = use_quota
        self._proxy = proxy
        self._album_name = album_name
        self._album_auto = album_auto
        self._delete_after = delete_after
        self._verify_remote = bool(verify_remote or delete_after)
        self._stage = bool(stage)
        self._staging_base_dir = staging_dir
        self._staging_max_bytes = max(1, int(staging_max_bytes))
        self._media_cache = media_cache
        self._on_event = on_event
        self._cancelled = False
        self._stage_cond = threading.Condition()
        self._staged_bytes_in_flight = 0
        self._staged_files_in_flight = 0
        self._run_staging_dir: Optional[Path] = None

        self.progress = ProgressTracker()
        self.results: list[UploadResult] = []
        self._api: Optional[GooglePhotosAPI] = None

    def _emit(self, event: str, data: object):
        if self._on_event:
            self._on_event(event, data)

    def cancel(self):
        self._cancelled = True
        with self._stage_cond:
            self._stage_cond.notify_all()
        if self._api:
            self._api.cancel()
        self._emit("cancelled", None)

    def _scan_files(self, paths: list[str]) -> list[str]:
        supported = GooglePhotosAPI.get_supported_extensions()
        files: list[str] = []
        for p in paths:
            path = Path(p)
            if not path.exists():
                continue
            if path.is_file():
                if path.suffix.lower() in supported:
                    files.append(str(path.absolute()))
            elif path.is_dir():
                if self._recursive:
                    for f in path.rglob("*"):
                        if f.is_file() and f.suffix.lower() in supported:
                            files.append(str(f.absolute()))
                else:
                    for f in path.iterdir():
                        if f.is_file() and f.suffix.lower() in supported:
                            files.append(str(f.absolute()))
        return files

    def start(self, paths: list[str], files: Optional[list[str]] = None):
        self._emit("upload_start", None)
        if files is None:
            files = self._scan_files(paths)
        if not files:
            self._emit("upload_done", None)
            return

        for f in files:
            try:
                size = os.path.getsize(f)
            except OSError:
                size = 0
            self.progress.add_file(f, size)

        self._emit("batch_start", {
            "total": self.progress.total_files,
            "total_bytes": self.progress.total_bytes,
        })

        self._api = GooglePhotosAPI(
            auth_string=self._credential.auth_string,
            language=self._credential.language,
            proxy=self._proxy,
            saver_mode=self._saver,
            use_quota=self._use_quota,
        )

        if self._media_cache is None:
            self._media_cache = MediaHashCache()

        try:
            if self._force:
                # FORCE mode: skip pre-hashing, upload immediately with on-the-fly hash
                self._start_force(files)
            else:
                self._start_normal(files)
        finally:
            self._cleanup_staging_dir()
            if self._media_cache is not None:
                try:
                    self._media_cache.flush()
                except OSError:
                    pass

        self._handle_albums()
        self._emit("upload_done", None)

    def _ensure_staging_dir(self) -> Path:
        if self._run_staging_dir is None:
            base = self._staging_base_dir or (get_data_dir() / "staging")
            run_dir = base / f"run-{int(time.time())}-{os.getpid()}-{uuid.uuid4().hex[:8]}"
            run_dir.mkdir(parents=True, exist_ok=True)
            if os.name != "nt":
                try:
                    run_dir.chmod(0o700)
                except OSError:
                    pass
            self._run_staging_dir = run_dir
        return self._run_staging_dir

    def _cleanup_staging_dir(self) -> None:
        if self._run_staging_dir is not None:
            shutil.rmtree(self._run_staging_dir, ignore_errors=True)
            self._run_staging_dir = None

    def _release_staged_file(self, staged_path: Optional[str], size_bytes: int) -> None:
        if not staged_path:
            return
        try:
            if os.path.exists(staged_path):
                os.remove(staged_path)
        except OSError:
            pass
        with self._stage_cond:
            self._staged_bytes_in_flight = max(0, self._staged_bytes_in_flight - max(0, size_bytes))
            self._staged_files_in_flight = max(0, self._staged_files_in_flight - 1)
            self._stage_cond.notify_all()

    def _wait_for_staging_budget(self, file_size: int) -> bool:
        """Wait until rolling staging budget has room (always allows >=1 file in flight)."""
        with self._stage_cond:
            while not self._cancelled:
                if (
                    self._staged_files_in_flight == 0
                    or self._staged_bytes_in_flight + file_size <= self._staging_max_bytes
                ):
                    self._staged_bytes_in_flight += max(0, file_size)
                    self._staged_files_in_flight += 1
                    return True
                self._stage_cond.wait(timeout=0.5)
            return False

    def _start_normal(self, files: list[str]):
        """Normal mode: pre-hash (or single-pass stage+hash) files for dedup, then upload."""
        has_external = any(is_external_path(f) for f in files)
        # Keep 1 sequential reader when staging or reading external/removable media to avoid USB/SD thrashing.
        hash_workers = 1 if (self._stage or has_external) else 2
        worker_fn = self._stage_and_hash_file if self._stage else self._hash_file

        hash_executor = ThreadPoolExecutor(max_workers=hash_workers)
        future_to_path: dict = {
            hash_executor.submit(worker_fn, f): f for f in files
        }
        hash_futures: Set = set(future_to_path.keys())

        upload_executor = ThreadPoolExecutor(max_workers=self._threads)
        upload_futures: Set = set()

        while hash_futures and not self._cancelled:
            done, hash_futures = wait(hash_futures, timeout=0.5, return_when=FIRST_COMPLETED)
            for f in done:
                file_path = future_to_path[f]
                try:
                    hashed = f.result()
                except Exception as e:
                    fp = self.progress.get(file_path)
                    fp.status = "error"
                    fp.message = str(e)
                    self._emit("file_progress", fp)
                    self.progress.failed += 1
                    err_res = UploadResult(
                        file_path,
                        False,
                        error=str(e),
                        status="failed",
                        reason=str(e),
                        error_code=classify_error(e),
                    )
                    self.results.append(err_res)
                    self._emit("file_result", err_res)
                    continue
                if hashed is None:
                    continue
                upload_futures.add(upload_executor.submit(self._upload_with_hash, hashed))
            self._drain_uploads(upload_futures)

        hash_executor.shutdown(wait=False)
        self._drain_uploads(upload_futures, wait_all=True)
        upload_executor.shutdown(wait=False)

    def _start_force(self, files: list[str]):
        """Force mode: skip pre-hashing, upload immediately with on-the-fly hash."""
        with ThreadPoolExecutor(max_workers=self._threads) as executor:
            futures: Set = {
                executor.submit(self._upload_force, f): f for f in files
            }
            while futures and not self._cancelled:
                done, futures = wait(futures, timeout=0.5, return_when=FIRST_COMPLETED)
                if self._cancelled:
                    for f in futures:
                        f.cancel()
                    break
                for f in done:
                    result = f.result()
                    self.results.append(result)
                    self._emit("file_result", result)

    def _drain_uploads(self, upload_futures: Set, wait_all: bool = False):
        """Process completed uploads without blocking."""
        while upload_futures and not self._cancelled:
            done, _ = wait(upload_futures, timeout=0.5 if wait_all else 0,
                           return_when=FIRST_COMPLETED)
            if self._cancelled:
                for f in upload_futures:
                    f.cancel()
                upload_futures.clear()
                break
            if not done:
                if not wait_all:
                    break
                continue
            upload_futures.difference_update(done)
            for f in done:
                result = f.result()
                self.results.append(result)
                self._emit("file_result", result)
            if not wait_all:
                break

    def _upload_force(self, file_path: str) -> UploadResult:
        """Force upload: skip dedup check, compute SHA1 during upload."""
        if self._cancelled:
            return UploadResult(
                file_path,
                False,
                error="Cancelled",
                status="cancelled",
                reason="Cancelled",
                error_code="cancelled",
            )

        fp = self.progress.get(file_path)
        api = self._api
        assert api is not None

        try:
            file_name = os.path.basename(file_path)
            st = os.stat(file_path)
            timestamp = int(st.st_mtime)
            file_size = st.st_size

            # Get upload token (without X-Goog-Hash — we'll compute hash during upload)
            fp.status = "uploading"
            fp.message = "Requesting upload token..."
            self._emit("file_progress", fp)
            upload_id = api.get_upload_token_skip_hash(file_size)

            # Upload with on-the-fly SHA1 computation
            fp.status = "uploading"
            fp.message = "Uploading..."
            self._emit("file_progress", fp)

            sha1_out: list = []

            def on_progress(read_bytes: int, total_bytes: int):
                fp.update_bytes(read_bytes, total_bytes)
                if fp.should_emit():
                    self._emit("file_progress", fp)

            commit_token = api.upload_file(
                file_path, upload_id, on_progress,
                resume_offset=0, compute_hash=True, hash_out=sha1_out,
            )
            sha1 = sha1_out[0] if sha1_out else api.calculate_sha1(file_path)
            fp.bytes_uploaded = file_size
            self._emit("file_progress", fp)

            # Commit
            fp.status = "committing"
            fp.message = "Committing upload..."
            self._emit("file_progress", fp)
            media_key = api.commit_upload(commit_token, file_name, sha1, timestamp)

            fp.status = "completed"
            fp.message = "Uploaded"
            self._emit("file_progress", fp)
            self.progress.completed += 1

            return UploadResult(
                file_path,
                True,
                media_key,
                status="uploaded",
                reason="Uploaded (forced)",
                verification="committed",
            )

        except Exception as e:
            fp.status = "error"
            fp.message = str(e)
            self._emit("file_progress", fp)
            self.progress.failed += 1
            return UploadResult(
                file_path,
                False,
                error=str(e),
                status="failed",
                reason=str(e),
                error_code=classify_error(e),
            )

    def _hash_file(self, file_path: str) -> Optional[_HashedFile]:
        """Phase 1: compute SHA-1 hash (reusing persistent MediaHashCache when unchanged)."""
        if self._cancelled:
            return None
        fp = self.progress.get(file_path)
        st = os.stat(file_path)
        cache = self._media_cache

        # Fast-path skip when already confirmed in library for this account (never when deleting originals).
        if cache is not None and not self._force and not self._verify_remote:
            cached_mk = cache.get_checked_media_key(
                file_path, st.st_size, st.st_mtime_ns, self._credential.email
            )
            if cached_mk:
                return (file_path, b"", "", None, cached_mk)

        if cache is not None:
            cached_b64 = cache.get_sha1_b64(file_path, st.st_size, st.st_mtime_ns)
            if cached_b64:
                try:
                    return (file_path, base64.b64decode(cached_b64), cached_b64, None, "")
                except Exception:
                    pass

        fp.status = "hashing"
        fp.message = "Calculating SHA1..."
        self._emit("file_progress", fp)
        sha1 = self._api.calculate_sha1(file_path)
        sha1_b64 = base64.b64encode(sha1).decode()
        if cache is not None:
            cache.set_sha1(file_path, st.st_size, st.st_mtime_ns, sha1_b64)
        return (file_path, sha1, sha1_b64, None, "")

    def _stage_and_hash_file(self, file_path: str) -> Optional[_HashedFile]:
        """Phase 1 (staged): single-pass sequential copy to local SSD + on-the-fly SHA-1."""
        if self._cancelled:
            return None

        fp = self.progress.get(file_path)
        st = os.stat(file_path)
        file_size = st.st_size
        cache = self._media_cache

        # 1) Fast-path skip when already confirmed in library (0 bytes copied from USB).
        if cache is not None and not self._force and not self._verify_remote:
            cached_mk = cache.get_checked_media_key(
                file_path, file_size, st.st_mtime_ns, self._credential.email
            )
            if cached_mk:
                return (file_path, b"", "", None, cached_mk)

        # 2) If SHA-1 is cached, check remote library before copying bytes over USB.
        if cache is not None and not self._force and self._api is not None:
            cached_b64 = cache.get_sha1_b64(file_path, file_size, st.st_mtime_ns)
            if cached_b64:
                try:
                    sha1_bytes = base64.b64decode(cached_b64)
                    fp.status = "checking"
                    fp.message = "Checking cached SHA1..."
                    self._emit("file_progress", fp)
                    remote_mk = self._api.find_media_by_hash(sha1_bytes)
                    if remote_mk:
                        cache.mark_checked(
                            file_path,
                            file_size,
                            st.st_mtime_ns,
                            self._credential.email,
                            remote_mk,
                            cached_b64,
                        )
                        return (file_path, sha1_bytes, cached_b64, None, remote_mk)
                except Exception:
                    pass

        # 3) Verify local SSD free space; fall back cleanly to direct hash if disk is tight.
        stage_dir = self._ensure_staging_dir()
        try:
            free_bytes = shutil.disk_usage(stage_dir).free
        except OSError:
            free_bytes = file_size + STAGING_MIN_FREE_RESERVE + 1

        if free_bytes < file_size + STAGING_MIN_FREE_RESERVE:
            return self._hash_file(file_path)

        if not self._wait_for_staging_budget(file_size):
            return None

        staged_name = f"{uuid.uuid4().hex}_{os.path.basename(file_path)}"
        staged_path = str(stage_dir / staged_name)

        fp.status = "staging"
        fp.update_bytes(0, file_size)
        fp.message = "Staging locally..."
        self._emit("file_progress", fp)

        h = hashlib.sha1()
        copied = 0
        last_emit = time.monotonic()
        try:
            with open(file_path, "rb") as src, open(staged_path, "wb") as dst:
                while True:
                    if self._cancelled:
                        raise ProtocolError("cancelled", "Upload cancelled")
                    buf = src.read(_STAGE_CHUNK_SIZE)
                    if not buf:
                        break
                    h.update(buf)
                    dst.write(buf)
                    copied += len(buf)
                    now = time.monotonic()
                    if file_size > 0 and now - last_emit >= 0.15:
                        pct = min(99, int(copied * 100 / file_size))
                        fp.update_bytes(copied, file_size)
                        fp.message = f"Staging locally ({pct}%)..."
                        self._emit("file_progress", fp)
                        last_emit = now
            fp.update_bytes(copied, file_size)
            fp.message = "Staged locally (100%)"
            self._emit("file_progress", fp)
        except Exception:
            self._release_staged_file(staged_path, file_size)
            if self._cancelled:
                return None
            raise

        sha1 = h.digest()
        sha1_b64 = base64.b64encode(sha1).decode()
        if cache is not None:
            cache.set_sha1(file_path, file_size, st.st_mtime_ns, sha1_b64)
        return (file_path, sha1, sha1_b64, staged_path, "")

    @staticmethod
    def _safe_remove_if_unchanged(
        file_path: str, expected_size: int, expected_mtime_ns: int
    ) -> tuple[bool, str]:
        try:
            cur = os.stat(file_path)
        except OSError as e:
            return False, f"Delete skipped (stat failed: {e})"
        if cur.st_size != expected_size or cur.st_mtime_ns != expected_mtime_ns:
            return False, "Kept: file changed during upload"
        try:
            os.remove(file_path)
        except OSError as e:
            return False, f"Delete failed: {e}"
        return True, "Deleted after verification"

    def _upload_with_hash(self, hashed: _HashedFile) -> UploadResult:
        """Phase 2: upload a file that already has its hash computed. Runs in upload thread pool."""
        file_path, sha1, sha1_b64, staged_path, cached_media_key = hashed
        staged_size = 0
        try:
            orig_st_peek = os.stat(file_path)
            staged_size = orig_st_peek.st_size
        except OSError:
            pass

        if self._cancelled:
            self._release_staged_file(staged_path, staged_size)
            return UploadResult(
                file_path,
                False,
                error="Cancelled",
                status="cancelled",
                reason="Cancelled",
                error_code="cancelled",
            )

        fp = self.progress.get(file_path)
        api = self._api
        assert api is not None

        try:
            file_name = os.path.basename(file_path)
            orig_st = os.stat(file_path)
            staged_size = orig_st.st_size
            timestamp = int(orig_st.st_mtime)
            read_path = staged_path or file_path

            # Stage 2: Check (fast-path cached skip or live remote SHA-1 check)
            fp.update_bytes(0, orig_st.st_size)
            if not self._force:
                media_key = cached_media_key
                is_cached_skip = bool(cached_media_key)
                if not media_key:
                    fp.status = "checking"
                    fp.message = "Checking if already uploaded..."
                    self._emit("file_progress", fp)
                    media_key = api.find_media_by_hash(sha1)
                if media_key:
                    if self._media_cache is not None and not is_cached_skip:
                        self._media_cache.mark_checked(
                            file_path,
                            orig_st.st_size,
                            orig_st.st_mtime_ns,
                            self._credential.email,
                            media_key,
                            sha1_b64,
                        )
                    fp.status = "skipped"
                    fp.message = "Already in library"
                    self._emit("file_progress", fp)
                    self.progress.skipped += 1
                    deleted = False
                    delete_reason = ""
                    if self._delete_after:
                        deleted, delete_reason = self._safe_remove_if_unchanged(
                            file_path, orig_st.st_size, orig_st.st_mtime_ns
                        )
                    return UploadResult(
                        file_path,
                        True,
                        media_key,
                        status="skipped",
                        reason=(
                            "Already in library (cached exact SHA-1)"
                            if is_cached_skip
                            else "Already in library (exact SHA-1 match)"
                        ),
                        verification="sha1_match",
                        deleted=deleted,
                        delete_reason=delete_reason,
                    )

            # Stage 3: Try resume from cache, or get new upload token
            cache = UploadCache()
            file_size = orig_st.st_size
            upload_id = None
            resume_offset = None
            commit_token = None

            cached = cache.get(file_path)
            if cached:
                resume_offset, existing_token = api.try_resume_session(
                    cached["upload_id"], file_size
                )
                if existing_token is not None:
                    commit_token = existing_token
                elif resume_offset is not None:
                    upload_id = cached["upload_id"]
                    fp.status = "resuming"
                    fp.resume_offset = resume_offset
                    fp.update_bytes(resume_offset, file_size)
                    resumed_pct = resume_offset / max(file_size, 1) * 100
                    fp.message = f"Resuming from {resumed_pct:.1f}%"
                    self._emit("file_progress", fp)

            if upload_id is None and commit_token is None:
                # No cache, or session expired — get a fresh token
                fp.status = "uploading"
                fp.message = "Requesting upload token..."
                fp.attempt = 1
                self._emit("file_progress", fp)
                upload_id = api.get_upload_token(sha1_b64, file_size)
                cache.set(file_path, upload_id, file_size)

            # Stage 4: Upload with progress (from local staged copy when enabled)
            if commit_token is None:
                if fp.status != "resuming":
                    fp.status = "uploading"
                fp.message = "Uploading..."
                self._emit("file_progress", fp)

                def on_upload_progress(read_bytes: int, total_bytes: int):
                    fp.update_bytes(read_bytes, total_bytes)
                    # Transition from "resuming" to "uploading" once past resume point
                    if fp.status == "resuming" and read_bytes >= fp.resume_offset + 1024 * 1024:
                        fp.status = "uploading"
                    if fp.should_emit():
                        self._emit("file_progress", fp)

                commit_token = api.upload_file(
                    read_path, upload_id, on_upload_progress,
                    resume_offset=resume_offset or 0,
                )
                fp.bytes_uploaded = file_size
                self._emit("file_progress", fp)

            # Clear from cache on successful upload
            cache.remove(file_path)

            # Stage 5: Commit
            fp.status = "committing"
            fp.message = "Committing upload..."
            self._emit("file_progress", fp)
            media_key = api.commit_upload(commit_token, file_name, sha1, timestamp)

            if self._media_cache is not None:
                self._media_cache.mark_checked(
                    file_path,
                    orig_st.st_size,
                    orig_st.st_mtime_ns,
                    self._credential.email,
                    media_key,
                    sha1_b64,
                )

            fp.status = "completed"
            fp.message = "Uploaded"
            self._emit("file_progress", fp)
            self.progress.completed += 1

            deleted = False
            delete_reason = ""
            if self._delete_after:
                deleted, delete_reason = self._safe_remove_if_unchanged(
                    file_path, orig_st.st_size, orig_st.st_mtime_ns
                )

            return UploadResult(
                file_path,
                True,
                media_key,
                status="uploaded",
                reason="Uploaded",
                verification="committed",
                deleted=deleted,
                delete_reason=delete_reason,
            )

        except Exception as e:
            fp.status = "error"
            fp.message = str(e)
            self._emit("file_progress", fp)
            self.progress.failed += 1
            return UploadResult(
                file_path,
                False,
                error=str(e),
                status="failed",
                reason=str(e),
                error_code=classify_error(e),
            )
        finally:
            self._release_staged_file(staged_path, staged_size)

    def _handle_albums(self):
        if not self._album_name and not self._album_auto:
            return
        if self._cancelled:
            return

        successful = [r for r in self.results if r.success and r.media_key]
        if not successful:
            return

        api = self._api
        assert api is not None

        media_keys = [r.media_key for r in successful]

        if self._album_auto:
            from collections import defaultdict
            by_dir: dict[str, list[str]] = defaultdict(list)
            for r in successful:
                parent = os.path.dirname(r.file_path)
                by_dir[parent].append(r.media_key)

            for dir_path, keys in by_dir.items():
                album_name = os.path.basename(dir_path) or "Uploads"
                self._emit("album_progress", {"album": album_name, "items": len(keys)})
                try:
                    api.create_album(album_name, keys)
                    self._emit("album_done", {"album": album_name})
                except Exception as e:
                    self._emit("album_error", {"album": album_name, "error": str(e)})
        else:
            self._emit("album_progress", {"album": self._album_name, "items": len(media_keys)})
            try:
                api.create_album(self._album_name, media_keys)
                self._emit("album_done", {"album": self._album_name})
            except Exception as e:
                self._emit("album_error", {"album": self._album_name, "error": str(e)})
