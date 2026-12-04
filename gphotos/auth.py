import threading
import time
from typing import Optional
from urllib.parse import parse_qs, urlencode

import httpx

from .retry import ProtocolError


class AuthManager:
    def __init__(self, client: httpx.Client, language: str = "en"):
        self._client = client
        self._language = language
        self._token: str = ""
        self._expiry: int = 0
        self._lock = threading.Lock()

    @staticmethod
    def _parse_auth_string(auth_string: str) -> dict[str, str]:
        return {k: v[0] for k, v in parse_qs(auth_string).items()}

    @classmethod
    def build_token_exchange_form(cls, auth_string: str) -> tuple[dict[str, str], str]:
        params = cls._parse_auth_string(auth_string)
        device_id = params.get("androidId") or params.get("android_id", "")
        auth_data = {
            "app": "com.google.android.apps.photos",
            "callerPkg": "com.google.android.apps.photos",
            "device": device_id,
        }
        for key, val in params.items():
            if key not in ("it_caveat_types", "assertion_jwt", "token_binding_alias"):
                auth_data[key] = val
        return auth_data, device_id

    def get_bearer_token(self, auth_string: str) -> str:
        # Fast path: token is valid, no lock needed
        now = int(time.time())
        if self._token and self._expiry > now:
            return self._token
        # Slow path: token expired, acquire lock and double-check
        with self._lock:
            now = int(time.time())
            if self._token and self._expiry > now:
                return self._token
            self._token, self._expiry = self._fetch_token(auth_string)
            return self._token

    def _fetch_token(self, auth_string: str) -> tuple[str, int]:
        auth_data, device_id = self.build_token_exchange_form(auth_string)

        headers = {
            "app": "com.google.android.apps.photos",
            "Content-Type": "application/x-www-form-urlencoded",
            "device": device_id,
            "User-Agent": "GoogleAuth/1.4 (Pixel XL PQ2A.190205.001); gzip",
        }

        resp = self._client.post(
            "https://android.googleapis.com/auth",
            content=urlencode(auth_data),
            headers=headers,
        )
        if resp.status_code == 403 and "badauthentication" in (resp.text or "").lower():
            raise ProtocolError(
                "auth_invalid",
                "Authentication failed (BadAuthentication): master token or device credentials rejected",
                status_code=403,
            )
        if resp.status_code == 401:
            raise ProtocolError(
                "auth_invalid",
                "Auth endpoint returned HTTP 401 Unauthorized",
                status_code=401,
            )
        if resp.status_code == 403:
            raise ProtocolError(
                "auth_scope",
                "Auth endpoint returned HTTP 403 Forbidden",
                status_code=403,
            )
        resp.raise_for_status()

        parsed: dict[str, str] = {}
        for line in resp.text.splitlines():
            line = line.strip()
            if "=" in line:
                key, val = line.split("=", 1)
                parsed[key] = val

        token = parsed.get("Auth", "")
        expiry = int(parsed.get("Expiry", "0"))
        if not token:
            raise ProtocolError("auth_invalid", "Auth response missing Auth token")
        return token, expiry
