"""SSRF protection.

Every hostname is resolved and ALL resulting addresses must be globally routable.
Redirects are followed MANUALLY and each hop is re-validated. Note: external tools
(yt-dlp, aria2) follow redirects on their own; the router `bots` zone default-deny
(RFC1918 rejected) is the network-level backstop for those.
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

ALLOWED_SCHEMES = {"http", "https"}
_BAD_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".lab", ".home", ".corp", ".intranet")


class SSRFError(Exception):
    pass


def ip_is_blocked(addr: str) -> bool:
    """True for anything that is not a plain global unicast address."""
    ip = ipaddress.ip_address(addr.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        elif ip.sixtofour is not None:
            ip = ip.sixtofour
    # is_global is False for private, loopback, link-local, CGNAT (100.64/10),
    # documentation, reserved, unspecified and multicast space.
    return (not ip.is_global) or ip.is_multicast


async def resolve_checked(host: str, port: int | None = None) -> list[str]:
    """Resolve `host`; raise SSRFError unless every address is allowed."""
    if not host:
        raise SSRFError("empty host")
    h = host.strip("[]").lower().rstrip(".")
    if h == "localhost" or h.endswith(_BAD_SUFFIXES):
        raise SSRFError(f"blocked host name: {h}")
    try:
        ipaddress.ip_address(h)
        addrs = [h]
    except ValueError:
        loop = asyncio.get_running_loop()
        try:
            infos = await loop.getaddrinfo(h, port or 443, type=socket.SOCK_STREAM)
        except socket.gaierror as e:
            raise SSRFError(f"cannot resolve {h}: {e.strerror or e}") from e
        addrs = sorted({i[4][0] for i in infos})
    if not addrs:
        raise SSRFError(f"no addresses for {h}")
    for a in addrs:
        if ip_is_blocked(a):
            raise SSRFError(f"{h} resolves to a blocked address")
    return addrs


async def check_url(url: str) -> list[str]:
    u = urlsplit(url)
    if u.scheme.lower() not in ALLOWED_SCHEMES:
        raise SSRFError(f"scheme not allowed: {u.scheme or '(none)'}")
    if u.username or u.password:
        # credentials belong in server-side profiles, never inline in a URL
        raise SSRFError("credentials in URL are not accepted; use a profile")
    return await resolve_checked(u.hostname or "", u.port)


@dataclass
class HeadResult:
    final_url: str
    status: int
    content_type: str
    content_length: int | None
    disposition: str
    hops: int


async def safe_head(url: str, *, proxy: str | None = None, max_hops: int = 5, timeout: float = 15.0) -> HeadResult:
    """HEAD (falling back to a 1-byte ranged GET), validating every redirect hop."""
    current = url
    async with httpx.AsyncClient(follow_redirects=False, timeout=timeout, proxy=proxy or None,
                                 trust_env=False, headers={"User-Agent": "Mozilla/5.0 (dlbot)"}) as client:
        for hop in range(max_hops + 1):
            await check_url(current)
            r = await client.head(current)
            if r.status_code in (405, 501) or r.status_code >= 400:
                r = await client.get(current, headers={"Range": "bytes=0-0"})
            if r.status_code in (301, 302, 303, 307, 308) and "location" in r.headers:
                current = urljoin(current, r.headers["location"])
                continue
            cl = r.headers.get("content-length")
            cr = r.headers.get("content-range", "")
            length: int | None = None
            if "/" in cr and cr.rsplit("/", 1)[-1].isdigit():
                length = int(cr.rsplit("/", 1)[-1])
            elif cl and cl.isdigit() and r.status_code != 206:
                length = int(cl)
            return HeadResult(
                final_url=current,
                status=r.status_code,
                content_type=r.headers.get("content-type", "").split(";")[0].strip().lower(),
                content_length=length,
                disposition=r.headers.get("content-disposition", ""),
                hops=hop,
            )
    raise SSRFError("too many redirects")
