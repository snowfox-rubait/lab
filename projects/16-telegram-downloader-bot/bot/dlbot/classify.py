"""Link classifier. First match wins:

  1. magnet / .torrent                -> torrent (aria2 behind the VPN)
  2. your domain rules (rules.toml)   -> adapter / profile / preset
  3. yt-dlp extractors  (offline)     -> ytdlp
  4. gallery-dl extractors (offline)  -> gallerydl   (after yt-dlp so video sites stay with yt-dlp)
  5. HEAD request (SSRF-checked)      -> aria2 direct when it is a file, not an HTML page
  6. otherwise                        -> ask
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any
from urllib.parse import urlsplit

from . import ssrf

_MAGNET = re.compile(r"^magnet:\?.*xt=urn:(btih|btmh):[A-Za-z0-9]{32,64}", re.I)
VALID = {"ytdlp", "aria2", "torrent", "gallerydl", "script"}


@dataclass
class Decision:
    adapter: str  # one of VALID or "ask"
    reason: str
    preset: str | None = None
    profile: str | None = None
    size_hint: int | None = None


def is_magnet(url: str) -> bool:
    return bool(_MAGNET.match(url.strip()))


def is_torrent_url(url: str) -> bool:
    try:
        return urlsplit(url).path.lower().endswith(".torrent")
    except ValueError:
        return False


def host_matches(host: str, domain: str) -> bool:
    host, domain = host.lower().rstrip("."), domain.lower().lstrip(".").rstrip(".")
    return host == domain or host.endswith("." + domain)


@lru_cache(maxsize=1)
def _ytdlp_extractors() -> tuple:
    try:
        from yt_dlp.extractor import gen_extractor_classes
        return tuple(ie for ie in gen_extractor_classes() if ie.ie_key() != "Generic")
    except Exception:  # noqa: BLE001 - yt-dlp missing/broken: skip this stage
        return ()


def ytdlp_matches(url: str) -> bool:
    for ie in _ytdlp_extractors():
        try:
            if ie.suitable(url):
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def gallerydl_matches(url: str) -> bool:
    try:
        from gallery_dl import extractor
        return extractor.find(url) is not None
    except Exception:  # noqa: BLE001
        return False


def match_rule(host: str, rules: list[dict]) -> dict | None:
    for r in rules:
        d = r.get("domain")
        if d and host_matches(host, d):
            return r
    return None


async def classify(url: str, cfg: Any, *, head_proxy: str | None = None) -> Decision:
    """May raise ssrf.SSRFError for unsafe http(s) URLs. Magnets are never fetched here."""
    url = url.strip()
    if is_magnet(url):
        return Decision("torrent", "magnet link")
    u = urlsplit(url)
    if u.scheme.lower() not in ssrf.ALLOWED_SCHEMES:
        raise ssrf.SSRFError(f"scheme not allowed: {u.scheme or '(none)'}")
    await ssrf.check_url(url)  # resolves + validates before anything else touches the URL
    if is_torrent_url(url):
        return Decision("torrent", ".torrent URL")
    host = (u.hostname or "").lower()
    rule = match_rule(host, cfg.rules)
    if rule:
        adapter = str(rule.get("adapter", "")).lower()
        if adapter in VALID and adapter != "script":
            return Decision(adapter, f"rule for {rule['domain']}", rule.get("preset"), rule.get("profile"))
    if ytdlp_matches(url):
        return Decision("ytdlp", "yt-dlp extractor")
    if gallerydl_matches(url):
        return Decision("gallerydl", "gallery-dl extractor")
    try:
        head = await ssrf.safe_head(url, proxy=head_proxy)
    except ssrf.SSRFError:
        raise
    except Exception:  # noqa: BLE001 - network trouble: let the user decide
        return Decision("ask", "HEAD request failed")
    is_file = head.status < 400 and head.content_type not in ("", "text/html", "application/xhtml+xml") and (
        head.content_length is not None or "attachment" in head.disposition.lower())
    if is_file:
        return Decision("aria2", f"HEAD: {head.content_type}", size_hint=head.content_length)
    return Decision("ask", f"HEAD: {head.content_type or 'unknown'} / status {head.status}")
