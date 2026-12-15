"""Serve a local client-catalog to Comic Translate through the relay.

The application validates every translator choice against its
``client-catalog`` (``GET {api}/api/v1/client-catalog``). When the relay is
active, we answer this route ourselves with the user's custom model, so the
model configured in the AI panel appears in the app's Translator dropdown and
is accepted when a translation runs.

The answer must satisfy the app's validation (verified in the minified UI):

- ``schema_version`` = 1
- ``translator_aliases`` / ``ocr_aliases`` : objects
- ``translators`` : [{id, label, credits: number}, ...]
- ``ocr_models`` : [{id, label, credits: number}, ...]
- ``target_languages`` : [{value, label, code, rendering?}, ...]
- ``image_context_credits`` : number
- ``limits`` : {extra_context_chars: number}
- ``default_translator`` : id present in ``translators``
"""

from __future__ import annotations

import json
import logging

logger = logging.getLogger(__name__)

TARGET_LANGUAGES = [
    {"value": "English", "label": "English", "code": "en",
     "rendering": {"direction": "ltr", "no_space": False, "vertical": False}},
    {"value": "Korean", "label": "한국어", "code": "ko",
     "rendering": {"direction": "ltr", "no_space": False, "vertical": False}},
    {"value": "Japanese", "label": "日本語", "code": "ja",
     "rendering": {"direction": "ltr", "no_space": True, "vertical": True}},
    {"value": "French", "label": "Français", "code": "fr",
     "rendering": {"direction": "ltr", "no_space": False, "vertical": False}},
    {"value": "Simplified Chinese", "label": "简体中文", "code": "zh-CN",
     "rendering": {"direction": "ltr", "no_space": True, "vertical": True}},
    {"value": "Traditional Chinese", "label": "繁體中文", "code": "zh-TW",
     "rendering": {"direction": "ltr", "no_space": True, "vertical": True}},
    {"value": "Russian", "label": "Русский", "code": "ru",
     "rendering": {"direction": "ltr", "no_space": False, "vertical": False}},
    {"value": "German", "label": "Deutsch", "code": "de",
     "rendering": {"direction": "ltr", "no_space": False, "vertical": False}},
    {"value": "Dutch", "label": "Nederlands", "code": "nl",
     "rendering": {"direction": "ltr", "no_space": False, "vertical": False}},
    {"value": "Spanish", "label": "Español", "code": "es",
     "rendering": {"direction": "ltr", "no_space": False, "vertical": False}},
    {"value": "Italian", "label": "Italiano", "code": "it",
     "rendering": {"direction": "ltr", "no_space": False, "vertical": False}},
    {"value": "Portuguese", "label": "Português", "code": "pt",
     "rendering": {"direction": "ltr", "no_space": False, "vertical": False}},
]

# The original catalog spreads OCR across tiers; the relay only replaces the
# translation step, so OCR stays with the app's local engines.
OCR_MODELS = [
    {"id": "Default", "label": "Default", "credits": 0},
]

CUSTOM_TRANSLATOR_ID = "AI-Provider"


def _model_label(model: str) -> str:
    return model or "custom model"


def build_catalog(model: str = "", credits: int = 0) -> dict:
    """Return a catalog listing the user's model as the only translator.

    ``expires_at`` is deliberately in the past: the application caches the
    catalog until that date, and a long-lived cache would keep the original
    model list on screen after the relay was installed.
    """
    label = _model_label(model)
    return {
        "schema_version": 1,
        "limits": {"extra_context_chars": 1000},
        "default_translator": CUSTOM_TRANSLATOR_ID,
        "expires_at": "2000-01-01T00:00:00+00:00",
        "translator_aliases": {},
        "ocr_aliases": {},
        "translators": [
            {"id": CUSTOM_TRANSLATOR_ID, "label": f"{label} (local)", "credits": credits},
        ],
        "ocr_models": OCR_MODELS,
        "target_languages": TARGET_LANGUAGES,
        "image_context_credits": 0,
    }


def catalog_from_store() -> dict:
    """Build the catalog from the provider currently configured."""
    from modules.translation.providers.settings import ProviderSettingsStore

    store = ProviderSettingsStore()
    provider_id = store.get_active_provider_id()
    cfg = store.load(provider_id)
    return build_catalog(cfg.get("model", ""))


def handle_catalog_request() -> tuple[int, bytes]:
    """Return (status, json bytes) for GET /api/v1/client-catalog."""
    try:
        catalog = catalog_from_store()
    except Exception as exc:  # pragma: no cover - defensive
        logger.exception("Could not build the local catalog")
        catalog = build_catalog("")
    return 200, json.dumps(catalog, ensure_ascii=False).encode("utf-8")
