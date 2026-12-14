"""Tests for the provider HTTP client, using a fake session."""

from __future__ import annotations

import pytest
import requests

from conftest import FakeResponse
from modules.translation.providers import ErrorKind, ProviderClient, ProviderConfig, ProviderError


def make_client(session, **overrides):
    cfg = {
        "provider_id": "openai",
        "api_key": "test-key-123456",
        "model": "test-model",
        "base_url": "https://api.example.com/v1",
    }
    cfg.update(overrides)
    return ProviderClient(ProviderConfig(**cfg), session=session)


def test_openai_success(fake_session_factory):
    session = fake_session_factory([
        FakeResponse(
            200, {"choices": [{"message": {"content": "bonjour"}}]}
        )
    ])
    client = make_client(session)
    assert client.complete("sys", "usr") == "bonjour"
    call = session.calls[0]
    assert call["url"] == "https://api.example.com/v1/chat/completions"
    assert call["headers"]["Authorization"] == "Bearer test-key-123456"


def test_anthropic_success(fake_session_factory):
    session = fake_session_factory([FakeResponse(200, {"content": [{"type": "text", "text": "salut"}]})])
    client = make_client(session, provider_id="anthropic", base_url="https://api.anthropic.com", protocol="anthropic")
    assert client.complete("sys", "usr") == "salut"
    call = session.calls[0]
    assert call["url"] == "https://api.anthropic.com/v1/messages"
    assert call["headers"]["x-api-key"] == "test-key-123456"
    assert "anthropic-version" in call["headers"]
    assert "Authorization" not in call["headers"]


def test_invalid_key_is_reported(fake_session_factory):
    session = fake_session_factory([
        FakeResponse(401, {"error": {"message": "Incorrect API key provided: sk-abc"}})
    ])
    client = make_client(session)
    with pytest.raises(ProviderError) as info:
        client.complete("sys", "usr")
    assert info.value.kind is ErrorKind.INVALID_KEY
    # The key must never leak into the message.
    assert "sk-abc" not in str(info.value)


def test_model_not_found(fake_session_factory):
    session = fake_session_factory([FakeResponse(404, {"error": {"message": "model not found"}})])
    with pytest.raises(ProviderError) as info:
        make_client(session).complete("sys", "usr")
    assert info.value.kind is ErrorKind.MODEL_NOT_FOUND


def test_rate_limit_is_retried_then_succeeds(fake_session_factory):
    session = fake_session_factory([
        FakeResponse(429, {"error": {"message": "slow down"}}, headers={"Retry-After": "0"}),
        FakeResponse(200, {"choices": [{"message": {"content": "ok"}}]}),
    ])
    client = make_client(session, max_retries=2)
    assert client.complete("sys", "usr") == "ok"
    assert len(session.calls) == 2


def test_rate_limit_exhausts_retries(fake_session_factory):
    session = fake_session_factory([FakeResponse(429, {"error": {"message": "slow down"}})] * 3)
    with pytest.raises(ProviderError) as info:
        make_client(session, max_retries=2).complete("sys", "usr")
    assert info.value.kind is ErrorKind.RATE_LIMIT


def test_connection_error(fake_session_factory):
    session = fake_session_factory([requests.exceptions.ConnectionError("boom")] * 2)
    with pytest.raises(ProviderError) as info:
        make_client(session, max_retries=1).complete("sys", "usr")
    assert info.value.kind is ErrorKind.CONNECTION


def test_bad_url_is_rejected_before_request(fake_session_factory):
    session = fake_session_factory([])
    client = make_client(session, base_url="http://127.0.0.1:9000/v1")
    with pytest.raises(ProviderError) as info:
        client.complete("sys", "usr")
    assert info.value.kind is ErrorKind.BAD_URL
    assert session.calls == []


def test_local_url_allowed_when_requested(fake_session_factory):
    session = fake_session_factory([FakeResponse(200, {"choices": [{"message": {"content": "x"}}]})])
    client = make_client(session, base_url="http://127.0.0.1:9000/v1", allow_local=True)
    assert client.complete("sys", "usr") == "x"


def test_missing_model_is_reported(fake_session_factory):
    session = fake_session_factory([])
    with pytest.raises(ProviderError) as info:
        make_client(session, model="").complete("sys", "usr")
    assert info.value.kind is ErrorKind.MISSING_CONFIG


def test_protocol_mismatch_is_reported(fake_session_factory):
    """An Anthropic-style body sent to an OpenAI endpoint fails cleanly."""
    session = fake_session_factory([FakeResponse(200, {"unexpected": True})])
    with pytest.raises(ProviderError) as info:
        make_client(session).complete("sys", "usr")
    assert info.value.kind is ErrorKind.PROTOCOL


def test_test_connection_success(fake_session_factory):
    session = fake_session_factory([
        FakeResponse(200, {"data": [{"id": "test-model"}, {"id": "other"}]}),
        FakeResponse(200, {"choices": [{"message": {"content": "OK"}}]}),
    ])
    result = make_client(session).test_connection()
    assert result.ok, result
    assert result.model_available is True


def test_test_connection_reports_missing_model(fake_session_factory):
    session = fake_session_factory([FakeResponse(200, {"data": [{"id": "other-model"}]})])
    result = make_client(session).test_connection()
    assert not result.ok
    assert result.kind is ErrorKind.MODEL_NOT_FOUND


def test_test_connection_reports_invalid_key(fake_session_factory):
    session = fake_session_factory([FakeResponse(401, {"error": {"message": "bad key"}})])
    result = make_client(session).test_connection()
    assert not result.ok
    assert result.kind is ErrorKind.INVALID_KEY


def test_test_connection_without_model_listing(fake_session_factory):
    """Providers without /models are validated through a real completion."""
    session = fake_session_factory([
        FakeResponse(404, {"error": {"message": "no listing"}}),
        FakeResponse(200, {"choices": [{"message": {"content": "OK"}}]}),
    ])
    result = make_client(session).test_connection()
    assert result.ok, result
    assert result.model_available is None


def test_test_connection_bad_url(fake_session_factory):
    session = fake_session_factory([])
    result = make_client(session, base_url="").test_connection()
    assert not result.ok
    assert result.kind is ErrorKind.MISSING_CONFIG
