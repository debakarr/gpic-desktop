import json
import os
import platform
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs


CONFIG_DIR_NAME = "gpic"
CONFIG_FILE_NAME = "config.json"


def parse_auth_params(auth_string: str) -> dict[str, str]:
    """Parse URL-encoded key=value pairs from an auth string."""
    return {
        k: v[0]
        for k, v in parse_qs(auth_string.strip(), keep_blank_values=False).items()
        if v and v[0].strip()
    }


def validate_auth_string(auth_string: str) -> dict[str, str]:
    """Validate an Android Google Photos auth string and return parsed fields.

    Requires androidId (or android_id), Email, Token, and a photos.native service.
    """
    cleaned = (auth_string or "").strip()
    if not cleaned:
        raise ValueError("Auth string is empty or truncated.")

    params = parse_auth_params(cleaned)
    if not params:
        raise ValueError("Auth string is empty or invalid.")

    android_id = params.get("androidId") or params.get("android_id", "")
    email = params.get("Email", "")
    token = params.get("Token", "")
    service = params.get("service", "")

    missing = []
    if not android_id:
        missing.append("androidId")
    if not email:
        missing.append("Email")
    if not token:
        missing.append("Token")
    if not service:
        missing.append("service")
    if missing:
        raise ValueError(
            f"Invalid or truncated auth string; missing required field(s): {', '.join(missing)}"
        )

    if "userinfo.profile" in service:
        raise ValueError(
            "Rejected 'userinfo.profile' service; Google Photos upload requires a "
            "'photos.native' service. Capture the right line with: adb logcat | grep photos.native"
        )
    if "photos.native" not in service:
        raise ValueError(
            f"Unsupported service '{service}'; expected a 'photos.native' service. "
            "Capture the right line with: adb logcat | grep photos.native"
        )

    return params


def get_config_dir() -> Path:
    system = platform.system()
    if system == "Windows":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif system == "Darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / CONFIG_DIR_NAME


def get_data_dir() -> Path:
    system = platform.system()
    if system == "Windows":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    elif system == "Darwin":
        base = Path.home() / "Library" / "Caches"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return base / CONFIG_DIR_NAME


@dataclass
class Credential:
    email: str = ""
    auth_string: str = ""
    language: str = "en"
    service: str = ""
    last_used: str = ""

    def has_token(self) -> bool:
        return bool(parse_auth_params(self.auth_string).get("Token"))

    def effective_service(self) -> str:
        return self.service or parse_auth_params(self.auth_string).get("service", "")


@dataclass
class AppConfig:
    selected_email: str = ""
    credentials: list[Credential] = field(default_factory=list)
    upload_threads: int = 3
    recursive: bool = False
    force_upload: bool = False
    delete_after_upload: bool = False
    saver_mode: bool = False
    use_quota: bool = False
    proxy: str = ""


class ConfigManager:
    def __init__(self, config_path: Optional[Path] = None):
        self.config_path = config_path or (get_config_dir() / CONFIG_FILE_NAME)
        self.config = AppConfig()
        self.load()

    def load(self):
        if self.config_path.exists():
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
            self.config.selected_email = data.get("selected_email", "")
            self.config.upload_threads = data.get("upload_threads", 3)
            self.config.recursive = data.get("recursive", False)
            self.config.force_upload = data.get("force_upload", False)
            self.config.delete_after_upload = data.get("delete_after_upload", False)
            self.config.saver_mode = data.get("saver_mode", False)
            self.config.use_quota = data.get("use_quota", False)
            self.config.proxy = data.get("proxy", "")
            creds_data = data.get("credentials", [])
            self.config.credentials = [
                Credential(
                    email=c.get("email", ""),
                    auth_string=c.get("auth_string", ""),
                    language=c.get("language", "en"),
                    service=c.get("service", ""),
                    last_used=c.get("last_used", ""),
                )
                for c in creds_data
            ]

    def save(self):
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(self.config)
        self.config_path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        # Restrict file permissions on Unix (user read/write only)
        if platform.system() != "Windows":
            try:
                self.config_path.chmod(0o600)
            except OSError:
                pass

    def add_credential(self, auth_string: str) -> Credential:
        params = validate_auth_string(auth_string)
        email = params["Email"].strip()
        service = params["service"].strip()
        lang = params.get("lang", "en")
        cleaned = auth_string.strip()

        existing = self.get_credential(email)
        if existing is not None:
            existing.auth_string = cleaned
            existing.language = lang
            existing.service = service
            cred = existing
        else:
            cred = Credential(
                email=email,
                auth_string=cleaned,
                language=lang,
                service=service,
            )
            self.config.credentials.append(cred)
        self.save()
        return cred

    def remove_credential(self, email: str) -> bool:
        cred = self.get_credential(email)
        if cred is None:
            return False
        target = cred.email.lower()
        self.config.credentials = [
            c for c in self.config.credentials if c.email.lower() != target
        ]
        if self.config.selected_email.lower() == target:
            self.config.selected_email = (
                self.config.credentials[0].email if self.config.credentials else ""
            )
        self.save()
        return True

    def get_credential(self, email: str) -> Optional[Credential]:
        target = email.strip().lower()
        if not target:
            return None
        for c in self.config.credentials:
            if c.email.lower() == target:
                return c
        return None

    def set_active(self, email: str) -> bool:
        cred = self.get_credential(email)
        if cred is None:
            return False
        self.config.selected_email = cred.email
        self.save()
        return True

    def mark_used(self, email: str) -> None:
        cred = self.get_credential(email)
        if cred is None:
            return
        cred.last_used = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.save()
