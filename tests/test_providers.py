"""Tests for provider registry, protocols and URL validation."""

from __future__ import annotations

import pytest

from modules.translation.providers import (
    PROTOCOL_ANTHROPIC,
    PROTOCOL_OPENAI,
    ProviderSpec,
    check_api_url,
    get_provider,
    join_url,
    list_providers,
    providers_for_protocol,
    redact,
    register_provider,
)
from modules.translation.providers.protocols import protocol_for


def test_builtin_providers_are_registered():
    ids = [spec.id for spec in list_providers()]
    assert "openai" in ids
    assert "anthropic" in ids
    assert "openai_compatible" in ids
    assert "anthropic_compatible" in ids


def test_providers_are_grouped_by_protocol():
    openai_ids = {spec.id for spec in providers_for_protocol(PROTOCOL_OPENAI)}
    anthropic_ids = {spec.id for spec in providers_for_protocol(PROTOCOL_ANTHROPIC)}
    assert "openai" in openai_ids
    assert "anthropic" in anthropic_ids
    assert openai_ids.isdisjoint(anthropic_ids)


def test_custom_provider_can_be_added():
    spec = register_provider(
        ProviderSpec(
            id="test-provider",
            label="Test",
            protocol=PROTOCOL_OPENAI,
            default_base_url="https://example.invalid/v1",
        ),
        replace=True,
    )
    assert get_provider("test-provider") is spec


def test_unknown_protocol_is_rejected():
    with pytest.raises(ValueError):
        ProviderSpec(id="x", label="X", protocol="ftp", default_base_url="")


def test_openai_payload_shape():
    payload = protocol_for(PROTOCOL_OPENAI).build_payload("m", "sys", "usr", max_tokens=10)
    assert payload["model"] == "m"
    assert payload["messages"][0] == {"role": "system", "content": "sys"}
    assert payload["messages"][1]["content"] == "usr"
    assert payload["max_tokens"] == 10


def test_anthropic_payload_shape():
    payload = protocol_for(PROTOCOL_ANTHROPIC).build_payload("m", "sys", "usr", max_tokens=10)
    assert payload["system"] == "sys"
    assert payload["messages"][0]["content"] == [{"type": "text", "text": "usr"}]
    assert "max_tokens" in payload


def test_anthropic_headers_use_x_api_key():
    headers = protocol_for(PROTOCOL_ANTHROPIC).headers("secret")
    assert headers["x-api-key"] == "secret"
    assert headers["anthropic-version"]
    assert "Authorization" not in headers


def test_openai_headers_use_bearer():
    headers = protocol_for(PROTOCOL_OPENAI).headers("secret")
    assert headers["Authorization"] == "Bearer secret"
    assert "x-api-key" not in headers


def test_endpoints():
    assert protocol_for(PROTOCOL_OPENAI).endpoint("https://api.openai.com/v1") == (
        "https://api.openai.com/v1/chat/completions"
    )
    assert protocol_for(PROTOCOL_ANTHROPIC).endpoint("https://api.anthropic.com") == (
        "https://api.anthropic.com/v1/messages"
    )


def test_join_url_handles_slashes():
    assert join_url("https://x/v1/", "/chat") == "https://x/v1/chat"
    assert join_url("", "chat") == "chat"


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8080/v1",
        "http://localhost:1234/v1",
        "http://10.0.0.5/v1",
        "http://192.168.1.10/v1",
        "http://169.254.1.1/v1",
    ],
)
def test_private_urls_are_blocked_by_default(url):
    assert not check_api_url(url).ok


@pytest.mark.parametrize("url", ["http://127.0.0.1:8080/v1", "http://192.168.1.10/v1"])
def test_private_urls_allowed_on_request(url):
    assert check_api_url(url, allow_local=True).ok


@pytest.mark.parametrize(
    "url,reason_fragment",
    [
        ("", "required"),
        ("ftp://example.com", "http"),
        ("not-a-url", "http"),
        ("https://user:pass@example.com/v1", "username"),
    ],
)
def test_invalid_urls_are_rejected(url, reason_fragment):
    result = check_api_url(url)
    assert not result.ok
    assert reason_fragment in result.reason.lower()


def test_public_url_is_accepted():
    assert check_api_url("https://api.openai.com/v1").ok


def test_redact_hides_secrets():
    text = "Authorization: Bearer sk-abcdef1234567890 key=supersecret123"
    cleaned = redact(text)
    assert "sk-abcdef1234567890" not in cleaned
    assert "supersecret123" not in cleaned


def test_redact_hides_known_secret():
    assert "my-api-key-value" not in redact("failed with my-api-key-value", ["my-api-key-value"])
