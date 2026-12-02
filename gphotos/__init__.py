from __future__ import annotations

import importlib.metadata
import re
from pathlib import Path


def get_package_version() -> str:
    """Return the installed 'gpic-desktop' package version, with pyproject.toml fallback."""
    for dist_name in ("gpic-desktop", "gpic"):
        try:
            ver = importlib.metadata.version(dist_name)
            if ver:
                return ver
        except importlib.metadata.PackageNotFoundError:
            continue
        except Exception:
            continue

    pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
    try:
        text = pyproject.read_text(encoding="utf-8")
        match = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
        if match:
            return match.group(1)
    except OSError:
        pass

    return "0.3.0"


__version__ = get_package_version()
