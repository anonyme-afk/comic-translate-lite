"""Provider descriptions and the extensible provider registry.

Adding a provider is a three-line change::

    from .spec import ProviderSpec, register_provider

    register_provider(ProviderSpec(
        id="mistral",
        label="Mistral",
        protocol="openai",
        default_base_url="https://api.mistral.ai/v1",
    ))

Any OpenAI- or Anthropic-compatible endpoint can also be used without a new
entry by choosing the matching ``*_compatible`` provider and typing a custom
base URL.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

# Protocol identifiers. They describe the wire format, not the vendor.
PROTOCOL_OPENAI = "openai"
PROTOCOL_ANTHROPIC = "anthropic"

SUPPORTED_PROTOCOLS = (PROTOCOL_OPENAI, PROTOCOL_ANTHROPIC)


@dataclass(frozen=True)
class ProviderSpec:
    """Static description of one AI provider.

    Args:
        id: Stable identifier stored in settings (never translated).
        label: English display name (wrapped in ``tr()`` by the UI).
        protocol: Wire protocol, ``openai`` or ``anthropic``.
        default_base_url: Pre-filled API base URL, always editable.
        requires_key: Whether an API key is mandatory.
        default_model: Optional suggested model id (the user can type any).
        docs_url: Optional documentation link.
        model_listing: Whether the provider exposes a ``GET /models`` route.
        extra_headers: Static headers required by the protocol.
    """

    id: str
    label: str
    protocol: str
    default_base_url: str
    requires_key: bool = True
    default_model: str = ""
    docs_url: str = ""
    model_listing: bool = True
    extra_headers: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.protocol not in SUPPORTED_PROTOCOLS:
            raise ValueError(f"Unsupported protocol: {self.protocol!r}")


_REGISTRY: dict[str, ProviderSpec] = {}


def register_provider(spec: ProviderSpec, *, replace: bool = False) -> ProviderSpec:
    """Register ``spec`` and return it.

    Raises:
        ValueError: If the id is already registered and ``replace`` is False.
    """
    if spec.id in _REGISTRY and not replace:
        raise ValueError(f"Provider already registered: {spec.id!r}")
    _REGISTRY[spec.id] = spec
    return spec


def get_provider(provider_id: str) -> ProviderSpec | None:
    """Return the provider with ``provider_id`` or None."""
    return _REGISTRY.get(provider_id)


def require_provider(provider_id: str) -> ProviderSpec:
    """Return the provider or raise a readable error."""
    spec = _REGISTRY.get(provider_id)
    if spec is None:
        known = ", ".join(sorted(_REGISTRY)) or "<none>"
        raise KeyError(f"Unknown AI provider {provider_id!r}. Known providers: {known}")
    return spec


def list_providers() -> list[ProviderSpec]:
    """Return every registered provider, in registration order."""
    return list(_REGISTRY.values())


def providers_for_protocol(protocol: str) -> Iterable[ProviderSpec]:
    """Yield providers speaking ``protocol``."""
    for spec in _REGISTRY.values():
        if spec.protocol == protocol:
            yield spec


def _register_builtin_providers() -> None:
    """Populate the registry with the providers shipped with the app."""
    register_provider(ProviderSpec(
        id="openai",
        label="OpenAI",
        protocol=PROTOCOL_OPENAI,
        default_base_url="https://api.openai.com/v1",
        default_model="gpt-4.1-mini",
        docs_url="https://platform.openai.com/docs/api-reference",
    ))
    register_provider(ProviderSpec(
        id="anthropic",
        label="Anthropic",
        protocol=PROTOCOL_ANTHROPIC,
        default_base_url="https://api.anthropic.com",
        default_model="claude-sonnet-4-6",
        docs_url="https://docs.anthropic.com/en/api/messages",
        extra_headers={"anthropic-version": "2023-06-01"},
    ))
    register_provider(ProviderSpec(
        id="openai_compatible",
        label="OpenAI-compatible",
        protocol=PROTOCOL_OPENAI,
        default_base_url="",
        default_model="",
        docs_url="",
    ))
    register_provider(ProviderSpec(
        id="anthropic_compatible",
        label="Anthropic-compatible",
        protocol=PROTOCOL_ANTHROPIC,
        default_base_url="",
        default_model="",
        docs_url="",
        extra_headers={"anthropic-version": "2023-06-01"},
    ))


_register_builtin_providers()
