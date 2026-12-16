"""LLM translation engine backed by the configurable AI provider.

This replaces the per-vendor engines for everything that is not the account
web API: it talks to OpenAI, Anthropic, or any compatible endpoint using the
protocol selected in the settings.

Long requests are split into chunks of text blocks so a 100-block page does
not become one giant prompt (which often hits provider limits). Each chunk is
translated independently, and a failed chunk is retried by the client before
being reported with a readable message.
"""

from __future__ import annotations

import base64
import logging
from typing import Any

import numpy as np

from ..base import LLMTranslation
from ...utils.textblock import TextBlock
from ...utils.translator_utils import get_raw_text, set_texts_from_json

logger = logging.getLogger(__name__)

DEFAULT_MAX_BLOCKS = 30


class ApiProviderTranslation(LLMTranslation):
    """Translate text blocks through the configured AI provider."""

    def __init__(self) -> None:
        self.source_lang: str | None = None
        self.target_lang: str | None = None
        self.client = None
        self.img_as_llm_input = False
        self.temperature = 1.0
        self.max_tokens = 5000
        self.max_blocks = DEFAULT_MAX_BLOCKS
        self.provider_id = ""

    # -- setup -------------------------------------------------------------
    def initialize(
        self, settings: Any, source_lang: str, target_lang: str,
        translator_key: str = "", **kwargs,
    ) -> None:
        # The factory passes the translator key as the 4th positional argument
        # (same contract as the other LLM engines); it is not needed here
        # because the provider is read from the AI Providers settings.
        from modules.translation.providers import ProviderClient
        from modules.translation.providers.settings import ProviderSettingsStore

        llm_settings = settings.get_llm_settings() if hasattr(settings, "get_llm_settings") else {}
        self.source_lang = source_lang
        self.target_lang = target_lang
        self.img_as_llm_input = bool(llm_settings.get("image_input_enabled", False))
        self.temperature = 1.0
        self.max_tokens = 5000

        store = ProviderSettingsStore()
        config = store.build_client_config()
        self.provider_id = config.provider_id
        self.max_blocks = int(store.load(config.provider_id).get("max_blocks_per_request") or DEFAULT_MAX_BLOCKS)
        self.client = ProviderClient(config)
        logger.info(
            "AI provider translation ready: provider=%s model=%s protocol=%s",
            config.provider_id,
            config.model,
            config.resolved_protocol(),
        )

    # -- translation -------------------------------------------------------
    def translate(self, blk_list: list[TextBlock], image: np.ndarray, extra_context: str) -> list[TextBlock]:
        if self.client is None:
            self.initialize(None, self.source_lang or "", self.target_lang or "")

        system_prompt = self.get_system_prompt(self.source_lang, self.target_lang)
        image_part = None
        if self.img_as_llm_input and image is not None:
            image_part = encode_image(image)

        for chunk in self._chunks(blk_list):
            raw_text = get_raw_text(chunk)
            user_prompt = (
                f"{extra_context}\nMake the translation sound as natural as possible.\n"
                f"Translate this:\n{raw_text}"
            )
            answer = self.client.complete(
                system_prompt,
                user_prompt,
                image=image_part,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
            )
            self._apply_answer(chunk, answer)

        return blk_list

    def _chunks(self, blk_list: list[TextBlock]) -> list[list[TextBlock]]:
        size = max(1, self.max_blocks)
        return [blk_list[i:i + size] for i in range(0, len(blk_list), size)]

    @staticmethod
    def _apply_answer(chunk: list[TextBlock], answer: str) -> None:
        """Apply a JSON answer; keep the source text when parsing fails."""
        try:
            set_texts_from_json(chunk, answer)
        except (ValueError, TypeError) as exc:
            logger.warning("Could not parse the model answer as JSON: %s", exc)

        # set_texts_from_json only sets present keys; fill the gaps so a
        # partially translated answer never leaves a block empty.
        for blk in chunk:
            if not (blk.translation or "").strip():
                logger.debug("No translation returned for a block, keeping the source text.")
                blk.translation = blk.text or ""


def encode_image(image: np.ndarray, ext: str = ".jpg") -> tuple[str, str]:
    """Encode a numpy image as base64 plus MIME type."""
    import imkit as imk

    buffer = imk.encode_image(image, ext.lstrip("."))
    mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
    return base64.b64encode(buffer).decode("utf-8"), mime.get(ext.lstrip("."), "image/jpeg")
