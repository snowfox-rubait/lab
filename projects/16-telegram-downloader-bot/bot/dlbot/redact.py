"""Secret redaction. One redactor used for logs, /logs, the job table and every
message echoed back to Telegram. URLs routinely carry tokens or signed
parameters; they must never sit in plaintext or be echoed into chat."""
from __future__ import annotations

import logging
import re
from urllib.parse import urlsplit

MASK = "***"

# query/fragment parameter names that carry secrets or signatures
_SENSITIVE = (
    r"token|access_token|refresh_token|id_token|auth|authorization|sig|signature|key|apikey|api_key|"
    r"password|passwd|pass|pwd|secret|session|sessionid|sid|jwt|credential|credentials|hmac|policy|"
    r"expires|code|x-amz-[a-z0-9-]+|x-goog-[a-z0-9-]+|x-ms-[a-z0-9-]+|passkey|authkey|hash|tr"
)
_PARAM = re.compile(rf"(?i)([?&;#](?:{_SENSITIVE})=)[^&\s#]*")
_USERINFO = re.compile(r"(?i)(\b[a-z][a-z0-9+.-]*://)[^/\s:@]+(?::[^/\s@]*)?@")
_BEARER = re.compile(r"(?i)\b(bearer|basic|token)\s+[A-Za-z0-9._~+/=-]{8,}")
_TG_TOKEN = re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{30,}\b")
_HEXLONG = re.compile(r"\b[A-Fa-f0-9]{40,}\b")  # long hex blobs (but NOT btih, see below)
_COOKIE = re.compile(r"(?i)\b(cookie|set-cookie)\s*:\s*[^\n]+")
_BTIH = re.compile(r"(?i)xt=urn:btih:[A-Za-z0-9]+")

_extra_secrets: list[str] = []


def register_secret(value: str) -> None:
    """Exact-match secrets known at runtime (bot token, RPC secrets, ...)."""
    if value and len(value) >= 6 and value not in _extra_secrets:
        _extra_secrets.append(value)


def redact(text: object) -> str:
    s = "" if text is None else str(text)
    for sec in _extra_secrets:
        s = s.replace(sec, MASK)
    s = _USERINFO.sub(rf"\1{MASK}@", s)
    s = _PARAM.sub(rf"\1{MASK}", s)
    s = _BEARER.sub(rf"\1 {MASK}", s)
    s = _COOKIE.sub(rf"\1: {MASK}", s)
    s = _TG_TOKEN.sub(MASK, s)
    # keep magnet info-hashes readable (needed for dedupe/display), mask other long hex
    keep: list[str] = []

    def _stash(m: re.Match) -> str:
        keep.append(m.group(0))
        return f"\x00{len(keep) - 1}\x00"

    s = _BTIH.sub(_stash, s)
    s = _HEXLONG.sub(MASK, s)
    s = re.sub(r"\x00(\d+)\x00", lambda m: keep[int(m.group(1))], s)
    return s


def redact_url(url: str, max_path: int = 48) -> str:
    """Compact, safe display form of a URL: scheme://host/path... (query dropped)."""
    if url.lower().startswith("magnet:"):
        m = _BTIH.search(url)
        return f"magnet:?{m.group(0)}" if m else "magnet:?..."
    try:
        u = urlsplit(url)
    except ValueError:
        return redact(url)[:80]
    host = u.hostname or ""
    if u.port:
        host += f":{u.port}"
    path = u.path or ""
    if len(path) > max_path:
        path = path[: max_path - 1] + "…"
    tail = "?…" if u.query else ""
    return redact(f"{u.scheme}://{host}{path}{tail}")


class RedactingFilter(logging.Filter):
    """Redact every record (message + args) before any handler sees it."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:  # noqa: BLE001 - never let logging crash the app
            msg = str(record.msg)
        record.msg = redact(msg)
        record.args = ()
        if record.exc_info:
            record.exc_text = redact(logging.Formatter().formatException(record.exc_info))
            record.exc_info = None
        return True
