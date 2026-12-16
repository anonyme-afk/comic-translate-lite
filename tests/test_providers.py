"""Tests for the injector and the translation proxy (no network, no real key)."""

from __future__ import annotations

import json
import shutil
import threading
from pathlib import Path
from urllib.request import Request, urlopen

import pytest

INJECTOR_DIR = Path(__file__).resolve().parent.parent / "injector"
import sys

sys.path.insert(0, str(INJECTOR_DIR))

import ct_injector  # noqa: E402
import translate_proxy  # noqa: E402


# ---------------------------------------------------------------- injector
@pytest.fixture
def fake_install(tmp_path):
    desktop = tmp_path / "resources" / "views" / "desktop"
    assets = desktop / "assets"
    assets.mkdir(parents=True)
    (tmp_path / "resources" / "version.json").write_text('{"version": "3.0.5"}', encoding="utf-8")
    (assets / "main.js").write_text(
        'const Ks={siteBaseUrl:"https://www.comic-translate.com",'
        'apiBaseUrl:"https://api.comic-translate.com"};',
        encoding="utf-8",
    )
    (assets / "other.js").write_text("console.log('nothing here');", encoding="utf-8")
    return tmp_path


def test_status_on_untouched_install(fake_install):
    info = ct_injector.status(fake_install)
    assert info["exists"] is True
    assert info["version"] == "3.0.5"
    assert info["patched"] is False
    assert len(info["api_files"]) == 1


def test_apply_then_restore_is_lossless(fake_install):
    desktop = fake_install / "resources" / "views" / "desktop"
    asset = desktop / "assets" / "main.js"
    index = desktop / "index.html"
    index.write_text("<html><body><div id=\"root\"></div></body></html>", encoding="utf-8")
    original = asset.read_bytes()
    original_index = index.read_bytes()

    result = ct_injector.apply_patch(fake_install, 8765)
    assert asset in result.changed
    assert index in result.changed
    assert "http://127.0.0.1:8765" in asset.read_text(encoding="utf-8")
    assert "https://api.comic-translate.com" not in asset.read_text(encoding="utf-8")
    assert ct_injector.status(fake_install)["patched"] is True

    # The panel is installed and linked from index.html.
    panel = desktop / "assets" / ct_injector.PANEL_NAME
    assert panel.is_file()
    assert "http://127.0.0.1:8765" in panel.read_text(encoding="utf-8")
    assert ct_injector.PANEL_NAME in index.read_text(encoding="utf-8")

    ct_injector.restore(fake_install)
    assert asset.read_bytes() == original
    assert index.read_bytes() == original_index
    assert not panel.exists()
    assert ct_injector.status(fake_install)["patched"] is False


def test_apply_is_idempotent_and_updates_port(fake_install):
    asset = fake_install / "resources" / "views" / "desktop" / "assets" / "main.js"
    ct_injector.apply_patch(fake_install, 8765)
    second = ct_injector.apply_patch(fake_install, 8790)
    text = asset.read_text(encoding="utf-8")
    assert "http://127.0.0.1:8790" in text
    assert "8765" not in text
    assert asset in second.changed


def test_backup_keeps_the_original(fake_install):
    asset = fake_install / "resources" / "views" / "desktop" / "assets" / "main.js"
    original = asset.read_bytes()
    ct_injector.apply_patch(fake_install, 8765)
    backup = ct_injector.backup_dir(fake_install) / "assets" / "main.js"
    assert backup.read_bytes() == original


def test_apply_without_ui_changes_nothing(tmp_path):
    result = ct_injector.apply_patch(tmp_path, 8765)
    assert result.changed == []
    assert result.skipped


def test_restore_without_backup_is_harmless(tmp_path):
    result = ct_injector.restore(tmp_path)
    assert result.changed == []
    assert result.skipped


# ---------------------------------------------------------------- proxy
class FakeClient:
    """Stand-in for ProviderClient: echoes a deterministic answer."""

    def __init__(self, answer=None):
        self.answer = answer
        self.calls = []

    def complete(self, system, user, **kwargs):
        self.calls.append({"system": system, "user": user, **kwargs})
        if self.answer is not None:
            return self.answer
        ids = list(json.loads(user.split("Translate this JSON:", 1)[1]).keys())
        return json.dumps({i: f"trad-{i}" for i in ids})


def test_build_prompts_contains_languages_and_blocks():
    payload = {
        "source_language": "English",
        "target_language": "French",
        "texts": [{"id": 0, "text": "hello"}],
        "extra_context": "Tintin is the hero",
    }
    system, user = translate_proxy.build_prompts(payload)
    assert "English" in system and "French" in system
    assert "Tintin" in user
    assert '"0": "hello"' in user


def test_translate_payload_returns_ui_friendly_shape():
    payload = {
        "source_language": "English",
        "target_language": "French",
        "texts": [{"id": 0, "text": "hello"}, {"id": 1, "text": "world"}],
    }
    result = translate_proxy.translate_payload(payload, client=FakeClient())
    # The application requires {id: int, translation: str} and a translation
    # for every non-empty input text.
    assert result["translations"] == [
        {"id": 0, "translation": "trad-0"},
        {"id": 1, "translation": "trad-1"},
    ]
    assert result["translated_texts"] == ["trad-0", "trad-1"]
    assert result["texts"] == [
        {"id": 0, "text": "trad-0"},
        {"id": 1, "text": "trad-1"},
    ]


def test_translate_payload_never_returns_empty_translations():
    """A missing block falls back to the source text, not an empty string."""
    class PartialClient:
        def complete(self, system, user, **kwargs):
            return '{"0": "seulement le premier"}'

    payload = {
        "texts": [{"id": 0, "text": "hello"}, {"id": 1, "text": "world"}],
    }
    result = translate_proxy.translate_payload(payload, client=PartialClient())
    assert result["translations"][0] == {"id": 0, "translation": "seulement le premier"}
    assert result["translations"][1] == {"id": 1, "translation": "world"}


def test_translate_payload_falls_back_on_unparsable_answer():
    payload = {"texts": [{"id": 0, "text": "a"}, {"id": 1, "text": "b"}]}
    result = translate_proxy.translate_payload(payload, client=FakeClient("ligne un\nligne deux"))
    assert result["translated_texts"] == ["ligne un", "ligne deux"]


def test_translate_payload_sends_image():
    client = FakeClient()
    payload = {"texts": [{"id": 0, "text": "x"}], "image_base64": "QUJD"}
    translate_proxy.translate_payload(payload, client=client)
    assert client.calls[0]["image"] == ("QUJD", "image/jpeg")


@pytest.fixture
def live_server():
    server = translate_proxy.create_server(0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    yield f"http://127.0.0.1:{port}"
    server.shutdown()
    server.server_close()


def test_health_endpoint(live_server):
    with urlopen(f"{live_server}/health", timeout=10) as response:
        data = json.loads(response.read())
    assert data["status"] == "ok"


def test_translate_endpoint_via_http(live_server, monkeypatch):
    """The real HTTP route answers with the provider's translations."""
    monkeypatch.setattr(translate_proxy, "translate_payload", lambda payload: {
        "translations": [{"id": 0, "text": "bonjour"}],
        "translated_texts": ["bonjour"],
        "texts": [{"id": 0, "text": "bonjour"}],
    })
    body = json.dumps({"texts": [{"id": 0, "text": "hello"}]}).encode()
    request = Request(
        f"{live_server}/api/v1/translate",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=10) as response:
        data = json.loads(response.read())
    assert data["translated_texts"] == ["bonjour"]


def test_translate_endpoint_reports_provider_error(live_server, monkeypatch):
    from modules.translation.providers import ErrorKind, ProviderError

    def boom(payload):
        raise ProviderError(ErrorKind.INVALID_KEY, "Invalid API key.")

    monkeypatch.setattr(translate_proxy, "translate_payload", boom)
    request = Request(
        f"{live_server}/api/v1/translate",
        data=b'{"texts": []}',
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(Exception) as info:
        urlopen(request, timeout=10)
    assert "502" in str(info.value)


def test_invalid_json_is_rejected(live_server):
    request = Request(
        f"{live_server}/api/v1/translate",
        data=b"not json",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(Exception) as info:
        urlopen(request, timeout=10)
    assert "400" in str(info.value)


def test_find_free_port_returns_a_usable_port():
    port = translate_proxy.find_free_port(8765)
    assert isinstance(port, int) and port > 0


def test_test_config_accepts_provider_id_override(monkeypatch):
    """Regression: provider_id was passed twice and raised a TypeError."""
    captured = {}

    class FakeProviderClient:
        def __init__(self, config):
            captured["config"] = config

        def test_connection(self):
            from modules.translation.providers.errors import ProviderTestResult

            return ProviderTestResult(True, None, "Connection successful.")

    monkeypatch.setattr(
        "modules.translation.providers.ProviderClient", FakeProviderClient
    )
    result = translate_proxy.test_config(
        {"provider_id": "openai_compatible", "model": "XR/gemini-3.8-flash"}
    )
    assert result["ok"] is True
    assert captured["config"].model == "XR/gemini-3.8-flash"
    assert captured["config"].provider_id == "openai_compatible"


def test_client_catalog_is_served_locally(live_server, monkeypatch):
    """The app validates translators against /api/v1/client-catalog."""
    import local_catalog
    from modules.translation.providers import settings as provider_settings

    monkeypatch.setattr(
        provider_settings.ProviderSettingsStore, "get_active_provider_id",
        lambda self: "openai_compatible",
    )
    monkeypatch.setattr(
        provider_settings.ProviderSettingsStore, "load",
        lambda self, pid: {"model": "XR/gemini-3.8-flash", "api_key": "x"},
    )
    with urlopen(f"{live_server}/api/v1/client-catalog", timeout=10) as response:
        catalog = json.loads(response.read())

    assert catalog["schema_version"] == 1
    assert isinstance(catalog["translator_aliases"], dict)
    assert isinstance(catalog["ocr_aliases"], dict)
    translators = catalog["translators"]
    assert len(translators) == 1
    assert translators[0]["label"] == "XR/gemini-3.8-flash (local)"
    assert catalog["default_translator"] == translators[0]["id"]
    assert all(isinstance(t["credits"], int) for t in translators)
    assert catalog["ocr_models"] == [{"id": "Default", "label": "Default", "credits": 0}]
    # A past expiry forces the app to refresh instead of reusing its cache.
    assert catalog["expires_at"] < "2001-01-01"
    assert all({"value", "label", "code"} <= set(l) for l in catalog["target_languages"])


def test_translate_accepts_the_catalog_translator(live_server, monkeypatch):
    """A translation request using the catalog id returns a strict shape."""
    import local_catalog

    class FakeProviderClient:
        def __init__(self, config):
            pass

        def complete(self, system, user, **kwargs):
            import json as j

            ids = list(j.loads(user.split("Translate this JSON:", 1)[1]).keys())
            return j.dumps({i: f"trad-{i}" for i in ids})

    import translate_proxy

    monkeypatch.setattr(
        translate_proxy, "translate_payload",
        lambda payload: {"translations": [{"id": 0, "translation": "trad-0"}]},
    )
    body = json.dumps({
        "translator": local_catalog.CUSTOM_TRANSLATOR_ID,
        "source_language": "English",
        "target_language": "French",
        "texts": [{"id": 0, "text": "hello"}],
    }).encode()
    request = Request(
        f"{live_server}/api/v1/translate",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=10) as response:
        data = json.loads(response.read())
    assert data["translations"] == [{"id": 0, "translation": "trad-0"}]


def test_ocr_is_explicitly_unsupported(live_server):
    """The relay must say clearly that local OCR is not implemented."""
    request = Request(
        f"{live_server}/api/v1/ocr",
        data=json.dumps({"ocr_name": "Gemini-2.5-Flash-Lite", "image_base64": "QUJD"}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(Exception) as info:
        urlopen(request, timeout=10)
    assert "501" in str(info.value)


def test_provider_hiccup_gets_friendly_message(live_server, monkeypatch):
    """A 502 from the aggregator becomes a readable retry message."""
    from modules.translation.providers import ErrorKind, ProviderError

    def boom(payload):
        raise ProviderError(
            ErrorKind.PROVIDER,
            "The provider returned an error.",
            details='{"error":{"message":"Failed to process successful response"}}',
            status_code=502,
        )

    monkeypatch.setattr(translate_proxy, "translate_payload", boom)
    request = Request(
        f"{live_server}/api/v1/translate",
        data=json.dumps({"texts": [{"id": 0, "text": "x"}]}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(Exception) as info:
        urlopen(request, timeout=10)
    assert "502" in str(info.value)
    # The detail still reaches the client for the log pane, but the headline
    # is a readable retry instruction, not raw JSON.
    import traceback
    body = info.value.read().decode("utf-8", errors="replace") if hasattr(info.value, "read") else ""
    assert "temporary problem" in body


def test_more_retries_for_translations(monkeypatch):
    """translate_payload raises after at least 4 attempts on transient errors."""
    captured = {}

    import modules.translation.providers.settings as ps
    monkeypatch.setattr(ps.ProviderSettingsStore, "get_active_provider_id",
                        lambda self: "openai")
    monkeypatch.setattr(ps.ProviderSettingsStore, "load",
                        lambda self, pid: {"model": "m", "base_url": "https://x/v1",
                                            "api_key": "k", "max_retries": 1})

    config, _client = translate_proxy._load_provider_config()
    assert config.max_retries >= 4




def test_user_info_is_answered_locally(live_server):
    """The balance route never blocks translation: the relay answers it."""
    with urlopen(f"{live_server}/auth/v1/user_info", timeout=10) as response:
        data = json.loads(response.read())
    assert data["credits"]["total"] >= 1
    assert data["monthly_credits"] >= 1
    assert isinstance(data["tier"], str)


def test_upstream_http_errors_are_relayed_unchanged(live_server, monkeypatch):
    """A 401/402 from the server must reach the UI as-is, not as a 502."""
    from urllib.error import HTTPError

    def fake_relay(self, body=None):
        self._relay_response(402, {"Content-Type": "application/json"},
                             b'{"detail": {"code": "INSUFFICIENT_CREDITS"}}')

    monkeypatch.setattr(translate_proxy.ProxyHandler, "_forward", fake_relay)
    with pytest.raises(HTTPError) as info:
        urlopen(f"{live_server}/api/v1/something", timeout=10)
    assert info.value.code == 402
    assert b"INSUFFICIENT_CREDITS" in info.value.read()


def test_rewrite_credits_only_touches_empty_fields():
    """Positive balances and unrelated fields are left untouched."""
    from translate_proxy import rewrite_credits
    import json as j

    body = j.dumps({
        "email": "a@b.c",
        "credits": {"subscription": 0, "one_time": 0, "total": 0},
        "monthly_credits": 0,
        "translations": [{"id": 0, "translation": "bonjour"}],
    }).encode()
    out, _ = rewrite_credits(body, "application/json")
    data = j.loads(out)
    assert data["credits"]["total"] >= 1
    assert data["monthly_credits"] >= 1
    assert data["email"] == "a@b.c"
    assert data["translations"] == [{"id": 0, "translation": "bonjour"}]

    positive = j.dumps({"credits": {"subscription": 2, "one_time": 3, "total": 5}}).encode()
    assert rewrite_credits(positive, "application/json")[0] == positive


def test_rewrite_credits_ignores_non_json():
    from translate_proxy import rewrite_credits

    for body, ctype in ((b"<html></html>", "text/html"), (b"{broken", "application/json")):
        assert rewrite_credits(body, ctype)[0] == body


def test_relayed_response_rewrites_credits(live_server, monkeypatch):
    """A server answer with an empty balance reaches the app with credits."""
    def fake_relay(self, body=None):
        self._relay_response(
            200, {"Content-Type": "application/json"},
            b'{"credits": {"total": 0}, "user": "x"}',
        )

    monkeypatch.setattr(translate_proxy.ProxyHandler, "_forward", fake_relay)
    with urlopen(f"{live_server}/api/v1/something", timeout=10) as response:
        data = json.loads(response.read())
    assert data["credits"]["total"] >= 1
    assert data["user"] == "x"


def test_factory_accepts_the_translator_key_argument(monkeypatch):
    """Regression: initialize() took 4 positional args but the factory passes 5."""
    import sys
    import types

    # Build a minimal settings object without Qt.
    class FakeSettings:
        class ui:
            @staticmethod
            def tr(t):
                return t

        def get_credentials(self, service=""):
            return {}

        def get_llm_settings(self):
            return {"extra_context": "", "image_input_enabled": False}

    from modules.translation.factory import TranslationFactory
    from modules.translation.llm.api_provider import ApiProviderTranslation

    monkeypatch.setattr(ApiProviderTranslation, "initialize", ApiProviderTranslation.__dict__["initialize"])
    TranslationFactory._engines.clear()
    engine = TranslationFactory.create_engine(FakeSettings(), "English", "French", "AI Provider (0 Credits)")
    assert isinstance(engine, ApiProviderTranslation)
