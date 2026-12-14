"""Helpers to keep secrets out of logs and error messages."""

from __future__ import annotations

import re

REDACTED = "***"

# Header-style secrets: Authorization: Bearer sk-...
_BEARER_RE = re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._\-]{6,}")
# Common key prefixes (OpenAI, Anthropic, generic). Short fragments such as
# "sk-abc" are masked too: a truncated key is still a leak.
_KEY_RE = re.compile(r"\b(?:sk|ak|pk)(?:-[A-Za-z0-9._\-]+)?")
# key=value / "api_key": "value" in JSON or query strings.
_KV_RE = re.compile(
    r"(?i)\b((?:api[_-]?key|x-api-key|key|authorization|token|secret)[\"']?\s*[:=]\s*[\"']?)"
    r"([^\"'\s,&}]{6,})"
)


def redact(text: object, extra_secrets: list[str] | None = None) -> str:
    """Return ``text`` with anything resembling a secret replaced.

    Args:
        text: Value to clean (converted with ``str``).
        extra_secrets: Known secret values (the configured key) to mask even
            when they do not match a known pattern.
    """
    if text is None:
        return ""
    result = str(text)
    for secret in extra_secrets or []:
        if secret and len(secret) >= 4:
            result = result.replace(secret, REDACTED)
    result = _BEARER_RE.sub(lambda m: f"{m.group(1)} {REDACTED}", result)
    result = _KEY_RE.sub(REDACTED, result)
    result = _KV_RE.sub(lambda m: f"{m.group(1)}{REDACTED}", result)
    # Finally mask any prefix of a known secret that survived the patterns
    # (providers often echo a truncated key such as "sk-abc...wxyz").
    for secret in extra_secrets or []:
        if not secret or len(secret) < 8:
            continue
        for length in range(8, len(secret) + 1, 4):
            fragment = secret[:length]
            if fragment in result:
                result = result.replace(fragment, REDACTED)
    return result
