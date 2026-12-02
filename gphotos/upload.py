from __future__ import annotations

import base64
import os
import time
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path
from typing import Callable, Optional, Set

from gphotos.api import GooglePhotosAPI
from gphotos.config import Credential
from gphotos.progress import FileProgress, ProgressTracker
from gphotos.retry import ERROR_CODES, ProtocolError, classify_http_error
from gphotos.upload_cache import UploadCache


_HashedFile = tuple[str, bytes, str]  # file_path, sha1_bytes, sha1_b64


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
        self._on_event = on_event
        self._cancelled = False

        self.progress = ProgressTracker()
        self.results: list[UploadResult] = []
        self._api: Optional[GooglePhotosAPI] = None

    def _emit(self, event: str, data: object):
        if self._on_event:
            self._on_event(event, data)

    def cancel(self):
        self._cancelled = True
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

        if self._force:
            # FORCE mode: skip pre-hashing, upload immediately with on-the-fly hash
            self._start_force(files)
        else:
            self._start_normal(files)

        self._handle_albums()
        self._emit("upload_done", None)

    def _start_normal(self, files: list[str]):
        """Normal mode: pre-hash all files for dedup, then upload."""
        hash_executor = ThreadPoolExecutor(max_workers=2)
        future_to_path: dict = {
            hash_executor.submit(self._hash_file, f): f for f in files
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
            done, upload_futures = wait(upload_futures, timeout=0.5 if wait_all else 0,
                                         return_when=FIRST_COMPLETED)
            if self._cancelled:
                for f in upload_futures:
                    f.cancel()
                break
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

    def _hash_file(self, file_path: str) -> _HashedFile:
        """Phase 1: compute SHA-1 hash (CPU-bound). Runs in hash thread pool."""
        fp = self.progress.get(file_path)
        fp.status = "hashing"
        fp.message = "Calculating SHA1..."
        self._emit("file_progress", fp)
        sha1 = self._api.calculate_sha1(file_path)
        sha1_b64 = base64.b64encode(sha1).decode()
        return (file_path, sha1, sha1_b64)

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
        file_path, sha1, sha1_b64 = hashed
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
            orig_st = os.stat(file_path)
            timestamp = int(orig_st.st_mtime)

            # Stage 2: Check
            if not self._force:
                fp.status = "checking"
                fp.message = "Checking if already uploaded..."
                self._emit("file_progress", fp)
                media_key = api.find_media_by_hash(sha1)
                if media_key:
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
                        reason="Already in library (exact SHA-1 match)",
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

            # Stage 4: Upload with progress (skip if already complete from resume)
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
                    file_path, upload_id, on_upload_progress,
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
