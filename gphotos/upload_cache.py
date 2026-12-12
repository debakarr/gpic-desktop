"""Disk-based upload session cache for cross-run resume."""

import json
import os
import threading
import time
from pathlib import Path
from typing import Optional

from gphotos.config import get_data_dir


# Cache TTL: 24 hours (Google upload sessions may expire sooner)
CACHE_TTL = 86400


class UploadCache:
    """Persists upload tokens to disk so cancelled uploads can resume later."""

    def __init__(self, cache_path: Optional[Path] = None):
        self._path = cache_path or (get_data_dir() / "upload_cache.json")
        self._cache: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._load()

    @property
    def path(self) -> Path:
        return self._path

    def active_count(self) -> int:
        """Return count of non-expired resumable upload sessions."""
        with self._lock:
            now = time.time()
            return sum(
                1
                for entry in self._cache.values()
                if isinstance(entry, dict) and now - entry.get("timestamp", 0) <= CACHE_TTL
            )

    def get(self, file_path: str) -> Optional[dict]:
        """Get cached upload info for a file path, or None if expired/missing."""
        with self._lock:
            entry = self._cache.get(str(file_path))
            if not entry:
                return None
            # Check TTL
            if time.time() - entry.get("timestamp", 0) > CACHE_TTL:
                self._cache.pop(str(file_path), None)
                self._save()
                return None
            return entry

    def set(self, file_path: str, upload_id: str, file_size: int):
        """Cache an upload token for a file path."""
        with self._lock:
            self._cache[str(file_path)] = {
                "upload_id": upload_id,
                "file_size": file_size,
                "timestamp": int(time.time()),
            }
            self._save()

    def remove(self, file_path: str):
        """Remove cached upload for a file (called on successful upload)."""
        with self._lock:
            self._cache.pop(str(file_path), None)
            self._save()

    def remove_all(self):
        """Clear all cached uploads."""
        with self._lock:
            self._cache.clear()
            self._save()

    def _load(self):
        try:
            self._cache = json.loads(self._path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            self._cache = {}

    def _save(self):
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps(self._cache, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        # Restrict file permissions on Unix
        if os.name != "nt":
            try:
                self._path.chmod(0o600)
            except OSError:
                pass


# Checked-in-library cache TTL: 30 days (matches gpic-android / gpic-ios CheckedCache)
CHECKED_TTL = 30 * 86400
# Hash cache TTL: 90 days (invalidated immediately if size or mtime_ns changes)
HASH_TTL = 90 * 86400


class MediaHashCache:
    """Persistent cache of file SHA-1 hashes and per-account confirmed library keys.

    Keyed by ``basename|size|mtime_ns`` so re-mounted external drives / SD cards
    still hit the cache without re-reading files over USB.
    """

    def __init__(self, cache_path: Optional[Path] = None, flush_every: int = 25):
        self._path = cache_path or (get_data_dir() / "media_cache.json")
        self._flush_every = max(1, flush_every)
        self._lock = threading.Lock()
        self._dirty_count = 0
        self._entries: dict[str, dict] = {}
        self._load()

    @property
    def path(self) -> Path:
        return self._path

    @staticmethod
    def make_key(file_path: str, size_bytes: int, mtime_ns: int) -> str:
        name = os.path.basename(file_path)
        return f"{name}|{size_bytes}|{mtime_ns}"

    def get_sha1_b64(self, file_path: str, size_bytes: int, mtime_ns: int) -> Optional[str]:
        key = self.make_key(file_path, size_bytes, mtime_ns)
        now = time.time()
        with self._lock:
            entry = self._entries.get(key)
            if not isinstance(entry, dict):
                return None
            if now - entry.get("ts", 0) > HASH_TTL:
                self._entries.pop(key, None)
                self._dirty_count += 1
                return None
            sha1_b64 = entry.get("sha1_b64")
            return sha1_b64 if isinstance(sha1_b64, str) and sha1_b64 else None

    def get_checked_media_key(
        self, file_path: str, size_bytes: int, mtime_ns: int, account_email: str
    ) -> Optional[str]:
        if not account_email:
            return None
        key = self.make_key(file_path, size_bytes, mtime_ns)
        acct = account_email.strip().lower()
        now = time.time()
        with self._lock:
            entry = self._entries.get(key)
            if not isinstance(entry, dict):
                return None
            checked = entry.get("checked")
            if not isinstance(checked, dict):
                return None
            rec = checked.get(acct)
            if not isinstance(rec, dict):
                return None
            if now - rec.get("ts", 0) > CHECKED_TTL:
                checked.pop(acct, None)
                self._dirty_count += 1
                return None
            media_key = rec.get("media_key")
            return media_key if isinstance(media_key, str) and media_key else None

    def set_sha1(self, file_path: str, size_bytes: int, mtime_ns: int, sha1_b64: str) -> None:
        key = self.make_key(file_path, size_bytes, mtime_ns)
        now = int(time.time())
        with self._lock:
            entry = self._entries.get(key)
            if not isinstance(entry, dict):
                entry = {}
                self._entries[key] = entry
            entry["sha1_b64"] = sha1_b64
            entry["ts"] = now
            self._dirty_count += 1
            if self._dirty_count >= self._flush_every:
                self._save_locked()

    def mark_checked(
        self,
        file_path: str,
        size_bytes: int,
        mtime_ns: int,
        account_email: str,
        media_key: str,
        sha1_b64: str = "",
    ) -> None:
        if not account_email or not media_key:
            return
        key = self.make_key(file_path, size_bytes, mtime_ns)
        acct = account_email.strip().lower()
        now = int(time.time())
        with self._lock:
            entry = self._entries.get(key)
            if not isinstance(entry, dict):
                entry = {}
                self._entries[key] = entry
            if sha1_b64:
                entry["sha1_b64"] = sha1_b64
            entry["ts"] = now
            checked = entry.get("checked")
            if not isinstance(checked, dict):
                checked = {}
                entry["checked"] = checked
            checked[acct] = {"media_key": media_key, "ts": now}
            self._dirty_count += 1
            if self._dirty_count >= self._flush_every:
                self._save_locked()

    def flush(self) -> None:
        with self._lock:
            if self._dirty_count > 0:
                self._save_locked()

    def _load(self) -> None:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            self._entries = raw if isinstance(raw, dict) else {}
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            self._entries = {}

    def _save_locked(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(self._entries, separators=(",", ":"), ensure_ascii=False),
            encoding="utf-8",
        )
        if os.name != "nt":
            try:
                tmp.chmod(0o600)
            except OSError:
                pass
        os.replace(tmp, self._path)
        self._dirty_count = 0


