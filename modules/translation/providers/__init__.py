"""Extensible AI provider layer (OpenAI / Anthropic protocols).

Public surface::

    from modules.translation.providers import (
        ProviderConfig, ProviderClient, ProviderError, ErrorKind,
        register_provider, ProviderSpec, list_providers,
    )
"""

from .errors import ErrorKind, ProviderError, ProviderTestResult
from .client import ProviderClient, ProviderConfig
from .spec import (
    PROTOCOL_ANTHROPIC,
    PROTOCOL_OPENAI,
    ProviderSpec,
    SUPPORTED_PROTOCOLS,
    get_provider,
    list_providers,
    providers_for_protocol,
    register_provider,
    require_provider,
)
from .redact import redact
from .urls import check_api_url, join_url

__all__ = [
    "ErrorKind",
    "ProviderError",
    "ProviderTestResult",
    "ProviderClient",
    "ProviderConfig",
    "ProviderSpec",
    "PROTOCOL_ANTHROPIC",
    "PROTOCOL_OPENAI",
    "SUPPORTED_PROTOCOLS",
    "get_provider",
    "list_providers",
    "providers_for_protocol",
    "register_provider",
    "require_provider",
    "redact",
    "check_api_url",
    "join_url",
]
