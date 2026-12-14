"""Persistence for AI provider configuration.

Non-secret values (provider id, model, base URL, protocol, options) live in
``QSettings``. API keys live in the OS credential store through
:mod:`modules.translation.providers.credentials`, never in ``QSettings``.

The store accepts any ``QSettings``-like object so it can be unit-tested
without Qt installed.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from . import credentials
from .spec import get_provider, require_provider

logger = logging.getLogger(__name__)

GROUP = "ai_providers"
ACTIVE_KEY = "active_provider"


def _qsettings() -> Any:
    """Return the application QSettings (imported lazily so tests skip Qt)."""
    from PySide6.QtCore import QSettings

    return QSettings("ComicLabs", "ComicTranslate")


class ProviderSettingsStore:
    """Read/write provider configuration.

    Args:
        settings: Optional ``QSettings``-like object (must provide
            ``value``/``setValue``/``remove``/``beginGroup``/``endGroup``).
        key_store: Optional key storage module (defaults to
            :mod:`...credentials`) so tests can inject a fake.
    """

    def __init__(self, settings: Any = None, key_store: Any = None) -> None:
        self._settings = settings
        self._keys = key_store or credentials

    @property
    def settings(self) -> Any:
        if self._settings is None:
            self._settings = _qsettings()
        return self._settings

    # -- provider list -----------------------------------------------------
    def get_active_provider_id(self) -> str:
        self.settings.beginGroup(GROUP)
        value = self.settings.value(ACTIVE_KEY, "openai", type=str)
        self.settings.endGroup()
        return value or "openai"

    def set_active_provider_id(self, provider_id: str) -> None:
        require_provider(provider_id)
        self.settings.beginGroup(GROUP)
        self.settings.setValue(ACTIVE_KEY, provider_id)
        self.settings.endGroup()

    # -- per-provider configuration ---------------------------------------
    def load(self, provider_id: str) -> dict[str, Any]:
        """Return the stored configuration for ``provider_id``.

        Missing values fall back to the provider defaults.
        """
        spec = get_provider(provider_id)
        defaults = {
            "provider_id": provider_id,
            "model": spec.default_model if spec else "",
            "base_url": spec.default_base_url if spec else "",
            "protocol": spec.protocol if spec else "openai",
            "allow_local": False,
            "max_blocks_per_request": 30,
            "image_input": True,
            "max_retries": 3,
            "timeout": 120,
        }
        raw = self.settings.value(self._key(provider_id), "", type=str)
        if raw:
            try:
                stored = json.loads(raw)
                if isinstance(stored, dict):
                    defaults.update({k: v for k, v in stored.items() if v is not None})
            except ValueError:
                logger.warning("Ignoring invalid AI provider configuration for %s", provider_id)
        defaults["provider_id"] = provider_id
        defaults["api_key"] = self.get_key(provider_id)
        return defaults

    def save(self, provider_id: str, config: dict[str, Any]) -> None:
        """Persist the non-secret part of ``config``."""
        require_provider(provider_id)
        stored = {
            key: config[key]
            for key in (
                "model",
                "base_url",
                "protocol",
                "allow_local",
                "max_blocks_per_request",
                "image_input",
                "max_retries",
                "timeout",
            )
            if key in config
        }
        self.settings.setValue(self._key(provider_id), json.dumps(stored))

    def _key(self, provider_id: str) -> str:
        return f"{GROUP}/{provider_id}"

    # -- secrets -----------------------------------------------------------
    def get_key(self, provider_id: str) -> str:
        return self._keys.get_key(provider_id)

    def set_key(self, provider_id: str, api_key: str):
        return self._keys.set_key(provider_id, api_key)

    def delete_key(self, provider_id: str):
        return self._keys.delete_key(provider_id)

    def storage_info(self):
        return self._keys.storage_info()

    # -- engine helper -----------------------------------------------------
    def build_client_config(self, provider_id: str | None = None, **overrides: Any):
        """Build a :class:`ProviderConfig` from the stored settings."""
        from .client import ProviderConfig

        pid = provider_id or self.get_active_provider_id()
        stored = self.load(pid)
        merged = {
            "provider_id": pid,
            "api_key": stored.get("api_key", ""),
            "model": stored.get("model", ""),
            "base_url": stored.get("base_url", ""),
            "protocol": stored.get("protocol", ""),
            "allow_local": bool(stored.get("allow_local", False)),
            "max_retries": int(stored.get("max_retries", 3) or 0),
            "timeout": (10, int(stored.get("timeout", 120) or 120)),
        }
        merged.update(overrides)
        return ProviderConfig(**merged)
