"""HTTP client shared by every AI provider.

Responsibilities:

* build the headers and payload through the selected protocol;
* retry transient failures (network errors, 408/409/429/5xx) with exponential
  backoff and jitter, honouring ``Retry-After``;
* turn every failure into a :class:`ProviderError` with a readable message;
* never log or return an API key.
"""

from __future__ import annotations

import json
import logging
import random
import time
from dataclasses import dataclass, field

import requests

from .errors import ErrorKind, ProviderError
from .protocols import protocol_for
from .redact import redact
from .urls import check_api_url

logger = logging.getLogger(__name__)

RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 529}
DEFAULT_TIMEOUT = (10, 120)  # (connect, read) seconds


@dataclass
class ProviderConfig:
    """Everything needed to talk to one provider.

    Args:
        provider_id: Id from the registry (``openai``, ``anthropic``...).
        api_key: Secret; never persisted in clear text by this class.
        model: Free-form model identifier typed by the user.
        base_url: Editable API base URL.
        protocol: Wire protocol; defaults to the registry value.
        allow_local: Accept private/loopback endpoints.
        timeout: ``(connect, read)`` or a single float.
        max_retries: Number of retries after the first attempt.
        extra_headers: Additional static headers.
        enforce_url_policy: Validate ``base_url`` before each request. Disable
            it only for a trusted relay target chosen by the application
            itself (never for a user-typed URL).
    """

    provider_id: str
    api_key: str = ""
    model: str = ""
    base_url: str = ""
    protocol: str = ""
    allow_local: bool = False
    timeout: float | tuple[float, float] = DEFAULT_TIMEOUT
    max_retries: int = 3
    extra_headers: dict[str, str] = field(default_factory=dict)
    enforce_url_policy: bool = True

    def resolved_protocol(self) -> str:
        if self.protocol:
            return self.protocol
        from .spec import get_provider

        spec = get_provider(self.provider_id)
        return spec.protocol if spec else "openai"

    def require_ready(self) -> None:
        """Raise a readable error when the configuration cannot be used."""
        if not (self.base_url or "").strip():
            raise ProviderError(ErrorKind.MISSING_CONFIG, "The API URL is required.")
        if not (self.model or "").strip():
            raise ProviderError(ErrorKind.MISSING_CONFIG, "The model identifier is required.")


def _retry_delay(attempt: int, response: "requests.Response | None" = None) -> float:
    """Seconds to wait before retry number ``attempt`` (1-based)."""
    if response is not None:
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            try:
                return min(float(retry_after), 60.0)
            except ValueError:
                pass
    base = min(2 ** (attempt - 1), 30)
    # Gateway errors (502/503/504) are often momentary upstream hiccups at
    # aggregators; give them a bit more time before the next attempt.
    if response is not None and response.status_code in (502, 503, 504):
        base = max(base, 3)
    return base + random.uniform(0, base * 0.25)


def _error_from_response(response: "requests.Response", secrets: list[str]) -> ProviderError:
    """Map an HTTP error response to a typed, redacted ProviderError."""
    status = response.status_code
    body = redact(response.text[:2000], secrets)

    # Try to extract the provider's own message.
    provider_msg = ""
    try:
        data = response.json()
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict):
                provider_msg = str(err.get("message") or err.get("type") or "")
            elif isinstance(err, str):
                provider_msg = err
            if not provider_msg:
                provider_msg = str(data.get("message") or data.get("detail") or "")
    except (ValueError, TypeError):
        provider_msg = ""

    provider_msg = redact(provider_msg, secrets)
    suffix = f" {provider_msg}" if provider_msg else ""

    if status in (401, 403):
        kind = ErrorKind.INVALID_KEY
        message = "Invalid API key, or this key is not allowed to use this model."
    elif status == 404:
        kind = ErrorKind.MODEL_NOT_FOUND
        message = "Model or endpoint not found. Check the model identifier and the API URL."
    elif status == 400 and ("model" in provider_msg.lower()):
        kind = ErrorKind.MODEL_NOT_FOUND
        message = "The provider rejected the model identifier."
    elif status == 400:
        kind = ErrorKind.PROVIDER
        message = "The provider rejected the request."
    elif status == 429:
        kind = ErrorKind.RATE_LIMIT
        message = "Rate limit reached. Wait a moment and try again."
    elif status >= 500:
        kind = ErrorKind.PROVIDER
        message = "The provider is unavailable right now."
    else:
        kind = ErrorKind.PROVIDER
        message = "The provider returned an error."

    return ProviderError(
        kind,
        message + suffix,
        details=body,
        status_code=status,
        retryable=status in RETRYABLE_STATUS,
    )


class ProviderClient:
    """Small synchronous client used by the translation engine and the UI test."""

    def __init__(self, config: ProviderConfig, session: requests.Session | None = None) -> None:
        self.config = config
        self._session = session or requests.Session()
        self._protocol = protocol_for(config.resolved_protocol())

    # -- internals ---------------------------------------------------------
    @property
    def _secrets(self) -> list[str]:
        return [self.config.api_key] if self.config.api_key else []

    def _headers(self) -> dict[str, str]:
        extra = {}
        from .spec import get_provider

        spec = get_provider(self.config.provider_id)
        if spec:
            extra.update(spec.extra_headers)
        extra.update(self.config.extra_headers)
        return self._protocol.headers(self.config.api_key, extra)

    def _check_url(self) -> str:
        if not self.config.enforce_url_policy:
            return self.config.base_url.strip()
        check = check_api_url(self.config.base_url, allow_local=self.config.allow_local)
        if not check.ok:
            raise ProviderError(ErrorKind.BAD_URL, check.reason)
        return check.url

    def _request(self, method: str, url: str, **kwargs) -> requests.Response:
        """Perform a request, retrying transient failures."""
        attempts = max(0, int(self.config.max_retries)) + 1
        last_error: ProviderError | None = None

        for attempt in range(1, attempts + 1):
            try:
                response = self._session.request(
                    method, url, timeout=self.config.timeout, **kwargs
                )
            except requests.exceptions.InvalidURL as exc:
                raise ProviderError(ErrorKind.BAD_URL, "The API URL is invalid.", details=str(exc)) from exc
            except requests.exceptions.MissingSchema as exc:
                raise ProviderError(
                    ErrorKind.BAD_URL, "The API URL must start with http:// or https://", details=str(exc)
                ) from exc
            except requests.exceptions.SSLError as exc:
                raise ProviderError(
                    ErrorKind.CONNECTION,
                    "TLS/SSL error while contacting the provider. Check the URL and your proxy.",
                    details=redact(exc, self._secrets),
                ) from exc
            except requests.exceptions.ProxyError as exc:
                raise ProviderError(
                    ErrorKind.CONNECTION, "Proxy error while contacting the provider.", details=str(exc)
                ) from exc
            except requests.exceptions.ConnectTimeout as exc:
                last_error = ProviderError(
                    ErrorKind.CONNECTION, "Connection to the provider timed out.", details=str(exc), retryable=True
                )
            except requests.exceptions.ReadTimeout as exc:
                last_error = ProviderError(
                    ErrorKind.CONNECTION,
                    "The provider took too long to answer.",
                    details=str(exc),
                    retryable=True,
                )
            except requests.exceptions.ConnectionError as exc:
                last_error = ProviderError(
                    ErrorKind.CONNECTION,
                    "Unable to reach the provider. Check the URL and your internet connection.",
                    details=redact(exc, self._secrets),
                    retryable=True,
                )
            except requests.exceptions.RequestException as exc:
                raise ProviderError(
                    ErrorKind.UNKNOWN, "The request failed.", details=redact(exc, self._secrets)
                ) from exc
            else:
                if response.status_code < 400:
                    return response
                error = _error_from_response(response, self._secrets)
                if not error.retryable or attempt == attempts:
                    raise error
                last_error = error

            delay = _retry_delay(attempt)
            logger.warning(
                "Provider request failed (%s), retrying in %.1fs (attempt %d/%d)",
                last_error.kind if last_error else "unknown",
                delay,
                attempt,
                attempts,
            )
            time.sleep(delay)

        raise last_error or ProviderError(ErrorKind.UNKNOWN, "The request failed.")

    # -- public API --------------------------------------------------------
    def list_models(self) -> list[str] | None:
        """Return model ids exposed by the provider, or None if unsupported."""
        base = self._check_url()
        url = self._protocol.models_endpoint(base)
        try:
            response = self._request("GET", url, headers=self._headers())
        except ProviderError as exc:
            if exc.status_code in (404, 405, 501):
                return None
            raise
        try:
            data = response.json()
        except ValueError:
            return None
        items = data.get("data") if isinstance(data, dict) else None
        if not isinstance(items, list):
            return None
        ids = [str(item.get("id")) for item in items if isinstance(item, dict) and item.get("id")]
        return ids or None

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        image: tuple[str, str] | None = None,
        temperature: float = 1.0,
        max_tokens: int = 5000,
    ) -> str:
        """Send a chat request and return the model's text answer."""
        self.config.require_ready()
        base = self._check_url()
        url = self._protocol.endpoint(base)
        payload = self._protocol.build_payload(
            self.config.model,
            system_prompt,
            user_prompt,
            image=image,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        headers = self._headers()
        response = self._request("POST", url, headers=headers, data=json.dumps(payload))

        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderError(
                ErrorKind.PROTOCOL,
                "The provider returned a non-JSON answer. Is the API URL correct?",
                details=redact(response.text[:500], self._secrets),
            ) from exc
        return self._protocol.parse_response(data)

    def test_connection(self) -> "ProviderTestResult":
        """Really exercise the configured endpoint and summarise the outcome."""
        from .errors import ProviderTestResult

        try:
            self.config.require_ready()
        except ProviderError as exc:
            return ProviderTestResult(False, exc.kind, exc.message)

        if not self.config.api_key and self._protocol.id == "anthropic":
            return ProviderTestResult(False, ErrorKind.MISSING_CONFIG, "The API key is required.")

        check = check_api_url(self.config.base_url, allow_local=self.config.allow_local)
        if not check.ok and self.config.enforce_url_policy:
            return ProviderTestResult(False, ErrorKind.BAD_URL, check.reason)

        model_available: bool | None = None
        try:
            models = self.list_models()
        except ProviderError as exc:
            return ProviderTestResult(False, exc.kind, exc.message, exc.details)
        except Exception as exc:  # pragma: no cover - defensive
            return ProviderTestResult(False, ErrorKind.UNKNOWN, "Unexpected error while testing.", str(exc))

        if models is not None:
            model_available = self.config.model in models
            if not model_available:
                suggestion = ", ".join(models[:6])
                return ProviderTestResult(
                    False,
                    ErrorKind.MODEL_NOT_FOUND,
                    f"The model {self.config.model!r} is not offered by this provider.",
                    details=f"Available models: {suggestion}" if suggestion else "",
                    model_available=False,
                )

        # A models listing proves the key and URL, but not that chat works;
        # run one minimal completion to validate the protocol too.
        try:
            answer = self.complete(
                "You are a connectivity test.",
                "Reply with the single word: OK",
                temperature=0.0,
                max_tokens=16,
            )
        except ProviderError as exc:
            return ProviderTestResult(False, exc.kind, exc.message, exc.details, model_available)
        except Exception as exc:  # pragma: no cover - defensive
            return ProviderTestResult(False, ErrorKind.UNKNOWN, "Unexpected error while testing.", str(exc))

        detail = f"Model {self.config.model!r} answered: {redact(answer)[:80]}"
        return ProviderTestResult(True, None, "Connection successful.", detail, model_available)
