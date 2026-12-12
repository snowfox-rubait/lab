"""Configuration: server-side TOML files + secrets from the environment.

Nothing here is ever editable from chat. Methods (presets), scripts, domain rules
and credential profiles are all defined on the server and referenced by name.
"""
from __future__ import annotations

import copy
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "paths": {
        "downloads": "/srv/downloads",
        "state": "/var/lib/dlbot",
        "logs": "/var/log/dlbot",
        "backups": "/var/backups/dlbot",
        "etc": "/etc/dlbot",
        "scripts": "/opt/dlbot/scripts",
    },
    # Telegram connection ONLY. Downloads never use this proxy.
    "telegram": {"proxy": "", "poll_timeout": 50, "claim_ttl_minutes": 15},
    "downloads": {
        "proxy": "",  # separate from the Telegram proxy; empty = direct
        "min_free_gb": 3.0,  # refuse to start a job below this (plus known size)
        "hard_floor_gb": 1.0,  # stop running jobs below this
        "progress_edit_seconds": 7,  # throttle for progress message edits (5-10 s)
        "user_agent": "",
    },
    "limits": {
        "speed": "",  # global cap, e.g. "2M"; empty/"off" = unlimited
        "jobs": 3,
        "ytdlp": 2,
        "aria2": 3,
        "torrent": 2,
        "gallerydl": 1,
        "script": 1,
        "no_progress_minutes": 20,
        "max_runtime_hours": 12,
        "max_attempts": 3,
        "torrent_confirm_gb": 5.0,  # ask before downloading bigger torrents
        "playlist_confirm_items": 2,  # ask when a playlist has more items than this
        "max_urls_per_message": 10,  # links taken from one message (extras are reported, not queued)
        "bulk_max_urls": 50,  # links taken from one bulk text file
        "bulk_file_max_kb": 512,  # bulk URL list files bigger than this are refused
        "telegram_max_mb": 20,  # Bot API getFile ceiling; bigger Telegram media is refused
        "telegram": 2,  # concurrency for Telegram media uploads
    },
    # Message templates ("captions"). Placeholders: {id} {adapter} {title} {state}
    # {size} {files} {dir} {error} {url}. An unknown placeholder falls back to the default.
    "messages": {
        "queued": "📥 #{id} queued · {adapter}\n{title}",
        "finished": "✅ #{id} done: {title}\n{files} file(s), {size}\n📁 {dir}",
        "failed": "❌ #{id} failed: {error}",
        "quarantined": "⚠️ #{id} QUARANTINED → {dir}",
        "cancelled": "🛑 #{id} cancelled",
    },
    "aria2": {
        "direct_rpc": "http://127.0.0.1:6800/jsonrpc",
        "torrent_rpc": "http://127.0.0.1:6801/jsonrpc",
        "seed_ratio": 1.0,
        "seed_time_minutes": 30,
        "upload_limit": "1M",
    },
    # /files browser: read-only listing of the downloads root, owner private chat only.
    # max_send_bytes stays under the Bot API 50 MB sendDocument ceiling.
    "files": {"page_size": 10, "max_send_bytes": 49_000_000, "session_ttl_seconds": 3600},
    "torrent": {"enabled": False},
    # /movetopc: move clean job folders to the owner's PC via restricted rsync.
    # Empty host = not configured; the script refuses to run until set server-side.
    "movetopc": {
        "host": "", "user": "test", "port": 2222,
        "target": "~/Downloads/downloaderBot",
        "key_file": "/etc/dlbot/movetopc_ed25519",
        "known_hosts": "/etc/dlbot/movetopc_known_hosts",
        "margin_gb": 1.0,
    },
    "retention": {"failed_partial_days": 3, "job_rows_days": 180, "backups_keep": 14},
    "scan": {"clamav": False, "max_archive_ratio": 200},
    "hub": {"webhook_url": ""},
    "cookie_jar": {
        "binary": "/usr/local/bin/cookie-jar",
        "home": "/var/lib/dlbot/cookie-jar",
        "identity_file": "/etc/dlbot/cookie-jar/identity.txt",
        "runtime_dir": "/var/lib/dlbot/cookie-runtime",
        "bundle_max_kb": 512,
    },
    "ytdlp": {
        "default_preset": "best",
        "presets": {
            "best": ["-f", "bv*+ba/b"],
            "audio": ["-x", "--audio-format", "mp3", "--audio-quality", "0"],
            "1080p": ["-f", "bv*[height<=1080]+ba/b[height<=1080]"],
            "720p": ["-f", "bv*[height<=720]+ba/b[height<=720]"],
            "480p": ["-f", "bv*[height<=480]+ba/b[height<=480]"],
            "subs": ["-f", "bv*+ba/b"],
        },
    },
}

_SIZE = re.compile(r"^\s*([0-9]*\.?[0-9]+)\s*([kmgt]?)i?b?(?:/s)?\s*$", re.I)
_MULT = {"": 1, "k": 1024, "m": 1024**2, "g": 1024**3, "t": 1024**4}


def parse_rate(text: str | int | float | None) -> int:
    """'2M' -> bytes/s. ''/'off'/'0'/None -> 0 (unlimited). Raises ValueError."""
    if text is None:
        return 0
    if isinstance(text, (int, float)):
        return max(0, int(text))
    t = text.strip().lower()
    if t in ("", "off", "none", "unlimited", "0"):
        return 0
    m = _SIZE.match(t)
    if not m:
        raise ValueError(f"bad rate: {text!r}")
    return int(float(m.group(1)) * _MULT[m.group(2).lower()])


def render_template(template: str, values: dict[str, Any], default: str) -> str:
    """Render a message template; fall back to the default on any bad placeholder."""
    try:
        return template.format(**values)
    except (KeyError, IndexError, ValueError):
        try:
            return default.format(**values)
        except (KeyError, IndexError, ValueError):
            return default


def human_bytes(n: float | int | None) -> str:
    if n is None:
        return "?"
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


@dataclass
class Secrets:
    token: str
    db_key: str
    aria2_secret: str
    torrent_secret: str
    hub_hmac: str

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Secrets":
        e = env if env is not None else os.environ
        return cls(
            token=e.get("DLBOT_TOKEN", ""),
            db_key=e.get("DLBOT_DB_KEY", ""),
            aria2_secret=e.get("DLBOT_ARIA2_SECRET", ""),
            torrent_secret=e.get("DLBOT_TORRENT_ARIA2_SECRET", ""),
            hub_hmac=e.get("DLBOT_HUB_HMAC", ""),
        )

    def values(self) -> list[str]:
        return [v for v in (self.token, self.db_key, self.aria2_secret, self.torrent_secret, self.hub_hmac) if v]


class Config:
    def __init__(self, data: dict[str, Any], rules: list[dict] | None = None,
                 scripts: dict[str, dict] | None = None, profiles: dict[str, dict] | None = None):
        self.data = data
        self.rules = rules or []
        self.scripts = scripts or {}
        self.profiles = profiles or {}

    def g(self, dotted: str, default: Any = None) -> Any:
        cur: Any = self.data
        for part in dotted.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

    def path(self, name: str) -> Path:
        return Path(self.g(f"paths.{name}"))

    @classmethod
    def load(cls, etc: str | None = None) -> "Config":
        etc_dir = Path(etc or os.environ.get("DLBOT_ETC", "/etc/dlbot"))
        data = copy.deepcopy(DEFAULTS)
        cfg_file = etc_dir / "config.toml"
        if cfg_file.exists():
            data = _merge(data, tomllib.loads(cfg_file.read_text()))
        data["paths"]["etc"] = str(etc_dir)
        rules: list[dict] = []
        rf = etc_dir / "rules.toml"
        if rf.exists():
            rules = tomllib.loads(rf.read_text()).get("rule", [])
        scripts: dict[str, dict] = {}
        sf = etc_dir / "scripts.toml"
        if sf.exists():
            scripts = tomllib.loads(sf.read_text()).get("script", {})
        profiles: dict[str, dict] = {}
        pdir = etc_dir / "profiles"
        if pdir.is_dir():
            for f in sorted(pdir.glob("*.toml")):
                profiles[f.stem] = tomllib.loads(f.read_text())
        return cls(data, rules, scripts, profiles)

    def profile_cookie_jar(self, name: str | None) -> tuple[str, str] | None:
        """Return (site, profile) for a cookie-jar backed profile, if configured."""
        if not name:
            return None
        prof = self.profiles.get(name)
        if not prof:
            return None
        site = prof.get("cookie_jar_site")
        profile = prof.get("cookie_jar_profile")
        if site and profile:
            return str(site), str(profile)
        selector = prof.get("cookie_jar")
        if isinstance(selector, str) and "/" in selector:
            site, profile = selector.split("/", 1)
            if site and profile:
                return site, profile
        return None

    def profile_cookies(self, name: str | None) -> str | None:
        """Return the cookie-file path for a named profile (never typed into chat)."""
        if not name:
            return None
        prof = self.profiles.get(name)
        if not prof:
            return None
        ck = prof.get("cookies")
        if not ck:
            return None
        p = Path(ck)
        if not p.is_absolute():
            p = self.path("etc") / "profiles" / p
        return str(p) if p.exists() else None
