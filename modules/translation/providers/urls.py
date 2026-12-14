"""URL validation for user-supplied API endpoints.

A custom base URL is a powerful feature *and* an obvious way to make the app
talk to something it should not reach. This module implements a conservative
default policy:

* only ``http``/``https`` schemes;
* no embedded credentials;
* no loopback / link-local / private / reserved address, unless the user
  explicitly opts into "local network" endpoints (useful for a self-hosted
  gateway or a local model server).

The hostname is resolved before use, so a hostname pointing at ``127.0.0.1``
is rejected just like a literal ``127.0.0.1``.
"""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit

ALLOWED_SCHEMES = ("http", "https")


@dataclass(frozen=True)
class UrlCheck:
    """Result of :func:`check_api_url`."""

    ok: bool
    reason: str = ""
    url: str = ""

    def __bool__(self) -> bool:  # pragma: no cover - convenience
        return self.ok


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """True for addresses that must not be reachable by default."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def check_api_url(url: str, *, allow_local: bool = False) -> UrlCheck:
    """Validate a user-supplied API base URL.

    Args:
        url: The URL typed by the user.
        allow_local: When True, private/loopback addresses are accepted.

    Returns:
        A :class:`UrlCheck`; ``ok`` is False with a readable ``reason`` when
        the URL must not be used.
    """
    raw = (url or "").strip()
    if not raw:
        return UrlCheck(False, "The API URL is required.")

    parts = urlsplit(raw)
    if parts.scheme.lower() not in ALLOWED_SCHEMES:
        return UrlCheck(False, "The API URL must start with http:// or https://")
    if not parts.hostname:
        return UrlCheck(False, "The API URL has no host name.")
    if parts.username or parts.password:
        return UrlCheck(False, "The API URL must not embed a username or password.")

    try:
        port = parts.port
    except ValueError:
        return UrlCheck(False, "The API URL has an invalid port.")

    host = parts.hostname
    addresses: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []

    # Literal IP first: no DNS needed.
    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            infos = socket.getaddrinfo(
                host, port or (443 if parts.scheme == "https" else 80),
                proto=socket.IPPROTO_TCP,
            )
        except (OSError, UnicodeError):
            # Unresolvable now; the request will report the real problem.
            return UrlCheck(True, "", raw)
        for info in infos:
            try:
                addresses.append(ipaddress.ip_address(info[4][0]))
            except ValueError:
                continue

    if addresses and not allow_local:
        blocked = [str(ip) for ip in addresses if _is_blocked_ip(ip)]
        if blocked:
            return UrlCheck(
                False,
                "This URL points to a local or private address. "
                "Enable 'Allow local endpoints' only if you trust that server.",
            )

    return UrlCheck(True, "", raw)


def join_url(base: str, path: str) -> str:
    """Join a base URL and an API path without duplicating slashes.

    ``join_url("https://api.openai.com/v1", "chat/completions")`` returns
    ``https://api.openai.com/v1/chat/completions``.
    """
    if not base:
        return path
    return f"{base.rstrip('/')}/{path.lstrip('/')}"
