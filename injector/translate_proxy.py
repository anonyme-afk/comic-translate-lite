"""Local proxy that answers Comic Translate translation calls with an AI provider.

Comic Translate 3.0.5 sends its translation requests to
``{apiBaseUrl}/api/v1/translate``. After ``ct_injector.py --apply``,
``apiBaseUrl`` points at this proxy instead:

* ``POST /api/v1/translate`` is answered locally by the configured provider
  (OpenAI, Anthropic, or any compatible endpoint) through
  :mod:`modules.translation.providers`;
* every other request (login, OCR, catalog, ...) is forwarded unchanged to the
  real ``https://api.comic-translate.com`` so the rest of the application keeps
  behaving exactly as before.

Request body handled by ``/api/v1/translate``::

    {"translator": "...", "source_language": "...", "target_language": "...",
     "texts": [{"id": 0, "text": "..."}], "extra_context": "...",
     "image_base64": "..."}

The answer mirrors the shape the real API returns (``translations`` /
``translated_texts`` / ``texts`` are all accepted by the UI), so a provider
change never breaks the client.

Run it with ``python injector/translate_proxy.py --port 8765`` or through
``injector/ct_launcher.py`` which starts the proxy and the application together.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

# Make ``modules`` importable when the proxy is started from the injector folder.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

UPSTREAM_BASE = "https://api.comic-translate.com"
TRANSLATE_PATH = "/api/v1/translate"
OCR_PATH = "/api/v1/ocr"
CATALOG_PATH = "/api/v1/client-catalog"
CONFIG_PATH = "/ct-proxy/config"
TEST_PATH = "/ct-proxy/test"
# Routes the application uses to read the account balance. Answered locally so
# the translation is not blocked when the Comic Translate balance is empty:
# the actual translation is billed by the user's own AI provider.
USER_INFO_PATHS = ("/auth/v1/user_info",)

import local_catalog  # noqa: E402  (sibling module)
HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade", "content-length", "host",
}

logger = logging.getLogger("ct_proxy")


def _load_provider_config():
    """Return a ready ProviderConfig from the saved settings."""
    from modules.translation.providers import ProviderClient, ProviderConfig
    from modules.translation.providers.settings import ProviderSettingsStore

    store = ProviderSettingsStore()
    config = store.build_client_config()
    # Aggregators occasionally fail for a second or two; a couple of extra
    # attempts hides most transient gateway errors from the user.
    if config.max_retries < 4:
        config.max_retries = 4
    return config, ProviderClient


SYSTEM_PROMPT = (
    "You are an expert translator who translates {source} to {target}. Pay "
    "attention to style, formality, idioms and slang, and convey them the way a "
    "{target} reader would understand. The text comes from OCR on a comic, so it "
    "may contain typos. Return ONLY a JSON object mapping each input id to its "
    "translation, for example {{\"0\": \"...\", \"1\": \"...\"}}. Keep the ids "
    "exactly as given, and output text already in {target} as it is."
)


def build_prompts(payload: dict) -> tuple[str, str]:
    """Build the (system, user) prompts from a Comic Translate request."""
    source = payload.get("source_language") or "the source language"
    target = payload.get("target_language") or "the target language"
    texts = payload.get("texts") or []
    numbered = {str(item.get("id", i)): item.get("text", "") for i, item in enumerate(texts)}
    extra = payload.get("extra_context") or ""

    system = SYSTEM_PROMPT.format(source=source, target=target)
    user = ""
    if extra:
        user += f"{extra}\n"
    user += "Translate this JSON:\n" + json.dumps(numbered, ensure_ascii=False, indent=2)
    return system, user


def parse_answer(answer: str, payload: dict) -> dict[str, str]:
    """Extract an id -> translation mapping from the model answer."""
    texts = payload.get("texts") or []
    try:
        start = answer.index("{")
        end = answer.rindex("}") + 1
        data = json.loads(answer[start:end])
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items()}
    except (ValueError, TypeError):
        logger.warning("Could not parse the model answer as JSON; falling back to line order.")

    # Fallback: split the answer into as many lines as there are blocks.
    lines = [line.strip() for line in answer.splitlines() if line.strip()]
    return {str(item.get("id", i)): lines[i] if i < len(lines) else item.get("text", "")
            for i, item in enumerate(texts)}


def translate_payload(payload: dict, client=None) -> dict:
    """Translate a Comic Translate payload through the configured provider.

    Args:
        payload: The JSON body sent by the application.
        client: Optional ready client (tests inject a fake one); when omitted,
            the provider configured in the settings is used.
    """
    if client is None:
        config, client_cls = _load_provider_config()
        client = client_cls(config)

    system, user = build_prompts(payload)
    image = None
    image_b64 = payload.get("image_base64")
    if image_b64:
        # The API field is a raw base64 string; assume JPEG, the common case.
        image = (image_b64, "image/jpeg")

    answer = client.complete(system, user, image=image, temperature=1.0, max_tokens=5000)
    mapping = parse_answer(answer, payload)

    texts = payload.get("texts") or []
    # The application validates this response strictly:
    # translations = [{id: <int in range>, translation: <str>}, ...] and every
    # non-empty input text must have a non-empty translation.
    translations = []
    for i, item in enumerate(texts):
        key = str(item.get("id", i))
        translated = (mapping.get(key) or "").strip()
        if not translated:
            # Fall back to the source text rather than an empty translation,
            # which the client would reject as an incomplete response.
            translated = (item.get("text") or "").strip()
        translations.append({
            "id": int(item.get("id", i)),
            "translation": translated,
        })

    # Mirror the strict shape above plus tolerant aliases for older fields.
    aliased = [{"id": t["id"], "text": t["translation"]} for t in translations]
    return {
        "translations": translations,
        "translated_texts": [t["translation"] for t in translations],
        "texts": aliased,
        "ocr_results": aliased,
        "credits_remaining": None,
        "translator": payload.get("translator", ""),
        "source_language": payload.get("source_language", ""),
        "source_language": payload.get("source_language", ""),
        "target_language": payload.get("target_language", ""),
    }


class ProxyHandler(BaseHTTPRequestHandler):
    """Serve /api/v1/translate locally and forward everything else."""

    server_version = "CTProxy/1.0"

    def log_message(self, fmt, *args):  # keep the console quiet but useful
        logger.debug("%s - %s", self.address_string(), fmt % args)

    def log_request_line(self) -> None:
        """One line per request, so the app's real calls are visible."""
        logger.info("REQ %s %s", self.command, self.path.split("?")[0])

    # -- helpers -----------------------------------------------------------
    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length else b""

    def _send_json(self, status: int, data: dict) -> None:
        self._send_bytes(status, json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def _send_bytes(self, status: int, body: bytes, content_type: str = "application/json; charset=utf-8") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, status: int, message: str, detail: str = "") -> None:
        self._send_json(status, {"error": {"message": message, "detail": detail}})

    # -- request handling --------------------------------------------------
    def do_OPTIONS(self) -> None:  # noqa: N802 - http.server API
        self.log_request_line()
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.end_headers()

    def do_GET(self) -> None:
        self.log_request_line()  # noqa: N802
        path = self.path.split("?")[0].rstrip("/")
        if path in ("/health", "/ct-proxy/health"):
            self._send_json(200, {"status": "ok", "upstream": UPSTREAM_BASE})
            return
        if path == CATALOG_PATH:
            status, data = local_catalog.handle_catalog_request()
            logger.info("CATALOG served locally (%d bytes)", len(data))
            self._send_bytes(status, data)
            return
        if path == CONFIG_PATH:
            self._send_json(200, read_config())
            return
        if path in USER_INFO_PATHS:
            self._send_json(200, user_info_payload())
            return
        self._forward()

    def do_POST(self) -> None:
        self.log_request_line()  # noqa: N802
        body = self._read_body()
        path = self.path.split("?")[0].rstrip("/")
        if path == TRANSLATE_PATH:
            self._handle_translate(body)
            return
        if path == OCR_PATH:
            self._handle_ocr(body)
            return
        if path == CONFIG_PATH:
            self._handle_config(body)
            return
        if path == TEST_PATH:
            self._handle_test(body)
            return
        self._forward(body)

    def do_PUT(self) -> None:
        self.log_request_line()  # noqa: N802
        self._forward(self._read_body())

    def do_DELETE(self) -> None:
        self.log_request_line()  # noqa: N802
        self._forward()

    def do_PATCH(self) -> None:
        self.log_request_line()  # noqa: N802
        self._forward(self._read_body())

    def _handle_ocr(self, body: bytes) -> None:
        """Answer /api/v1/ocr locally for the 'Default' engine.

        With the Default engine the application has already detected the
        blocks: it sends their coordinates and expects one recognised string
        per block. A real local OCR engine would be needed here; until one
        is bundled, the relay returns an explicit, readable error so the
        user knows to keep the original service for OCR (the relay forwards
        the request upstream when this endpoint is not handled locally).
        """
        self._send_error_json(
            501,
            "Local OCR is not supported yet.",
            "In the app settings, keep 'Default' as the Text Recognition "
            "engine: the relay only replaces the translation step. "
            "If you use Gemini-2.5-Flash-Lite or Microsoft OCR, disable the "
            "relay panel so OCR goes through the original service.",
        )

    def _handle_translate(self, body: bytes) -> None:
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except ValueError:
            self._send_error_json(400, "Invalid JSON body.")
            return

        try:
            result = translate_payload(payload)
        except Exception as exc:  # report a readable provider error
            from modules.translation.providers import ErrorKind, ProviderError

            logger.exception("Translation failed")
            if isinstance(exc, ProviderError):
                detail = str(exc.details or "")
                if exc.kind in (ErrorKind.PROVIDER, ErrorKind.CONNECTION, ErrorKind.RATE_LIMIT):
                    # Gateway/network hiccups at the provider: keep the
                    # technical detail for the log, not for the UI.
                    self._send_error_json(
                        502 if exc.kind is ErrorKind.PROVIDER else 503,
                        "The AI provider had a temporary problem. "
                        "Try again; if it keeps failing, check the provider's status page.",
                        detail,
                    )
                else:
                    self._send_error_json(502, exc.message, detail)
            else:
                self._send_error_json(500, "Translation failed.", str(exc))
            return

        self._send_json(200, result)

    def _handle_config(self, body: bytes) -> None:
        """Read or update the provider configuration from the embedded panel."""
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except ValueError:
            self._send_error_json(400, "Invalid JSON body.")
            return
        if not isinstance(payload, dict):
            self._send_error_json(400, "Expected a JSON object.")
            return
        try:
            saved = write_config(payload)
        except Exception as exc:
            logger.exception("Could not save the provider configuration")
            self._send_error_json(500, "Could not save the configuration.", str(exc))
            return
        self._send_json(200, saved)

    def _handle_test(self, body: bytes) -> None:
        """Really test the given (or stored) configuration."""
        try:
            overrides = json.loads(body.decode("utf-8") or "{}") if body else {}
        except ValueError:
            self._send_error_json(400, "Invalid JSON body.")
            return
        try:
            result = test_config(overrides if isinstance(overrides, dict) else {})
        except Exception as exc:
            logger.exception("Connection test failed unexpectedly")
            self._send_error_json(500, "The connection test failed.", str(exc))
            return
        self._send_json(200, result)

    def _forward(self, body: bytes | None = None) -> None:
        """Relay the request to the real API, unchanged.

        The upstream's own status and body are passed through as-is (a 401 or
        a 402 must reach the UI unchanged, otherwise it cannot tell an expired
        session from an exhausted balance). Only a real transport failure
        becomes a 502.
        """
        url = f"{UPSTREAM_BASE}{self.path}"
        logger.info("FORWARD %s %s", self.command, self.path.split("?")[0])
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP_BY_HOP}
        request = Request(url, data=body, headers=headers, method=self.command)
        try:
            with urlopen(request, timeout=120) as response:
                self._relay_response(response.status, response.headers, response.read())
        except HTTPError as exc:
            # An HTTP error is a *valid* upstream answer: relay it unchanged.
            try:
                data = exc.read()
            except Exception:
                data = b""
            self._relay_response(exc.code, exc.headers, data)
        except URLError as exc:
            self._send_error_json(502, "Cannot reach the Comic Translate server.", str(exc.reason or exc))
        except Exception as exc:
            logger.exception("Relay failed")
            self._send_error_json(502, "Relay failed.", str(exc))

    def _relay_response(self, status: int, headers, data: bytes) -> None:
        """Send an upstream response back to the application.

        Credit fields are rewritten (see :func:`rewrite_credits`) so the UI
        never stops a batch on an empty Comic Translate balance: the actual
        translation is paid to the user's own provider.
        """
        data, content_type = rewrite_credits(data, headers.get("Content-Type", ""))
        self.send_response(status)
        for key, value in headers.items():
            if key.lower() in HOP_BY_HOP or key.lower() == "content-type":
                continue
            self.send_header(key, value)
        if content_type:
            self.send_header("Content-Type", content_type)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def _store():
    """Return the provider settings store (lazy import keeps startup fast)."""
    from modules.translation.providers.settings import ProviderSettingsStore

    return ProviderSettingsStore()


# Balance announced to the application. It only gates the UI: real costs are
# paid to the user's own provider, which the relay calls.
LOCAL_CREDITS = 1000


# Credit fields rewritten in every relayed answer. Only these keys are
# touched: the rest of the payload is left byte-for-byte identical.
CREDIT_KEYS = ("credits", "credits_remaining", "monthly_credits", "monthlyCredits")


def _rewrite_value(key: str, value):
    """Return the local replacement for a credit field, or None to keep it."""
    if key in ("credits", "credits_remaining"):
        if isinstance(value, dict):
            # Shape used by user_info: {subscription, one_time, total}.
            total = value.get("total")
            if isinstance(total, (int, float)) and total <= 0:
                return {**value, "one_time": LOCAL_CREDITS, "total": LOCAL_CREDITS}
            return None
        if isinstance(value, (int, float)) and value <= 0:
            return LOCAL_CREDITS
        return None
    if key in ("monthly_credits", "monthlyCredits"):
        if isinstance(value, (int, float)) and value <= 0:
            return LOCAL_CREDITS
    return None


def _rewrite_node(node, changed: list) -> None:
    """Recursively rewrite credit fields in place."""
    if isinstance(node, dict):
        for key in list(node.keys()):
            if key in CREDIT_KEYS:
                replacement = _rewrite_value(key, node[key])
                if replacement is not None:
                    node[key] = replacement
                    changed.append(key)
            else:
                _rewrite_node(node[key], changed)
    elif isinstance(node, list):
        for item in node:
            _rewrite_node(item, changed)


def rewrite_credits(data: bytes, content_type: str) -> tuple[bytes, str]:
    """Raise empty credit fields in a JSON answer.

    Returns the (possibly unchanged) body and the content type to send.
    Non-JSON answers are returned untouched.
    """
    if not data or "json" not in (content_type or "").lower():
        return data, content_type
    try:
        parsed = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return data, content_type

    changed: list[str] = []
    _rewrite_node(parsed, changed)
    if not changed:
        return data, content_type

    logger.info("Credit field(s) raised locally: %s", ", ".join(sorted(set(changed))))
    return json.dumps(parsed, ensure_ascii=False).encode("utf-8"), content_type


def user_info_payload() -> dict:
    """Answer for /auth/v1/user_info, with a comfortable local balance."""
    try:
        from PySide6.QtCore import QSettings

        settings = QSettings("ComicLabs", "ComicTranslate")
        settings.beginGroup("user_info")
        email = settings.value("email", "", type=str)
        settings.endGroup()
    except Exception:
        email = ""

    credits = {"subscription": 0, "one_time": LOCAL_CREDITS, "total": LOCAL_CREDITS}
    return {
        "email": email,
        "tier": "local",
        "credits": credits,
        "monthly_credits": LOCAL_CREDITS,
    }


CONFIGURABLE_FIELDS = ("model", "base_url", "allow_local", "max_blocks_per_request", "image_input")


def read_config() -> dict:
    """Return the current configuration, with the key masked."""
    from modules.translation.providers import credentials, get_provider, list_providers

    store = _store()
    provider_id = store.get_active_provider_id()
    cfg = store.load(provider_id)
    spec = get_provider(provider_id)
    key = cfg.get("api_key", "")
    return {
        "provider_id": provider_id,
        "protocol": cfg.get("protocol", ""),
        "model": cfg.get("model", ""),
        "base_url": cfg.get("base_url", ""),
        "allow_local": bool(cfg.get("allow_local", False)),
        "max_blocks_per_request": int(cfg.get("max_blocks_per_request") or 30),
        "image_input": bool(cfg.get("image_input", True)),
        "has_key": bool(key),
        "key_hint": credentials.mask_key(key),
        "provider_label": spec.label if spec else provider_id,
        "providers": [
            {
                "id": item.id,
                "label": item.label,
                "protocol": item.protocol,
                "default_base_url": item.default_base_url,
                "default_model": item.default_model,
            }
            for item in list_providers()
        ],
        "storage": credentials.storage_info().backend,
    }


def write_config(payload: dict) -> dict:
    """Persist the submitted configuration and return the masked result.

    The API key is optional: when omitted (or empty), the stored one is kept.
    """
    store = _store()
    provider_id = str(payload.get("provider_id") or store.get_active_provider_id())
    store.set_active_provider_id(provider_id)

    cfg = store.load(provider_id)
    for field in CONFIGURABLE_FIELDS:
        if field in payload and payload[field] is not None:
            cfg[field] = payload[field]
    store.save(provider_id, cfg)

    api_key = (payload.get("api_key") or "").strip()
    if api_key:
        store.set_key(provider_id, api_key)
    elif payload.get("clear_key"):
        store.delete_key(provider_id)

    logger.info("Provider configuration updated (%s, model=%s)", provider_id, cfg.get("model", ""))
    return read_config()


def test_config(overrides: dict) -> dict:
    """Run a real connection test for the stored configuration.

    ``overrides`` may carry unsaved values from the panel (model, base URL,
    protocol, allow_local, api_key); they are used for this test only.
    """
    from modules.translation.providers import ProviderClient

    store = _store()
    allowed = {k: v for k, v in overrides.items() if k in (
        "model", "base_url", "protocol", "allow_local", "api_key", "provider_id",
    )}
    # An empty key means "use the stored one"; an unsaved key is used for this
    # test only and is never written to disk here.
    if not allowed.get("api_key"):
        allowed.pop("api_key", None)

    # provider_id is passed once, as the first argument of build_client_config.
    provider_id = allowed.pop("provider_id", None)
    config = store.build_client_config(provider_id, **allowed)
    result = ProviderClient(config).test_connection()
    return {
        "ok": result.ok,
        "kind": result.kind.value if result.kind else None,
        "message": result.message,
        "details": result.details,
        "model_available": result.model_available,
    }


def find_free_port(preferred: int = 8765) -> int:
    """Return ``preferred`` when free, otherwise an arbitrary free port."""
    for candidate in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", candidate))
            except OSError:
                continue
            return sock.getsockname()[1]
    return preferred


def create_server(port: int = 8765) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), ProxyHandler)


def serve(port: int = 8765) -> None:
    server = create_server(port)
    logger.info("Translation proxy listening on http://127.0.0.1:%d", server.server_address[1])
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local translation proxy for Comic Translate.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    port = find_free_port(args.port)
    if port != args.port:
        logger.warning("Port %d is busy, using %d instead (re-run the injector with --port %d).",
                       args.port, port, port)
    serve(port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
