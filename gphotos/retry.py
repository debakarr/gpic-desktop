from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Optional

ERROR_CODES: tuple[str, ...] = (
    "auth_invalid",
    "auth_scope",
    "rate_limited",
    "upload_expired",
    "media_rejected",
    "no_media_key",
    "network",
    "cancelled",
    "partial",
)

RATE_LIMIT_SCHEDULE: tuple[float, ...] = (10.0, 20.0, 40.0, 60.0)


class ProtocolError(RuntimeError):
    """Protocol/HTTP failure tagged with a canonical gpic-core error code."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: Optional[int] = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.retryable = retryable


@dataclass
class RetryConfig:
    max_retries: int = 3
    initial_delay: float = 1.0
    max_delay: float = 30.0
    backoff_factor: float = 2.0


def calculate_backoff(attempt: int, config: RetryConfig) -> float:
    delay = config.initial_delay * (config.backoff_factor ** attempt)
    delay = min(delay, config.max_delay)
    jitter = random.uniform(0, delay * 0.1)
    return delay + jitter


def should_retry(status_code: int) -> bool:
    return status_code >= 500 or status_code == 429


def rate_limit_delay(quota_hit: int, retry_after: Optional[str] = None) -> float:
    """Compute wait seconds for HTTP 429 from Retry-After or fallback schedule."""
    if retry_after is not None:
        try:
            parsed = float(str(retry_after).strip())
            if parsed > 0:
                return parsed
        except ValueError:
            pass
    idx = min(max(quota_hit - 1, 0), len(RATE_LIMIT_SCHEDULE) - 1)
    return RATE_LIMIT_SCHEDULE[idx]


def classify_http_error(
    status_code: int,
    body: str = "",
    *,
    is_resume: bool = False,
) -> str:
    """Map an HTTP status code and optional body to a canonical gpic-core error code."""
    if status_code == 429:
        return "rate_limited"
    if status_code >= 500:
        return "network"
    if status_code == 401:
        return "auth_invalid"
    if status_code == 403:
        return "auth_scope"
    if status_code in (404, 410):
        return "upload_expired" if is_resume else "media_rejected"
    if status_code == 400 and "UNREGISTERED_ON_API_CONSOLE" in (body or "").upper():
        return "auth_invalid"
    if 400 <= status_code < 500:
        return "media_rejected"
    return "network"
