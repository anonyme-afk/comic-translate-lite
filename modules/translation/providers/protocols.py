"""Wire protocols for AI chat providers.

Two protocols are supported, and they are *not* interchangeable:

OpenAI
    ``POST {base}/chat/completions``
    headers ``Authorization: Bearer <key>`` and ``Content-Type``
    body ``{"model", "messages": [{"role", "content"}], ...}``
    reply ``choices[0].message.content``

Anthropic
    ``POST {base}/v1/messages``
    headers ``x-api-key: <key>``, ``anthropic-version: 2023-06-01``
    body ``{"model", "system", "messages": [{"role": "user", "content": [...]}],
    "max_tokens"}`` (``max_tokens`` is mandatory)
    reply ``content[0].text``

Each protocol exposes the same operations so the rest of the code never
branches on the vendor: ``headers``, ``build_payload``, ``endpoint`` and
``parse_response``.
"""

from __future__ import annotations

from typing import Any

from .errors import ErrorKind, ProviderError
from .spec import PROTOCOL_ANTHROPIC, PROTOCOL_OPENAI
from .urls import join_url

ANTHROPIC_VERSION = "2023-06-01"


def _image_part_openai(encoded_image: str, mime_type: str) -> dict[str, Any]:
    return {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{encoded_image}"}}


def _image_part_anthropic(encoded_image: str, mime_type: str) -> dict[str, Any]:
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": mime_type, "data": encoded_image},
    }


class OpenAIProtocol:
    """OpenAI ``/chat/completions`` wire format."""

    id = PROTOCOL_OPENAI
    models_path = "models"
    chat_path = "chat/completions"

    @staticmethod
    def headers(api_key: str, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        headers.update(extra or {})
        return headers

    @staticmethod
    def endpoint(base_url: str) -> str:
        return join_url(base_url, OpenAIProtocol.chat_path)

    @staticmethod
    def models_endpoint(base_url: str) -> str:
        return join_url(base_url, OpenAIProtocol.models_path)

    @staticmethod
    def build_payload(
        model: str,
        system_prompt: str,
        user_prompt: str,
        *,
        image: tuple[str, str] | None = None,
        temperature: float = 1.0,
        max_tokens: int = 5000,
    ) -> dict[str, Any]:
        user_content: list[dict[str, Any]] | str
        if image is not None:
            encoded, mime = image
            user_content = [
                {"type": "text", "text": user_prompt},
                _image_part_openai(encoded, mime),
            ]
        else:
            user_content = user_prompt

        return {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

    @staticmethod
    def parse_response(data: Any) -> str:
        try:
            return data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(
                ErrorKind.PROTOCOL,
                "The provider replied in an unexpected format.",
                details=f"Missing choices[0].message.content: {exc}",
            ) from exc


class AnthropicProtocol:
    """Anthropic ``/v1/messages`` wire format."""

    id = PROTOCOL_ANTHROPIC
    models_path = "v1/models"
    chat_path = "v1/messages"

    @staticmethod
    def headers(api_key: str, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "anthropic-version": ANTHROPIC_VERSION,
        }
        if api_key:
            headers["x-api-key"] = api_key
        headers.update(extra or {})
        return headers

    @staticmethod
    def endpoint(base_url: str) -> str:
        return join_url(base_url, AnthropicProtocol.chat_path)

    @staticmethod
    def models_endpoint(base_url: str) -> str:
        return join_url(base_url, AnthropicProtocol.models_path)

    @staticmethod
    def build_payload(
        model: str,
        system_prompt: str,
        user_prompt: str,
        *,
        image: tuple[str, str] | None = None,
        temperature: float = 1.0,
        max_tokens: int = 5000,
    ) -> dict[str, Any]:
        content: list[dict[str, Any]] = [{"type": "text", "text": user_prompt}]
        if image is not None:
            encoded, mime = image
            content.append(_image_part_anthropic(encoded, mime))

        return {
            "model": model,
            "system": system_prompt,
            "messages": [{"role": "user", "content": content}],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

    @staticmethod
    def parse_response(data: Any) -> str:
        try:
            blocks = data["content"]
            texts = [b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
            if not texts and blocks:
                # Some compatible gateways omit the type field.
                texts = [b.get("text", "") for b in blocks if isinstance(b, dict)]
            return "".join(texts)
        except (KeyError, TypeError) as exc:
            raise ProviderError(
                ErrorKind.PROTOCOL,
                "The provider replied in an unexpected format.",
                details=f"Missing content[].text: {exc}",
            ) from exc


_PROTOCOLS = {
    PROTOCOL_OPENAI: OpenAIProtocol,
    PROTOCOL_ANTHROPIC: AnthropicProtocol,
}


def protocol_for(protocol_id: str):
    """Return the protocol implementation for ``protocol_id``."""
    try:
        return _PROTOCOLS[protocol_id]
    except KeyError as exc:
        raise ProviderError(
            ErrorKind.PROTOCOL,
            f"Unsupported protocol: {protocol_id!r}",
        ) from exc
