"""Typed errors shared by every AI provider.

The rest of the application never needs to know which HTTP library or which
provider produced a failure: it only catches :class:`ProviderError` and reads
``kind`` to decide what to show to the user.
"""

from __future__ import annotations

from enum import Enum


class ErrorKind(str, Enum):
    """Stable, user-facing categories of provider failures."""

    INVALID_KEY = "invalid_key"
    MODEL_NOT_FOUND = "model_not_found"
    BAD_URL = "bad_url"
    CONNECTION = "connection"
    RATE_LIMIT = "rate_limit"
    PROVIDER = "provider"
    PROTOCOL = "protocol"
    MISSING_CONFIG = "missing_config"
    UNKNOWN = "unknown"


class ProviderError(Exception):
    """Raised for every AI provider failure.

    Args:
        kind: Category of the failure.
        message: Short, human readable explanation.
        details: Optional technical detail (already redacted by the caller).
        status_code: HTTP status code when the failure came from a response.
        retryable: Whether the same request may succeed later.
    """

    def __init__(
        self,
        kind: ErrorKind,
        message: str,
        details: str = "",
        status_code: int | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.details = details
        self.status_code = status_code
        self.retryable = retryable

    def __str__(self) -> str:  # pragma: no cover - trivial formatting
        if self.status_code:
            return f"{self.message} (HTTP {self.status_code})"
        return self.message


class ProviderTestResult:
    """Outcome of the "Test connection" button.

    ``ok`` is True only when a real request succeeded. ``kind`` mirrors
    :class:`ErrorKind` (or ``None`` on success) so the UI can pick an icon.
    """

    def __init__(
        self,
        ok: bool,
        kind: ErrorKind | None,
        message: str,
        details: str = "",
        model_available: bool | None = None,
    ) -> None:
        self.ok = ok
        self.kind = kind
        self.message = message
        self.details = details
        self.model_available = model_available

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return (
            f"ProviderTestResult(ok={self.ok!r}, kind={self.kind!r}, "
            f"message={self.message!r}, model_available={self.model_available!r})"
        )
