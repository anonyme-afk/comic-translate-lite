"""Secure storage for AI provider API keys.

Keys go to the operating system credential store through ``keyring``:

* Windows: Credential Manager;
* macOS: Keychain;
* Linux: Secret Service (GNOME Keyring / KWallet).

If no backend is available the module falls back to a local JSON file in the
user data directory, created with owner-only permissions, and reports that
fact so the UI can warn the user. Keys are never written to the project
settings, the source tree or the logs.
"""

from __future__ import annotations

import json
import logging
import os
import stat
from dataclasses import dataclass

logger = logging.getLogger(__name__)

SERVICE_NAME = "ComicTranslate"
KEY_PREFIX = "ai-provider"


@dataclass(frozen=True)
class StorageInfo:
    """Where keys currently live."""

    backend: str
    secure: bool


def _account(provider_id: str) -> str:
    return f"{KEY_PREFIX}:{provider_id}"


def _fallback_path() -> str:
    from modules.utils.paths import get_user_data_dir

    return os.path.join(get_user_data_dir(), "ai_provider_keys.json")


def _read_fallback() -> dict[str, str]:
    path = _fallback_path()
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_fallback(data: dict[str, str]) -> None:
    path = _fallback_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
    try:
        os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
    os.replace(tmp, path)


def _keyring():
    """Return the keyring module, or None when unavailable."""
    try:
        import keyring
        from keyring.backends import fail

        backend = keyring.get_keyring()
        if isinstance(backend, fail.Keyring):
            return None
        return keyring
    except Exception:  # pragma: no cover - depends on the host
        return None


def storage_info() -> StorageInfo:
    """Describe the active backend."""
    kr = _keyring()
    if kr is not None:
        try:
            name = kr.get_keyring().__class__.__name__
        except Exception:  # pragma: no cover
            name = "system keyring"
        return StorageInfo(f"System credential store ({name})", True)
    return StorageInfo("Local file (less secure)", False)


def get_key(provider_id: str) -> str:
    """Return the stored key for ``provider_id`` (empty when unset)."""
    kr = _keyring()
    if kr is not None:
        try:
            value = kr.get_password(SERVICE_NAME, _account(provider_id))
            if value:
                return value
        except Exception as exc:  # pragma: no cover - host dependent
            logger.warning("Could not read key from the credential store: %s", type(exc).__name__)
    return _read_fallback().get(provider_id, "")


def set_key(provider_id: str, api_key: str) -> StorageInfo:
    """Store (or clear, when empty) the key for ``provider_id``."""
    api_key = (api_key or "").strip()
    kr = _keyring()
    if api_key and kr is not None:
        try:
            kr.set_password(SERVICE_NAME, _account(provider_id), api_key)
            # Remove a stale fallback copy so there is a single source of truth.
            fallback = _read_fallback()
            if fallback.pop(provider_id, None) is not None:
                _write_fallback(fallback)
            return storage_info()
        except Exception as exc:  # pragma: no cover - host dependent
            logger.warning("Could not save key to the credential store: %s", type(exc).__name__)

    fallback = _read_fallback()
    if api_key:
        fallback[provider_id] = api_key
    else:
        fallback.pop(provider_id, None)
    _write_fallback(fallback)

    if kr is not None and not api_key:
        try:
            kr.delete_password(SERVICE_NAME, _account(provider_id))
        except Exception:
            pass
    return storage_info()


def delete_key(provider_id: str) -> StorageInfo:
    """Remove the key for ``provider_id`` from every backend."""
    return set_key(provider_id, "")


def mask_key(api_key: str) -> str:
    """Return a display-safe hint such as ``sk-a…cd12``."""
    if not api_key:
        return ""
    if len(api_key) <= 8:
        return "•" * len(api_key)
    return f"{api_key[:4]}…{api_key[-4:]}"
