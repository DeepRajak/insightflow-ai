"""Stop user-supplied hosts from pointing at our own network."""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from typing import Any
from urllib.parse import urlsplit

import httpcore
import httpx

from app.config import settings

_LOOKUP_SECONDS = 10
_MOST_ADDRESSES = 4  # tried one after the other when a host has several
_NAT64 = ipaddress.ip_network("64:ff9b::/96")  # carries an IPv4 address in its last 32 bits
# All public IPv6 addresses are in here. What is outside can still lead inside a network and does not count
# as private for Python: fec0::/10, the local range of old, and ::10.0.0.1, which is 10.0.0.1 in other words.
_PUBLIC_V6 = ipaddress.ip_network("2000::/3")


class BlockedHost(ValueError):
    """The address is private, local or reserved."""


async def public_addresses(host: str, port: int = 443) -> list[str]:
    """The addresses behind `host`, or BlockedHost unless every one of them is public.

    Without this, a "REST API" source could read cloud metadata endpoints or internal services
    from the server. Connect to an address from this list, not to the name: a second lookup of
    the name may give a different answer from the one that was checked. The list is empty when
    ALLOW_PRIVATE_HOSTS turns the check off, which means "use the name".
    """
    if settings.ALLOW_PRIVATE_HOSTS:
        return []
    try:
        async with asyncio.timeout(_LOOKUP_SECONDS):
            infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:  # a TimeoutError is an OSError
        raise BlockedHost(f"Could not find the host {host!r}.") from exc
    found = list(dict.fromkeys(str(info[4][0]) for info in infos))
    if not found or not all(_is_public(address) for address in found):
        raise BlockedHost(f"{host!r} points to a private address, which is not allowed.")
    return found[:_MOST_ADDRESSES]


def _is_public(text: str) -> bool:
    address: Any = ipaddress.ip_address(text.split("%")[0])
    if address.version == 6:
        address = address.ipv4_mapped or address
        if address.version == 6 and address in _NAT64:
            address = ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
        if address.version == 6 and address not in _PUBLIC_V6:
            return False
    return address.is_global and not address.is_multicast


async def ensure_public_host(host: str, port: int = 443) -> None:
    """Raise BlockedHost unless every address behind `host` is public."""
    await public_addresses(host, port)


async def ensure_public_url(url: str) -> None:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise BlockedHost("That is not a complete web address.") from exc
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise BlockedHost("Only http and https addresses are allowed.")
    await ensure_public_host(parts.hostname, port or (443 if parts.scheme == "https" else 80))


class _CheckedBackend(httpcore.AnyIOBackend):
    """Looks a name up once, checks the answer, and connects to exactly that address."""

    async def connect_tcp(self, host: str, port: int, *args: Any, **kwargs: Any) -> httpcore.AsyncNetworkStream:
        addresses = await public_addresses(host, port) or [host]
        for address in addresses[:-1]:
            try:
                return await super().connect_tcp(address, port, *args, **kwargs)
            except (httpcore.ConnectError, httpcore.ConnectTimeout):
                continue
        return await super().connect_tcp(addresses[-1], port, *args, **kwargs)


class _CheckedTransport(httpx.AsyncHTTPTransport):
    # httpx has no setting for the network layer, so this builds the pool that its own __init__ would.
    # The certificate is still checked against the name in the URL: that happens after connect_tcp.
    def __init__(self) -> None:
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=httpx.create_ssl_context(trust_env=False), network_backend=_CheckedBackend(),
        )


def public_client(timeout: float | httpx.Timeout = 10) -> httpx.AsyncClient:
    """An HTTP client that reaches public addresses only. Raises BlockedHost for any other.

    It does not follow redirects, and ignores proxy settings, which would connect on their own.
    """
    return httpx.AsyncClient(
        transport=_CheckedTransport(), timeout=timeout, follow_redirects=False, trust_env=False,
    )
