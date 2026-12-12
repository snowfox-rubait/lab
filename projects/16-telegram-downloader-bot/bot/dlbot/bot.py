"""The bot: a thin relay. It authenticates, parses, creates jobs and reports state.
It never downloads anything itself.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import shutil
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import ssrf
from .adapters.base import Adapter, NeedsConfirm, capture, clean_env
from .classify import Decision, classify, is_magnet, match_rule
from .config import human_bytes, parse_rate, render_template
from .cookiejar import CookieJar, CookieJarError, is_bundle_document
from .db import DB, TERMINAL, Job, normalize_url
from .files import (Entry, FileBrowserError, TooBig, breadcrumb, check_sendable, fmt_mtime,
                    list_entries, paginate, resolve_inside, truncate_label)
from .help_topics import (HELP, HELP_INDEX, HELP_TOPICS, help_back_keyboard, help_index_text,
                          help_keyboard, help_topic_key, help_topic_text)
from .redact import redact, redact_url
from .scheduler import Scheduler
from .tg import Telegram, TelegramError

log = logging.getLogger("dlbot.bot")
URL_RE = re.compile(r"(?:https?://|magnet:\?)[^\s<>\"']+", re.I)
ICON = {"queued": "⏳", "downloading": "⬇️", "paused": "⏸", "scanning": "🔍", "clean": "✅",
        "quarantined": "⚠️", "failed": "❌", "cancelled": "🛑"}
NAMES = {"ytdlp": "yt-dlp", "aria2": "aria2", "torrent": "torrent", "gallerydl": "gallery-dl",
         "script": "script", "telegram": "telegram"}
METHODS = {"ytdlp": "ytdlp", "yt-dlp": "ytdlp", "aria2": "aria2", "aria2c": "aria2",
           "gdl": "gallerydl", "gallerydl": "gallerydl", "gallery-dl": "gallerydl",
           "torrent": "torrent", "auto": None}
COMMAND_MENU = [
    {"command": "help", "description": "Help: /help [topic]"},
    {"command": "ytdlp", "description": "yt-dlp download: /ytdlp <url>... [preset]"},
    {"command": "aria2c", "description": "Direct download: /aria2c <url>..."},
    {"command": "gdl", "description": "gallery-dl download: /gdl <url>..."},
    {"command": "script", "description": "Scripts: /script sub.py|drive.py|mega.py <url>"},
    {"command": "queue", "description": "Queued and running jobs"},
    {"command": "status", "description": "Job detail: /status [id]"},
    {"command": "cancel", "description": "Cancel a job: /cancel <id|all>"},
    {"command": "pause", "description": "Pause a job: /pause <id>"},
    {"command": "resume", "description": "Resume a job: /resume <id>"},
    {"command": "retry", "description": "Retry a failed job: /retry <id>"},
    {"command": "logs", "description": "Recent log lines: /logs [id]"},
    {"command": "disk", "description": "Free space and largest job directories"},
    {"command": "files", "description": "Browse downloads: /files [job-id]"},
    {"command": "movetopc", "description": "Move clean downloads to PC: /movetopc [dry]"},
    {"command": "delete", "description": "Empty trash (moved files only): /delete"},
    {"command": "health", "description": "Backend health checks"},
    {"command": "server", "description": "Server panel: logs, disk, health, info, rules, update"},
    {"command": "info", "description": "Versions and limits"},
    {"command": "limit", "description": "Speed cap / concurrency: /limit [2M|off|jobs N]"},
    {"command": "rules", "description": "Domain rules (read-only)"},
    {"command": "cookie", "description": "Cookie jar: /cookie list"},
    {"command": "update", "description": "Run the pinned yt-dlp updater"},
]
def bar(done: int | None, total: int | None, width: int = 12) -> str:
    if not total or done is None:
        return ""
    f = min(width, int(width * done / total))
    return "▰" * f + "▱" * (width - f) + f" {100 * done / total:.0f}%"


def fmt_eta(s: int | None) -> str:
    if s is None:
        return "?"
    return f"{s // 3600}h{s % 3600 // 60:02d}m" if s >= 3600 else f"{s // 60}m{s % 60:02d}s"


def is_movetopc_job(j: Job) -> bool:
    return j.adapter == "script" and str((j.options or {}).get("script", "")) == "movetopc.py"


def fmt_job(j: Job, detail: bool = False) -> str:
    if is_movetopc_job(j):
        dry = "dry" in ((j.options or {}).get("script_args") or [])
        parts = [f"{ICON.get(j.state, '•')} #{j.id} 📦 Move to PC" + (" (dry run)" if dry else "")]
        if j.state == "downloading":
            parts.append("Checking PC, copying clean downloads, verifying checksums…")
        elif j.state == "queued":
            parts.append("Clean downloads → ~/Downloads/downloaderBot")
        elif j.note:
            parts.append(j.note)
        if j.error and j.state in ("failed", "queued"):
            parts.append(f"error: {j.error}")
        if detail:
            parts.append(f"state: {j.state} · attempts: {j.attempts} · dir: {j.dirname or '-'}")
        return "\n".join(parts)
    name = j.title or j.url_display
    head = f"{ICON.get(j.state, '•')} #{j.id} [{NAMES.get(j.adapter, j.adapter)}] {name[:70]}"
    parts = [head]
    if j.state == "downloading":
        b = bar(j.size_done, j.size_total)
        sz = f"{human_bytes(j.size_done)}" + (f" / {human_bytes(j.size_total)}" if j.size_total else "")
        parts.append(f"{b} {sz} · {human_bytes(j.speed)}/s · ETA {fmt_eta(j.eta)}".strip())
    elif j.note:
        parts.append(j.note)
    if j.error and j.state in ("failed", "queued"):
        parts.append(f"error: {j.error}")
    if detail:
        parts.append(f"state: {j.state} · attempts: {j.attempts} · dir: {j.dirname or '-'}")
        if j.options.get("cookie_report"):
            parts.append(str(j.options["cookie_report"]))
    return "\n".join(parts)


def template_values(j: Job, **extra: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "id": j.id, "adapter": NAMES.get(j.adapter, j.adapter), "title": j.title or j.url_display,
        "state": j.state, "size": human_bytes(j.size_total or j.size_done), "files": "",
        "dir": j.dirname or "-", "error": j.error or "", "url": j.url_display,
    }
    values.update(extra)
    return values


def job_buttons(j: Job) -> list[list[tuple[str, str]]] | None:
    rows: list[list[tuple[str, str]]] = []
    if j.state == "downloading":
        rows.append([("Pause", f"j:{j.id}:pause"), ("Cancel", f"j:{j.id}:cancel")])
    elif j.state == "queued":
        rows.append([("Cancel", f"j:{j.id}:cancel")])
    elif j.state == "paused":
        rows.append([("Resume", f"j:{j.id}:resume"), ("Cancel", f"j:{j.id}:cancel")])
    elif j.state in ("failed", "cancelled"):
        rows.append([("Retry", f"j:{j.id}:retry")])
    if getattr(j, "dirname", None):
        rows.append([("📂 Browse files", f"b:{j.id}")])
    return rows or None


def normalize_cookie_host(url_or_host: str | None) -> str:
    raw = (url_or_host or "").strip()
    host = (urlsplit(raw).hostname if "://" in raw else raw).lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def cookie_scope(adapter: str, url: str | None, script: str | None = None) -> str | None:
    host = normalize_cookie_host(url)
    if not host or adapter in ("torrent", "telegram"):
        return None
    if adapter == "script":
        return f"script:{script or ''}:{host}"
    return f"{adapter}:{host}"


def cookie_scope_label(scope: str | None) -> str:
    if not scope:
        return "this site"
    parts = scope.split(":")
    if parts[0] == "script" and len(parts) >= 3:
        return f"script {parts[1]} · {parts[-1]}"
    return f"{NAMES.get(parts[0], parts[0])} · {parts[-1]}"


def extract_urls(text: str) -> list[str]:
    """All links in text, trailing punctuation stripped, duplicates removed."""
    out: list[str] = []
    seen: set[str] = set()
    for u in URL_RE.findall(text or ""):
        u = u.rstrip(").,;]>")
        key = normalize_url(u) if u else ""
        if u and key not in seen:
            seen.add(key)
            out.append(u)
    return out


def parse_method_tokens(text: str) -> tuple[str | None, str | None, str | None]:
    """Leading method/preset/profile tokens, e.g. '@bot ytdlp 720p' or 'gdl p=main'.

    Only a leading method token counts; ordinary prose before a link is ignored
    so a stray word can never become a bogus yt-dlp preset.
    """
    force: str | None = None
    preset = profile = None
    seen_method = False
    for tok in (text or "").split():
        t = tok.strip().lower()
        if t.startswith("@"):
            continue
        if URL_RE.match(tok):
            break
        if not seen_method:
            if t not in METHODS:
                return None, None, None
            force = METHODS[t]
            seen_method = True
        elif t.startswith("p=") or t.startswith("profile="):
            profile = tok.split("=", 1)[1]
        elif preset is None:
            preset = tok
        else:
            break
    return force, preset, profile


def parse_inline_query(query: str) -> dict[str, Any]:
    force, preset, profile = parse_method_tokens(query)
    return {"force": force, "preset": preset, "profile": profile, "urls": extract_urls(query)}


def parse_save_tokens(text: str) -> tuple[str | None, str | None, str | None]:
    """Method tokens for reply/guest triggers.

    Accepts '@save ytdlp', '@downloader96bot save ytdlp', '@downloader96bot ytdlp'
    and bare 'ytdlp'. Guest mode itself is invoked by the bot username; '@save'
    is only a local trigger word in chats the bot can already see.
    """
    toks = (text or "").split()
    while toks and toks[0].startswith("@"):
        toks.pop(0)
    if toks and toks[0].lower() == "save":
        toks.pop(0)
    return parse_method_tokens(" ".join(toks))


def extract_message_urls(m: dict) -> list[str]:
    """URLs from message text/caption plus Telegram link entities."""
    out: list[str] = []
    seen: set[str] = set()

    def add(url: str | None) -> None:
        if not url:
            return
        u = str(url).rstrip(").,;]>")
        key = normalize_url(u) if u else ""
        if u and key not in seen:
            seen.add(key)
            out.append(u)

    for u in extract_urls(m.get("text") or ""):
        add(u)
    for u in extract_urls(m.get("caption") or ""):
        add(u)
    for key in ("entities", "caption_entities"):
        for ent in m.get(key) or []:
            if ent.get("type") == "text_link":
                add(ent.get("url"))
    preview = m.get("link_preview_options") or {}
    if isinstance(preview, dict):
        add(preview.get("url"))
    return out


def media_from_message(m: dict) -> dict[str, Any] | None:
    """Normalise Telegram media fields. Returns None when the message holds no media."""
    if m.get("photo"):
        sizes = m["photo"]
        best = max(sizes, key=lambda s: (s.get("file_size") or 0, s.get("width") or 0))
        return {"kind": "photo", "file_id": best["file_id"], "unique": best.get("file_unique_id") or best["file_id"],
                "file_size": best.get("file_size"), "file_name": None, "mime": "image/jpeg"}
    for kind in ("video", "animation", "document", "audio"):
        obj = m.get(kind)
        if obj:
            return {"kind": kind, "file_id": obj["file_id"], "unique": obj.get("file_unique_id") or obj["file_id"],
                    "file_size": obj.get("file_size"), "file_name": obj.get("file_name"),
                    "mime": obj.get("mime_type") or ""}
    for kind in ("voice", "video_note", "sticker"):
        if m.get(kind):
            return {"kind": kind, "unsupported": True}
    return None


def is_text_document(media: dict[str, Any]) -> bool:
    if media.get("kind") != "document":
        return False
    name = (media.get("file_name") or "").lower()
    return (media.get("mime") or "").startswith("text/") or name.endswith((".txt", ".urls", ".list"))


def trash_entries(root: Path) -> list[Path]:
    trash = root / "trash"
    if trash.is_symlink() or not trash.is_dir():
        return []
    return sorted(trash.iterdir(), key=lambda p: p.name)


def empty_trash(root: Path) -> tuple[int, int]:
    """Delete everything inside downloads/trash only. Returns (entries, bytes)."""
    from .adapters.base import dir_size
    count = 0
    total = 0
    for entry in trash_entries(root):
        if entry.is_symlink() or entry.is_file():
            total += entry.lstat().st_size
            entry.unlink()
        elif entry.is_dir():
            total += dir_size(entry)
            shutil.rmtree(entry)
        else:
            continue
        count += 1
    return count, total


class Bot:
    def __init__(self, cfg: Any, db: DB, tg: Telegram, sched: Scheduler, adapters: dict[str, Adapter], hub: Any):
        self.cfg, self.db, self.tg, self.sched, self.adapters, self.hub = cfg, db, tg, sched, adapters, hub
        self.started = time.time()
        self.ignored = 0
        self._claim_fail: list[float] = []
        self._edit_ts: dict[int, float] = {}
        self._edit_txt: dict[int, str] = {}
        self._upload_task: asyncio.Task | None = None
        self._upload_tok: str | None = None
        self.cmds = {
            "start": self.c_help, "help": self.c_help, "info": self.c_info, "queue": self.c_queue,
            "status": self.c_status, "cancel": self.c_cancel, "pause": self.c_pause, "resume": self.c_resume,
            "retry": self.c_retry, "logs": self.c_logs, "disk": self.c_disk, "files": self.c_files,
            "health": self.c_health, "server": self.c_server,
            "limit": self.c_limit, "rules": self.c_rules, "cookie": self.c_cookie, "update": self.c_update,
            "ytdlp": self.c_ytdlp, "aria2c": self.c_aria2c, "gdl": self.c_gdl, "script": self.c_script,
            "movetopc": self.c_movetopc, "delete": self.c_delete,
        }

    # ================================================================ identity / claim
    @property
    def owner(self) -> int:
        return int(self.db.meta_get("owner_id") or 0)

    def new_claim_code(self) -> str:
        """Called from the admin CLI. The plaintext is shown once, only a hash is stored."""
        code = secrets.token_hex(4).upper()
        ttl = int(self.cfg.g("telegram.claim_ttl_minutes", 15)) * 60
        self.db.meta_set("claim_hash", hashlib.sha256(code.encode()).hexdigest())
        self.db.meta_set("claim_expires", str(time.time() + ttl))
        return code

    async def _claim(self, user_id: int, chat_id: int, msg_id: int, code: str) -> None:
        now = time.time()
        self._claim_fail = [t for t in self._claim_fail if now - t < 900]
        h, exp = self.db.meta_get("claim_hash"), float(self.db.meta_get("claim_expires") or 0)
        if self.owner or not h or now > exp or len(self._claim_fail) >= 5:
            log.warning("claim attempt ignored (no open claim window / locked)")
            return
        if not hmac.compare_digest(h, hashlib.sha256(code.strip().upper().encode()).hexdigest()):
            self._claim_fail.append(now)
            log.warning("wrong claim code (%d/5)", len(self._claim_fail))
            return
        self.db.meta_set("owner_id", str(user_id))
        self.db.meta_set("claim_hash", None)  # single use
        self.db.meta_set("claim_expires", None)
        await self.tg.delete(chat_id, msg_id)  # remove the code from the chat history
        log.info("ownership claimed by id %s", user_id)
        await self.tg.send(chat_id, "✅ Ownership claimed. You are now the only allowed user.\n\n" + HELP_INDEX,
                           buttons=help_keyboard())

    # ================================================================ polling
    async def poll(self) -> None:
        try:
            await self.tg.set_my_commands(COMMAND_MENU)
        except TelegramError as e:
            log.warning("could not set command menu: %s", e)
        try:
            await self.tg.set_guest_mode(True)
        except TelegramError as e:
            log.warning("could not enable guest mode: %s", e)
        try:
            await self.tg.set_inline_mode(False)  # paused: inline picker interferes with guest replies
        except TelegramError as e:
            log.warning("could not pause inline mode: %s", e)
        offset = int(self.db.meta_get("tg.offset") or 0) or None
        backoff = 1.0
        while not self.sched.stopping:
            try:
                updates = await self.tg.get_updates(offset)
                backoff = 1.0
            except TelegramError as e:
                if e.retry_after:
                    await asyncio.sleep(e.retry_after)
                else:
                    log.warning("poll error: %s (retry in %.0fs)", e, backoff)
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2, 60)
                continue
            for u in updates:
                offset = u["update_id"] + 1
                try:
                    await self.handle(u)
                except Exception:  # noqa: BLE001
                    log.exception("update handler failed")
            if updates:
                self.db.meta_set("tg.offset", str(offset))

    async def handle(self, u: dict) -> None:
        if "guest_message" in u:
            await self.on_guest_message(u["guest_message"])
            return
        # Inline mode paused (kept for re-enable): inline_query updates are not requested.
        # if "inline_query" in u:
        #     await self.on_inline_query(u["inline_query"])
        #     return
        if "callback_query" in u:
            cq = u["callback_query"]
            if cq["from"]["id"] != self.owner:
                self.ignored += 1
                return
            await self.on_callback(cq)
            return
        m = u.get("message")
        if not m or "from" not in m:
            return
        uid, chat = m["from"]["id"], m["chat"]
        text = (m.get("text") or m.get("caption") or "").strip()
        if not self.owner:
            parts = text.split(None, 1)
            if parts and parts[0].split("@")[0] == "/claim" and len(parts) == 2 and chat["type"] == "private":
                await self._claim(uid, chat["id"], m["message_id"], parts[1])
            else:
                self.ignored += 1  # not answered, ever
            return
        if uid != self.owner or chat["type"] != "private":
            self.ignored += 1
            log.info("ignored message from non-owner (total ignored: %d)", self.ignored)
            return
        cid = chat["id"]
        if m.get("text", "").startswith("/"):
            name, _, rest = text[1:].partition(" ")
            name = name.split("@")[0].lower()
            fn = self.cmds.get(name)
            if fn is None:
                await self.tg.send(cid, "Unknown command. /help")
                return
            await fn(cid, rest.strip())
            return
        urls = extract_urls(text)
        reply = m.get("reply_to_message")
        if reply and not urls and not media_from_message(m):
            force, preset, profile = parse_save_tokens(text)
            if await self.handle_reply(cid, reply, force, preset, profile):
                return
        handled = False
        media = media_from_message(m)
        if media:
            handled = await self.handle_media(cid, media)
        if urls:
            force, preset, profile = parse_method_tokens(text)
            cap = int(self.cfg.g("limits.max_urls_per_message", 10))
            pick = self._take_script_pick()
            if pick:
                args = " ".join(pick.get("args") or [])
                await self.c_script(cid, f"{pick['script']} {urls[0]} {args}".strip())
                urls = urls[1:]
            for url in urls[:cap]:
                await self.submit(cid, url, force=force, preset=preset, profile=profile)
            if len(urls) > cap:
                await self.tg.send(cid, f"Only the first {cap} of {len(urls)} links were processed.")
            handled = True
        if not handled:
            await self.tg.send(cid, "Send me links, media up to 20 MB, or use /help.")

    # ================================================================ link intake
    async def submit(self, cid: int, url: str, *, force: str | None = None, preset: str | None = None,
                     profile: str | None = None, options: dict | None = None, skip_dup: bool = False,
                     bulk: bool = False) -> str:
        """Classify and queue one link. Returns a status word for batch accounting.

        In bulk mode, per-link prompts are suppressed: ambiguous links, duplicates
        and large playlists are skipped and counted by the caller instead.
        """
        options = dict(options or {})
        try:
            if force and not is_magnet(url) and force != "script":
                await ssrf.check_url(url)
                dec = Decision(force, "forced by command", preset, profile)
            else:
                dec = await classify(url, self.cfg, head_proxy=self.cfg.g("downloads.proxy", "") or None)
                dec.preset, dec.profile = preset or dec.preset, profile or dec.profile
        except ssrf.SSRFError as e:
            if not bulk:
                await self.tg.send(cid, f"🚫 Refused: {e}")
            return "refused"
        if dec.adapter == "ask":
            if bulk:
                return "skipped_ask"
            tok = self._pend("adapter", {"url": url, "preset": preset, "profile": profile, "options": options})
            await self.tg.send(cid, f"❓ Can't tell how to fetch this ({dec.reason}).\n{redact_url(url)}\nUse:",
                               [[("yt-dlp", f"x:{tok}:ytdlp"), ("aria2", f"x:{tok}:aria2"), ("gallery-dl", f"x:{tok}:gallerydl")],
                                [("Cancel", f"x:{tok}:no")]])
            return "prompt"
        if not options.get("cookie_source"):
            if options.get("cookie_selector"):
                options["cookie_source"] = "explicit"
            elif profile is not None:
                options["cookie_source"] = "profile"
            else:
                pin = self._pin_for(dec.adapter, url, options.get("script"))
                if pin:
                    scope, record = pin
                    try:
                        entry = await self._validate_cookie_selector(str(record["selector"]))
                    except CookieJarError as e:
                        if not bulk:
                            await self.tg.send(cid, f"🚫 Pinned cookie unavailable for {cookie_scope_label(scope)}: {e}")
                        return "refused"
                    options.update({
                        "cookie_selector": f"{entry['site']}/{entry['profile']}",
                        "cookie_source": "pin",
                        "cookie_scope": scope,
                        "cookie_saved_at": entry.get("saved_at"),
                    })
                elif dec.profile:
                    options["cookie_source"] = "rule"
                else:
                    options["cookie_source"] = "none"
        if dec.size_hint:
            options.setdefault("size_hint", dec.size_hint)
        if not skip_dup:
            dup = self.db.find_duplicate(url)
            if dup:
                if bulk:
                    return "skipped_dup"
                tok = self._pend("dup", {"url": url, "adapter": dec.adapter, "preset": dec.preset,
                                         "profile": dec.profile, "options": options})
                await self.tg.send(cid, f"♻️ Already seen: #{dup.id} is {dup.state}\n{redact_url(url)}\nDownload again?",
                                   [[("Download again", f"x:{tok}:yes"), ("Cancel", f"x:{tok}:no")]])
                return "prompt"
        if dec.adapter == "ytdlp" and "playlist" not in options:
            info = await self.adapters["ytdlp"].probe(url, dec.profile, selector=options.get("cookie_selector"))  # type: ignore[attr-defined]
            if info.get("type") == "playlist":
                n, limit = info["count"], int(self.cfg.g("limits.playlist_confirm_items", 2))
                if n > limit:
                    if bulk:
                        return "skipped_playlist"
                    tok = self._pend("playlist", {"url": url, "preset": dec.preset, "profile": dec.profile, "options": options})
                    more = "+" if info.get("more") else ""
                    await self.tg.send(cid, f"📚 Playlist: {info.get('title') or '?'} ({n}{more} items)",
                                       [[(f"All {n}{more}", f"x:{tok}:all"), ("First only", f"x:{tok}:first")],
                                        [("Cancel", f"x:{tok}:no")]])
                    return "prompt"
                options["playlist"] = "all"
        await self._enqueue(cid, url, dec.adapter, dec.preset, dec.profile, options)
        return "queued"

    async def _enqueue(self, cid: int, url: str, adapter: str, preset: str | None, profile: str | None, options: dict) -> Job:
        options = dict(options)
        movetopc = adapter == "script" and options.get("script") == "movetopc.py"
        if adapter in ("ytdlp", "gallerydl", "aria2", "script") and not movetopc:
            options["cookie_report"] = self._cookie_report(adapter, profile, options, url)
        if movetopc:
            options.pop("cookie_report", None)
            options.pop("cookie_source", None)
            display = "Move clean downloads to PC" + (" (dry run)" if "dry" in (options.get("script_args") or []) else "")
        else:
            display = "script:" + options["script"] if adapter == "script" and url.startswith("script://") else redact_url(url)
        job = self.db.create_job(url=url, display=display, adapter=adapter, preset=preset, profile=profile,
                                 options=options, chat_id=cid)
        self._remember_cookie_pin(adapter, url, options)
        if movetopc:
            text = f"📦 #{job.id} queued · Move to PC\nClean downloads → ~/Downloads/downloaderBot"
        else:
            text = render_template(str(self.cfg.g("messages.queued", "📥 #{id} queued · {adapter}\n{title}")),
                                   template_values(job, title=display), "📥 #{id} queued · {adapter}\n{title}")
        if options.get("cookie_report"):
            text += "\n" + str(options["cookie_report"])
        sent = await self.tg.send(cid, text, job_buttons(job))
        self.db.update(job.id, msg_id=sent["message_id"])
        self.sched.wake.set()
        return job

    # ================================================================ telegram media intake
    def _tg_max_bytes(self) -> int:
        return int(float(self.cfg.g("limits.telegram_max_mb", 20)) * 1024 * 1024)

    async def _enqueue_telegram(self, cid: int, media: dict) -> Job:
        url = f"telegram://file/{media['unique']}"
        display = f"telegram {media['kind']}: {media.get('file_name') or media['unique']}"
        options = {"file_id": media["file_id"], "file_name": media.get("file_name"),
                   "file_size": media.get("file_size"), "media_kind": media["kind"],
                   "size_hint": int(media.get("file_size") or 0)}
        job = await self._enqueue(cid, url, "telegram", None, None, options)
        if media.get("file_name"):
            self.db.update(job.id, title=str(media["file_name"])[:200])
        return job

    async def handle_media(self, cid: int, media: dict, *, allow_bundle: bool = True) -> bool:
        if media.get("unsupported"):
            await self.tg.send(cid, f"🚫 {media['kind']} messages are not supported. Send a photo, video, GIF, document or audio file.")
            return True
        size = int(media.get("file_size") or 0)
        if size > self._tg_max_bytes():
            await self.tg.send(cid, f"🚫 That {media['kind']} is {human_bytes(size)}; bots can download at most "
                                    f"{self._tg_max_bytes() // (1024 * 1024)} MB from Telegram.")
            return True
        if allow_bundle and is_bundle_document(media):
            await self._import_cookie_bundle(cid, media)
            return True
        if is_text_document(media):
            await self._bulk_from_file(cid, media)
            return True
        dup = self.db.find_duplicate(f"telegram://file/{media['unique']}")
        if dup:
            tok = self._pend("tgmedia", {"media": media})
            await self.tg.send(cid, f"♻️ Already saved: #{dup.id} is {dup.state}\nSave again?",
                               [[("Save again", f"x:{tok}:yes"), ("Cancel", f"x:{tok}:no")]])
            return True
        await self._enqueue_telegram(cid, media)
        return True

    async def _import_cookie_bundle(self, cid: int, media: dict) -> None:
        cap = int(self.cfg.g("cookie_jar.bundle_max_kb", 512)) * 1024
        try:
            raw = await self.tg.get_file_bytes(str(media["file_id"]), cap)
            site, profile = await CookieJar(self.cfg).import_bundle_bytes(raw)
        except (TelegramError, CookieJarError) as e:
            await self.tg.send(cid, f"🚫 Cookie bundle rejected: {e}")
            return
        log.info("imported cookie bundle for %s/%s", site, profile)
        await self.tg.send(cid, f"🍪 Imported cookies: {site} / {profile}")

    async def _bulk_from_file(self, cid: int, media: dict) -> None:
        cap = int(self.cfg.g("limits.bulk_file_max_kb", 512)) * 1024
        try:
            raw = await self.tg.get_file_bytes(str(media["file_id"]), cap)
        except TelegramError as e:
            await self.tg.send(cid, f"🚫 Could not read that file: {e}")
            return
        urls = extract_urls(raw.decode("utf-8", "replace"))
        if not urls:
            await self.tg.send(cid, "No links found in that file.")
            return
        limit = int(self.cfg.g("limits.bulk_max_urls", 50))
        counts: dict[str, int] = {}
        for url in urls[:limit]:
            status = await self.submit(cid, url, bulk=True)
            counts[status] = counts.get(status, 0) + 1
        parts = [f"📋 Bulk file: {counts.get('queued', 0)} queued"]
        for key, label in (("skipped_dup", "duplicates skipped"), ("skipped_ask", "ambiguous skipped"),
                           ("skipped_playlist", "playlists skipped"), ("refused", "refused")):
            if counts.get(key):
                parts.append(f"{counts[key]} {label}")
        if len(urls) > limit:
            parts.append(f"only the first {limit} of {len(urls)} links were processed")
        await self.tg.send(cid, " · ".join(parts))

    async def handle_reply(self, cid: int, reply: dict, force: str | None,
                           preset: str | None, profile: str | None) -> bool:
        media = media_from_message(reply)
        urls = extract_message_urls(reply)
        if urls and (force or not media):
            cap = int(self.cfg.g("limits.max_urls_per_message", 10))
            for url in urls[:cap]:
                await self.submit(cid, url, force=force, preset=preset, profile=profile)
            if len(urls) > cap:
                await self.tg.send(cid, f"Only the first {cap} of {len(urls)} links were processed.")
            return True
        if media:
            return await self.handle_media(cid, media)
        if urls:
            cap = int(self.cfg.g("limits.max_urls_per_message", 10))
            for url in urls[:cap]:
                await self.submit(cid, url, force=force, preset=preset, profile=profile)
            if len(urls) > cap:
                await self.tg.send(cid, f"Only the first {cap} of {len(urls)} links were processed.")
            return True
        await self.tg.send(cid, "Nothing downloadable in that message.")
        return True

    # ================================================================ guest mode
    async def on_guest_message(self, m: dict) -> None:
        qid = m.get("guest_query_id")
        if not qid:
            return
        caller = (m.get("guest_bot_caller_user") or m.get("from") or {}).get("id")
        if caller != self.owner:
            self.ignored += 1
            await self.tg.answer_guest_query(qid, "Private bot.")
            return
        text = (m.get("text") or m.get("caption") or "").strip()
        force, preset, profile = parse_save_tokens(text)
        target = m.get("reply_to_message") or m
        urls = extract_message_urls(target)
        if urls and force is None and preset is None and profile is None:
            # Bare mention: don't guess — offer a picker in the private chat.
            url = urls[0]
            tok = self._pend("guest_pick", {"url": url})
            more = f" (+{len(urls) - 1} more)" if len(urls) > 1 else ""
            await self.tg.send(self.owner, f"🔗 Guest link{more}\n{redact_url(url)}\nWhat should I do with it?",
                               [[("🎬 Video", f"x:{tok}:ytdlp"), ("🎵 Audio", f"x:{tok}:audio"),
                                 ("📝 Subtitles", f"x:{tok}:subs")],
                                [("720p", f"x:{tok}:720p"), ("gallery-dl", f"x:{tok}:gallerydl"),
                                 ("Direct", f"x:{tok}:aria2")],
                                [("Cancel", f"x:{tok}:no")]])
            await self.tg.answer_guest_query(qid, "Check your private chat with the bot.")
            return
        if urls:
            cap = int(self.cfg.g("limits.max_urls_per_message", 10))
            statuses = []
            for url in urls[:cap]:
                statuses.append(await self.submit(self.owner, url, force=force, preset=preset, profile=profile))
            if any(s == "prompt" for s in statuses):
                await self.tg.answer_guest_query(qid, "Check your private chat with the bot.")
            elif any(s == "queued" for s in statuses):
                await self.tg.answer_guest_query(qid, "Queued. Details are in your private chat with the bot.")
            else:
                await self.tg.answer_guest_query(qid, "Nothing was queued. Details are in your private chat with the bot.")
            return
        media = media_from_message(target)
        if media:
            await self.handle_media(self.owner, media, allow_bundle=False)
            await self.tg.answer_guest_query(qid, "Queued. Details are in your private chat with the bot.")
            return
        await self.tg.answer_guest_query(qid, "Nothing downloadable in that message.")

    # ================================================================ inline mode (paused)
    # Kept for re-enable; handle() no longer routes inline_query updates here.
    async def on_inline_query(self, iq: dict) -> None:
        if (iq.get("from") or {}).get("id") != self.owner:
            await self.tg.answer_inline_query(iq["id"], [])
            return
        parsed = parse_inline_query(iq.get("query") or "")
        if not parsed["urls"]:
            await self.tg.answer_inline_query(iq["id"], [])
            return
        url = parsed["urls"][0]
        # Deterministic token: inline queries fire per keystroke, so reuse one
        # pending row per (url, method) instead of minting a row per keystroke.
        tok = hashlib.sha256(f"{url}|{parsed['force']}|{parsed['preset']}|{parsed['profile']}".encode()).hexdigest()[:12]
        self.db.pending_put(tok, "inline", {"url": url, "force": parsed["force"],
                                            "preset": parsed["preset"], "profile": parsed["profile"]})
        label = NAMES.get(parsed["force"] or "", "auto")
        result = {
            "type": "article", "id": tok,
            "title": f"Queue download ({label})",
            "description": redact_url(url),
            "input_message_content": {"message_text": "📥 Download requested"},
            "reply_markup": {"inline_keyboard": [[
                {"text": "Queue download", "callback_data": f"x:{tok}:yes"},
                {"text": "Cancel", "callback_data": f"x:{tok}:no"},
            ]]},
        }
        await self.tg.answer_inline_query(iq["id"], [result])

    def _pend(self, kind: str, payload: dict) -> str:
        tok = secrets.token_urlsafe(6)
        self.db.pending_put(tok, kind, payload)
        return tok

    async def on_callback(self, cq: dict) -> None:
        data, msg = cq.get("data", ""), cq.get("message") or {}
        cid, mid = msg.get("chat", {}).get("id"), msg.get("message_id")
        if data.startswith("h:"):  # /help topic buttons
            await self.tg.answer(cq["id"])
            topic = data[2:]
            if topic == "index":
                text, buttons = HELP_INDEX, help_keyboard()
            elif topic in HELP_TOPICS:
                text, buttons = help_topic_text(topic), help_back_keyboard()
            else:
                text, buttons = HELP_INDEX, help_keyboard()
            if cid and mid:
                try:
                    await self.tg.edit(cid, mid, text, buttons)
                except TelegramError:
                    pass
            elif cid:
                await self.tg.send(cid, text, buttons=buttons)
            return
        if data.startswith("v:"):  # view job detail from /queue or /status
            await self._on_view_callback(cq, cid, mid)
            return
        if data.startswith("q:"):  # /queue cancel-all confirm
            await self._on_queue_callback(cq, cid, mid)
            return
        if data.startswith("l:"):  # /limit speed/concurrency buttons
            await self._on_limit_callback(cq, cid, mid)
            return
        if data.startswith("u:"):  # cookie unpin buttons
            await self._on_cookie_callback(cq, cid, mid)
            return
        if data.startswith("s:"):  # /server panel buttons
            await self._on_server_callback(cq, cid, mid)
            return
        if data.startswith("p:"):  # /script picker buttons
            await self._on_script_callback(cq, cid, mid)
            return
        if data.startswith("b:"):  # browse job files from a job message
            await self._on_browse_callback(cq, cid, mid)
            return
        if data.startswith("j:"):  # job action buttons on status messages
            try:
                _p, jid_s, action = data.split(":", 2)
                jid = int(jid_s)
            except ValueError:
                await self.tg.answer(cq["id"])
                return
            if action == "cancel":
                text = await self.sched.cancel(jid)
            elif action == "pause":
                text = await self.sched.pause(jid)
            elif action == "resume":
                text = self.sched.resume(jid)
            elif action == "retry":
                text = self.sched.retry(jid)
            else:
                text = "unknown action"
            await self.tg.answer(cq["id"], text[:180])
            job = self.db.get(jid)
            if job and cid and mid:
                try:
                    await self.tg.edit(cid, mid, fmt_job(job), job_buttons(job))
                except TelegramError:
                    pass
            return
        if data.startswith("f:"):  # /files browser buttons
            await self.on_files_callback(cq, data)
            return
        try:
            _p, tok, choice = data.split(":", 2)
        except ValueError:
            await self.tg.answer(cq["id"])
            return
        got = self.db.pending_pop(tok)
        if not got:
            await self.tg.answer(cq["id"], "expired")
            return
        kind, p = got
        await self.tg.answer(cq["id"])
        inline_id = cq.get("inline_message_id")
        if kind == "inline":
            if choice == "no":
                if inline_id:
                    await self.tg.edit_inline(inline_id, "Cancelled.")
                return
            if inline_id:
                await self.tg.edit_inline(inline_id, "Queueing…")
            await self.submit(self.owner, p["url"], force=p["force"], preset=p["preset"], profile=p["profile"])
            if inline_id:
                await self.tg.edit_inline(inline_id, "Queued. Details are in your private chat with the bot.")
            return
        if choice == "no":
            if kind == "confirm":
                await self.tg.edit(cid, mid, redact(await self.sched.cancel(p["job_id"])))
            else:
                await self.tg.edit(cid, mid, "Cancelled.")
            return
        if kind == "guest_pick":
            labels = {"ytdlp": "Video", "audio": "Audio", "subs": "subtitles", "720p": "720p",
                      "gallerydl": "gallery-dl", "aria2": "Direct"}
            if not cid:
                return
            await self.tg.edit(cid, mid, f"OK: {labels.get(choice, choice)}")
            if choice == "subs":
                await self.c_script(cid, f"sub.py {p['url']}")
            else:
                mapping = {"ytdlp": ("ytdlp", None), "audio": ("ytdlp", "audio"),
                           "720p": ("ytdlp", "720p"), "gallerydl": ("gallerydl", None),
                           "aria2": ("aria2", None)}
                force, preset = mapping.get(choice, (None, None))
                await self.submit(cid, p["url"], force=force, preset=preset)
            return
        await self.tg.edit(cid, mid, f"OK: {choice}")
        if kind == "adapter":
            await self.submit(cid, p["url"], force=choice, preset=p["preset"], profile=p["profile"], options=p["options"])
        elif kind == "dup":
            await self.submit(cid, p["url"], force=p["adapter"], preset=p["preset"], profile=p["profile"],
                              options=p["options"], skip_dup=True)
        elif kind == "playlist":
            await self._enqueue(cid, p["url"], "ytdlp", p["preset"], p["profile"], {**p["options"], "playlist": choice})
        elif kind == "tgmedia":
            await self._enqueue_telegram(cid, p["media"])
        elif kind == "delete_trash":
            count, total = await asyncio.to_thread(empty_trash, self.cfg.path("downloads"))
            await self.tg.send(cid, f"🗑️ Trash emptied: {count} item(s), {human_bytes(total)} deleted.")
        elif kind == "confirm":
            job = self.db.get(p["job_id"])
            if job:
                self.db.update(job.id, options={**job.options, "confirmed": True})
                await self.tg.send(cid, self.sched.resume(job.id))

    # ================================================================ button callbacks (Batch 1+2 UX)
    def _job_detail_text(self, j: Job) -> str:
        ev = "\n".join(f"{time.strftime('%H:%M:%S', time.localtime(t))} {k}: {x}"
                       for t, k, x in self.db.events(j.id, 8))
        return fmt_job(j, True) + "\n\n" + ev

    async def _on_view_callback(self, cq: dict, cid: int | None, mid: int | None) -> None:
        await self.tg.answer(cq["id"])
        try:
            jid = int(cq["data"].split(":", 1)[1])
        except (ValueError, IndexError):
            return
        j = self.db.get(jid)
        if not j:
            await self.tg.answer(cq["id"], "No such job")
            return
        if cid and mid:
            try:
                await self.tg.edit(cid, mid, self._job_detail_text(j), job_buttons(j))
            except TelegramError:
                pass

    def _queue_view(self) -> tuple[str, list]:
        jobs = self.db.list({"queued", "downloading", "paused", "scanning"}, limit=30)
        if not jobs:
            return "Queue is empty.", []
        text = "\n\n".join(fmt_job(j) for j in jobs)
        buttons = [[(f"#{j.id}", f"v:{j.id}") for j in jobs[i:i + 5]]
                   for i in range(0, len(jobs), 5)]
        buttons.append([("🛑 Cancel all", "q:cancelall")])
        return text, buttons

    async def _on_queue_callback(self, cq: dict, cid: int | None, mid: int | None) -> None:
        data = cq["data"]
        await self.tg.answer(cq["id"])
        if not cid or not mid:
            return
        if data == "q:cancelall":
            await self.tg.edit(cid, mid, "Cancel all active jobs?",
                               [[("Yes, cancel all", "q:cancelall:yes"), ("No", "q:cancelall:no")]])
            return
        if data == "q:cancelall:yes":
            ids = [j.id for j in self.db.list({"queued", "downloading", "paused"}, limit=200)]
            for i in ids:
                await self.sched.cancel(i)
            await self.tg.edit(cid, mid, f"Cancelled {len(ids)} job(s)." if ids else "Nothing to cancel.")
            return
        if data == "q:cancelall:no":
            text, buttons = self._queue_view()
            await self.tg.edit(cid, mid, text, buttons)

    def _limit_text(self) -> str:
        cap = self.sched.speed_cap()
        return (f"speed cap: {human_bytes(cap) + '/s' if cap else 'off'} · "
                f"concurrency: {self.sched.max_jobs()}\nTap to change:")

    def _limit_buttons(self) -> list:
        return [[("Off", "l:speed:off"), ("500K", "l:speed:500K"), ("2M", "l:speed:2M"), ("5M", "l:speed:5M")],
                [("Jobs 1", "l:jobs:1"), ("Jobs 2", "l:jobs:2"), ("Jobs 3", "l:jobs:3"), ("Jobs 5", "l:jobs:5")]]

    async def _on_limit_callback(self, cq: dict, cid: int | None, mid: int | None) -> None:
        await self.tg.answer(cq["id"])
        parts = cq["data"].split(":")
        try:
            if len(parts) == 3 and parts[1] == "speed":
                cap = parse_rate(parts[2])
                self.db.meta_set("limit.speed", "off" if cap == 0 else parts[2])
                await self.sched.apply_speed()
            elif len(parts) == 3 and parts[1] == "jobs" and parts[2].isdigit() and 1 <= int(parts[2]) <= 10:
                self.db.meta_set("limit.jobs", parts[2])
                self.sched.wake.set()
            else:
                await self.tg.answer(cq["id"], "Invalid limit")
                return
        except ValueError:
            await self.tg.answer(cq["id"], "Invalid limit")
            return
        if cid and mid:
            try:
                await self.tg.edit(cid, mid, self._limit_text(), self._limit_buttons())
            except TelegramError:
                pass

    def _unpin_by_host(self, host: str) -> int:
        pins = self._cookie_pins()
        host = normalize_cookie_host(host)
        keep = {scope: pin for scope, pin in pins.items()
                if normalize_cookie_host(str(pin.get("host") or "")) != host}
        removed = len(pins) - len(keep)
        self._save_cookie_pins(keep)
        return removed

    def _cookie_pins_view(self) -> tuple[str, list | None]:
        pins = self._cookie_pins()
        if not pins:
            return "🍪 Cookie pins: none. Use cookie=<redacted>", None
        lines = ["🍪 Cookie pins"]
        buttons: list = []
        for scope in sorted(pins):
            pin = pins[scope]
            lines.append(f"• {cookie_scope_label(scope)} → {pin.get('selector')} (saved {pin.get('saved_at') or '?'})")
            host = pin.get("host") or scope.rsplit(":", 1)[-1]
            buttons.append([(f"Unpin {cookie_scope_label(scope)[:28]}", f"u:{host}")])
        buttons.append([("Unpin all", "u:all")])
        return "\n".join(lines), buttons

    async def _on_cookie_callback(self, cq: dict, cid: int | None, mid: int | None) -> None:
        data = cq["data"]
        await self.tg.answer(cq["id"])
        if not cid or not mid:
            return
        if data == "u:all":
            await self.tg.edit(cid, mid, "Unpin all cookie pins?",
                               [[("Yes, unpin all", "u:all:yes"), ("Keep pins", "u:all:no")]])
            return
        if data == "u:all:yes":
            removed = len(self._cookie_pins())
            self._save_cookie_pins({})
            await self.tg.edit(cid, mid, f"🍪 Cookie pins removed: {removed}")
            return
        if data == "u:all:no":
            text, buttons = self._cookie_pins_view()
            await self.tg.edit(cid, mid, text, buttons)
            return
        host = data[2:]
        removed = self._unpin_by_host(host)
        await self.tg.answer(cq["id"], f"Removed {removed} pin(s)" if removed else "No pin for that host")
        text, buttons = self._cookie_pins_view()
        await self.tg.edit(cid, mid, text, buttons)

    def _server_buttons(self) -> list:
        return [[("📋 Logs", "s:logs"), ("💾 Disk", "s:disk")],
                [("❤️ Health", "s:health"), ("ℹ️ Info", "s:info")],
                [("📜 Rules", "s:rules"), ("🔄 Update", "s:update")]]

    async def _on_server_callback(self, cq: dict, cid: int | None, mid: int | None) -> None:
        data = cq["data"]
        await self.tg.answer(cq["id"])
        if not cid:
            return
        actions = {"logs": self.c_logs, "disk": self.c_disk, "health": self.c_health,
                   "info": self.c_info, "rules": self.c_rules}
        if data[2:] in actions:
            await actions[data[2:]](cid, "")
            return
        if not mid:
            return
        if data == "s:update":
            await self.tg.edit(cid, mid, "Run the pinned yt-dlp updater?",
                               [[("Yes, run update", "s:update:yes"), ("No", "s:panel")]])
            return
        if data == "s:update:yes":
            await self.tg.edit(cid, mid, "🔄 Update requested (pinned updater only)…")
            await self.c_update(cid, "")
            await self.tg.edit(cid, mid, "🛠️ Server\nTap a check:", self._server_buttons())
            return
        if data == "s:panel":
            await self.tg.edit(cid, mid, "🛠️ Server\nTap a check:", self._server_buttons())

    def _take_script_pick(self) -> dict | None:
        if not self.db:
            return None
        raw = self.db.meta_get("script_pick")
        if not raw:
            return None
        self.db.meta_set("script_pick", None)  # one-shot: a pick is consumed or expired
        try:
            pick = json.loads(raw)
        except ValueError:
            return None
        if not isinstance(pick, dict) or pick.get("expires", 0) < time.time():
            return None
        if pick.get("script") not in getattr(self.cfg, "scripts", {}):
            return None
        return pick

    async def _on_script_callback(self, cq: dict, cid: int | None, mid: int | None) -> None:
        data = cq["data"]
        await self.tg.answer(cq["id"])
        parts = data.split(":")
        if len(parts) >= 2 and parts[1] == "cancel":
            self.db.meta_set("script_pick", None)
            if cid and mid:
                await self.tg.edit(cid, mid, "Script picker cancelled.")
            return
        name = parts[1] if len(parts) >= 2 else ""
        if name not in getattr(self.cfg, "scripts", {}):
            await self.tg.answer(cq["id"], "Unknown script")
            return
        if name == "sub.py" and len(parts) == 2:
            if cid and mid:
                await self.tg.edit(cid, mid, "sub.py — pick an option, then send the URL:",
                                   [[("English (default)", "p:sub.py:en"), ("List languages", "p:sub.py:list")],
                                    [("Last 10 videos", "p:sub.py:last10"), ("Last 100 videos", "p:sub.py:last100")],
                                    [("Cancel", "p:cancel")]])
            return
        args: list[str] = []
        if len(parts) == 3:
            opt = parts[2]
            if opt == "en":
                args = []
            elif opt == "list":
                args = ["list"]
            elif opt in ("last10", "last100"):
                args = [opt]
            else:
                return
        self.db.meta_set("script_pick", json.dumps(
            {"script": name, "args": args, "expires": int(time.time()) + 900}))
        label = f"{name} {' '.join(args)}".strip()
        text = f"Send a URL for {label} — I'll run it when you send the link."
        if cid and mid:
            await self.tg.edit(cid, mid, text, [[("Cancel", "p:cancel")]])
        elif cid:
            await self.tg.send(cid, text)

    async def _on_browse_callback(self, cq: dict, cid: int | None, mid: int | None) -> None:
        await self.tg.answer(cq["id"])
        try:
            jid = int(cq["data"].split(":", 1)[1])
        except (ValueError, IndexError):
            return
        if cid:
            await self.c_files(cid, str(jid))

    # ================================================================ explicit commands
    def _split(self, args: str) -> tuple[str | None, list[str]]:
        m = URL_RE.search(args)
        if not m:
            return None, args.split()
        rest = (args[:m.start()] + " " + args[m.end():]).split()
        return m.group(0).rstrip(").,;]>"), rest

    def _split_multi(self, args: str) -> tuple[list[str], list[str]]:
        return extract_urls(args), URL_RE.sub(" ", args).split()

    async def _submit_many(self, cid: int, urls: list[str], **kw: Any) -> None:
        cap = int(self.cfg.g("limits.max_urls_per_message", 10))
        for url in urls[:cap]:
            await self.submit(cid, url, **kw)
        if len(urls) > cap:
            await self.tg.send(cid, f"Only the first {cap} of {len(urls)} links were processed.")

    def _tokens(self, rest: list[str]) -> tuple[str | None, str | None, str | None]:
        preset = profile = cookie = None
        for t in rest:
            if t.startswith("p=") or t.startswith("profile="):
                profile = t.split("=", 1)[1]
            elif t.startswith("cookie="):
                cookie = t.split("=", 1)[1]
            else:
                preset = t
        return preset, profile, cookie

    def _cookie_pins(self) -> dict[str, dict[str, Any]]:
        if not self.db or not hasattr(self.db, "meta_get"):
            return {}
        try:
            raw = self.db.meta_get("cookie_pins", "{}") or "{}"
            pins = json.loads(raw)
        except Exception:  # noqa: BLE001 - corrupt pin state must not break intake
            return {}
        return pins if isinstance(pins, dict) else {}

    def _save_cookie_pins(self, pins: dict[str, dict[str, Any]]) -> None:
        if not self.db or not hasattr(self.db, "meta_set"):
            return
        self.db.meta_set("cookie_pins", json.dumps(pins, sort_keys=True) if pins else None)

    def _pin_for(self, adapter: str, url: str | None, script: str | None = None) -> tuple[str, dict[str, Any]] | None:
        scope = cookie_scope(adapter, url, script)
        if not scope:
            return None
        pin = self._cookie_pins().get(scope)
        return (scope, pin) if isinstance(pin, dict) and pin.get("selector") else None

    def _remember_cookie_pin(self, adapter: str, url: str | None, options: dict) -> None:
        if not options.get("cookie_explicit") or not options.get("cookie_selector"):
            return
        scope = cookie_scope(adapter, url, options.get("script"))
        if not scope:
            return
        selector = str(options["cookie_selector"])
        site, _, profile = selector.partition("/")
        pins = self._cookie_pins()
        pins[scope] = {
            "selector": selector,
            "site": site,
            "profile": profile,
            "host": normalize_cookie_host(url),
            "adapter": adapter,
            "script": options.get("script"),
            "saved_at": options.get("cookie_saved_at"),
            "updated_at": int(time.time()),
        }
        self._save_cookie_pins(pins)

    def _cookie_report(self, adapter: str, profile: str | None, options: dict, url: str | None = None) -> str:
        selector = options.get("cookie_selector")
        source = options.get("cookie_source")
        if selector:
            if source == "pin":
                return f"🍪 Cookie: {selector} · pinned for {cookie_scope_label(options.get('cookie_scope'))}"
            scope = cookie_scope(adapter, url or options.get("cookie_url"), options.get("script"))
            pinned = f" · pinned for {cookie_scope_label(scope)}" if scope else ""
            return f"🍪 Cookie: {selector} · explicit cookie= override{pinned}"
        jar = self.cfg.profile_cookie_jar(profile) if profile and hasattr(self.cfg, "profile_cookie_jar") else None
        if jar:
            how = "explicit profile" if source == "profile" else "domain-rule profile"
            return f"🍪 Cookie: {jar[0]}/{jar[1]} · {how} {profile}"
        static = self.cfg.profile_cookies(profile) if profile and hasattr(self.cfg, "profile_cookies") else None
        if static:
            how = "explicit profile" if source == "profile" else "domain-rule profile"
            return f"🍪 Cookie: static profile cookies · {how} {profile}"
        return "🍪 Cookie: none"

    async def _validate_cookie_selector(self, selector: str) -> dict[str, str]:
        jar = CookieJar(self.cfg)
        entry = await jar.resolve_entry(selector)
        path, temporary = await jar.cookie_path(None, "pin-check", selector=f"{entry['site']}/{entry['profile']}")
        jar.cleanup(path, temporary)
        return entry

    async def _cookie_options(self, cid: int, cookie: str | None) -> dict | None:
        if not cookie:
            return {}
        try:
            entry = await self._validate_cookie_selector(cookie)
        except CookieJarError as e:
            await self.tg.send(cid, f"🚫 {e}")
            return None
        return {
            "cookie_selector": f"{entry['site']}/{entry['profile']}",
            "cookie_source": "explicit",
            "cookie_explicit": True,
            "cookie_saved_at": entry.get("saved_at"),
        }

    async def c_ytdlp(self, cid: int, args: str) -> None:
        urls, rest = self._split_multi(args)
        if not urls:
            await self.tg.send(cid, "Usage: /ytdlp <url> [preset] [p=profile]")
            return
        preset, profile, cookie = self._tokens(rest)
        presets = self.cfg.g("ytdlp.presets", {})
        if preset and preset not in presets:
            await self.tg.send(cid, f"Unknown preset '{preset}'. Known: {', '.join(sorted(presets))}")
            return
        options = await self._cookie_options(cid, cookie)
        if options is None:
            return
        await self._submit_many(cid, urls, force="ytdlp", preset=preset, profile=profile, options=options)

    async def c_aria2c(self, cid: int, args: str) -> None:
        urls, rest = self._split_multi(args)
        urls = [u for u in urls if not is_magnet(u)]
        if not urls:
            await self.tg.send(cid, "Usage: /aria2c <http(s) url>  (magnets: just send the link)")
            return
        _preset, profile, cookie = self._tokens(rest)
        options = await self._cookie_options(cid, cookie)
        if options is None:
            return
        await self._submit_many(cid, urls, force="aria2", profile=profile, options=options)

    async def c_gdl(self, cid: int, args: str) -> None:
        urls, rest = self._split_multi(args)
        urls = [u for u in urls if not is_magnet(u)]
        if not urls:
            await self.tg.send(cid, "Usage: /gdl <url> [p=profile]")
            return
        _preset, profile, cookie = self._tokens(rest)
        options = await self._cookie_options(cid, cookie)
        if options is None:
            return
        await self._submit_many(cid, urls, force="gallerydl", profile=profile, options=options)

    async def c_script(self, cid: int, args: str) -> None:
        names = sorted(self.cfg.scripts)
        if not args:
            buttons = [[(n, f"p:{n}")] for n in names]
            await self.tg.send(cid, "Registered scripts — tap one, then send its URL:\n" +
                               ("\n".join("• " + n for n in names) or "(none; see scripts.toml)"),
                               buttons=buttons or None)
            return
        url, rest = self._split(args)
        _preset, profile, cookie = self._tokens(rest)
        name = next((t for t in rest if not t.startswith(("p=", "profile=", "cookie="))), args.split()[0]).strip()
        if name not in self.cfg.scripts:
            await self.tg.send(cid, f"'{name}' is not a registered script.\n" + "\n".join("• " + n for n in names))
            return
        entry = self.cfg.scripts[name]
        script_args: list[str] = []
        seen_name = False
        for t in rest:
            if t.startswith(("p=", "profile=", "cookie=")):
                continue
            if not seen_name and t == name:
                seen_name = True
                continue
            script_args.append(t)
        if script_args and not entry.get("user_args"):
            await self.tg.send(cid, f"/script {name} does not accept extra arguments.")
            return
        if len(script_args) > 4 or any(len(t) > 64 or "\x00" in t for t in script_args):
            await self.tg.send(cid, "Script arguments are too long.")
            return
        if entry.get("needs_url", True):
            if not url:
                await self.tg.send(cid, f"/script {name} needs a URL.")
                return
            try:
                await ssrf.check_url(url)
            except ssrf.SSRFError as e:
                await self.tg.send(cid, f"🚫 Refused: {e}")
                return
        options = await self._cookie_options(cid, cookie)
        if options is None:
            return
        if options.get("cookie_selector"):
            options.setdefault("cookie_source", "explicit")
        elif profile is not None:
            options["cookie_source"] = "profile"
        elif url:
            pin = self._pin_for("script", url, name)
            if pin:
                scope, record = pin
                try:
                    entry = await self._validate_cookie_selector(str(record["selector"]))
                except CookieJarError as e:
                    await self.tg.send(cid, f"🚫 Pinned cookie unavailable for {cookie_scope_label(scope)}: {e}")
                    return
                options.update({
                    "cookie_selector": f"{entry['site']}/{entry['profile']}",
                    "cookie_source": "pin",
                    "cookie_scope": scope,
                    "cookie_saved_at": entry.get("saved_at"),
                })
            else:
                rule = match_rule((urlsplit(url).hostname or "").lower(), self.cfg.rules)
                if rule and rule.get("profile"):
                    profile = rule.get("profile")
                    options["cookie_source"] = "rule"
                else:
                    options["cookie_source"] = "none"
        else:
            options["cookie_source"] = "none"
        script_options: dict[str, Any] = {"script": name}
        if script_args:
            script_options["script_args"] = script_args
        script_options.update(options)
        await self._enqueue(cid, url or f"script://{name}", "script", None, profile, script_options)

    async def c_movetopc(self, cid: int, args: str) -> None:
        """One-command migration: enqueue movetopc.py (clean jobs -> PC, verify, delete)."""
        if "movetopc.py" not in self.cfg.scripts:
            await self.tg.send(cid, "movetopc.py is not registered on the server yet.")
            return
        toks = (args or "").split()
        script_args: list[str] = []
        for tok in toks:
            if tok in ("dry", "check"):
                script_args.append("dry")
            elif tok.startswith("only:") and len(tok) <= 80:
                script_args.append(tok)
            else:
                await self.tg.send(cid, "Usage: /movetopc [dry] [only:<job-folder>]")
                return
        options: dict[str, Any] = {"script": "movetopc.py"}
        if script_args:
            options["script_args"] = script_args
        await self._enqueue(cid, "script://movetopc.py", "script", None, None, options)

    # ================================================================ management commands
    async def c_help(self, cid: int, a: str) -> None:
        key = help_topic_key(a)
        if not a:
            await self.tg.send(cid, HELP_INDEX, buttons=help_keyboard())
            return
        if key is None:
            await self.tg.send(cid, f"Unknown help topic: {a.strip().split()[0]}\n\n{HELP_INDEX}",
                               buttons=help_keyboard())
            return
        await self.tg.send(cid, help_topic_text(key), buttons=help_back_keyboard())

    async def c_queue(self, cid: int, _a: str) -> None:
        text, buttons = self._queue_view()
        await self.tg.send(cid, text, buttons=buttons or None)

    async def c_status(self, cid: int, a: str) -> None:
        if not a.strip().isdigit():
            jobs = self.db.list(limit=8)
            buttons = [[(f"#{j.id}", f"v:{j.id}") for j in jobs[i:i + 4]]
                       for i in range(0, len(jobs), 4)]
            await self.tg.send(cid, "\n\n".join(fmt_job(j) for j in jobs) or "No jobs yet.",
                               buttons=buttons or None)
            return
        j = self.db.get(int(a))
        if not j:
            await self.tg.send(cid, "No such job.")
            return
        await self.tg.send(cid, self._job_detail_text(j), job_buttons(j))

    async def _ids(self, cid: int, a: str, verb: str) -> list[int] | None:
        a = a.strip()
        if a.isdigit():
            return [int(a)]
        await self.tg.send(cid, f"Usage: /{verb} <id>")
        return None

    async def c_cancel(self, cid: int, a: str) -> None:
        if a.strip().lower() == "all":
            ids = [j.id for j in self.db.list({"queued", "downloading", "paused"}, limit=200)]
            res = [await self.sched.cancel(i) for i in ids]
            await self.tg.send(cid, f"Cancelled {len(ids)} job(s)." if ids else "Nothing to cancel.")
            return
        ids = await self._ids(cid, a, "cancel")
        if ids:
            await self.tg.send(cid, await self.sched.cancel(ids[0]))

    async def c_pause(self, cid: int, a: str) -> None:
        ids = await self._ids(cid, a, "pause")
        if ids:
            await self.tg.send(cid, await self.sched.pause(ids[0]))

    async def c_resume(self, cid: int, a: str) -> None:
        ids = await self._ids(cid, a, "resume")
        if ids:
            await self.tg.send(cid, self.sched.resume(ids[0]))

    async def c_retry(self, cid: int, a: str) -> None:
        ids = await self._ids(cid, a, "retry")
        if ids:
            await self.tg.send(cid, self.sched.retry(ids[0]))

    async def c_logs(self, cid: int, a: str) -> None:
        if a.strip().isdigit():
            ev = self.db.events(int(a), 25)
            txt = "\n".join(f"{time.strftime('%m-%d %H:%M:%S', time.localtime(t))} {k}: {x}" for t, k, x in ev)
            await self.tg.send(cid, txt or "No events for that job.")
            return
        logf = self.cfg.path("logs") / "dlbot.log"
        lines = logf.read_text(errors="replace").splitlines()[-25:] if logf.exists() else []
        await self.tg.send(cid, "\n".join(lines) or "Log is empty.")  # redacted again inside tg.send

    async def c_delete(self, cid: int, _a: str) -> None:
        """Empty downloads/trash only (folders /movetopc verified and parked there)."""
        from .adapters.base import dir_size
        root = self.cfg.path("downloads")
        entries = trash_entries(root)
        if not entries:
            await self.tg.send(cid, "🗑️ Trash is empty. Only folders /movetopc already moved to the PC land in trash/.")
            return
        lines = []
        total = 0
        for entry in entries[:20]:
            size = entry.lstat().st_size if entry.is_symlink() or entry.is_file() else await asyncio.to_thread(dir_size, entry)
            total += size
            lines.append(f"• {entry.name} ({human_bytes(size)})")
        if len(entries) > 20:
            lines.append(f"…and {len(entries) - 20} more")
        tok = self._pend("delete_trash", {})
        await self.tg.send(cid, "🗑️ Delete everything in trash/? These were already moved to the PC.\n"
                           + "\n".join(lines),
                           [[("Delete trash", f"x:{tok}:yes"), ("Cancel", f"x:{tok}:no")]])

    async def c_disk(self, cid: int, _a: str) -> None:
        d = self.cfg.path("downloads")
        du = shutil.disk_usage(d)
        sizes = []
        for p in d.iterdir():
            if p.is_dir():
                from .adapters.base import dir_size
                sizes.append((await asyncio.to_thread(dir_size, p), p.name))
        sizes.sort(reverse=True)
        lines = [f"💾 {human_bytes(du.free)} free of {human_bytes(du.total)}  (floor {self.cfg.g('downloads.min_free_gb')} GB)"]
        lines += [f"{human_bytes(s):>9}  {n}" for s, n in sizes[:6]]
        buttons = []
        for _s, n in sizes[:6]:
            prefix = n.split("-", 1)[0]
            if prefix.isdigit() and self.db.get(int(prefix)) is not None:
                buttons.append([(f"📂 #{prefix}", f"b:{prefix}")])
        await self.tg.send(cid, "\n".join(lines), buttons=buttons or None)

    # ================================================================ /files browser
    def _files_cfg(self) -> tuple[int, int, int]:
        return (int(self.cfg.g("files.page_size", 10)),
                int(self.cfg.g("files.max_send_bytes", 49_000_000)),
                int(self.cfg.g("files.session_ttl_seconds", 3600)))

    def _files_session(self, tok: str) -> dict | None:
        got = self.db.pending_get(tok, max_age=self._files_cfg()[2])
        if not got or got[0] != "files":
            return None
        return got[1]

    def _files_render(self, sess: dict, tok: str) -> tuple[str, list, list[Entry]]:
        page_size, max_bytes, _ttl = self._files_cfg()
        root = self.cfg.path("downloads")
        try:
            entries = list_entries(root, sess["dir"])
        except FileBrowserError:
            sess["dir"], sess["page"] = "", 0  # directory vanished: fall back to root
            entries = list_entries(root, "")
        page_entries, page, pages = paginate(entries, int(sess.get("page", 0)), page_size)
        sess["page"] = page
        text = f"📂 {breadcrumb(sess['dir'])}\n{len(entries)} item(s)"
        if pages > 1:
            text += f" · page {page + 1}/{pages}"
        if not entries:
            text += "\n(empty)"
        buttons: list = []
        for i, e in enumerate(page_entries):
            if e.is_dir:
                label = f"📁 {truncate_label(e.name)}"
            elif e.partial:
                label = f"⏳ {truncate_label(e.name)} · {human_bytes(e.size)}"
            elif (e.size or 0) > max_bytes:
                label = f"🚫 {truncate_label(e.name)} · {human_bytes(e.size)}"
            else:
                label = f"📄 {truncate_label(e.name)} · {human_bytes(e.size)}"
            buttons.append([(label, f"f:{tok}:o:{i}")])
        nav: list = []
        if page > 0:
            nav.append(("⬅️", f"f:{tok}:p:{page - 1}"))
        if pages > 1:
            nav.append((f"{page + 1}/{pages}", f"f:{tok}:n"))
        if page < pages - 1:
            nav.append(("➡️", f"f:{tok}:p:{page + 1}"))
        if nav:
            buttons.append(nav)
        nav2: list = []
        if sess["dir"]:
            nav2 += [("⬆️ Up", f"f:{tok}:u"), ("🏠 Root", f"f:{tok}:r")]
        nav2.append(("✖️ Close", f"f:{tok}:q"))
        buttons.append(nav2)
        return text, buttons, page_entries

    def _files_detail(self, sess: dict, tok: str, rel: str) -> tuple[str, list]:
        _page_size, max_bytes, _ttl = self._files_cfg()
        root = self.cfg.path("downloads")
        p = resolve_inside(root, rel)
        if p is None or not p.is_file():
            raise FileBrowserError("file not found")
        st = p.stat()
        sess["file"] = rel
        lines = [f"📄 {p.name}", f"size: {human_bytes(st.st_size)}",
                 f"modified: {fmt_mtime(st.st_mtime)}", f"path: {breadcrumb(rel)}"]
        buttons: list = []
        try:
            check_sendable(root, rel, max_bytes)
            buttons.append([("⬇️ Download", f"f:{tok}:s")])
        except TooBig as e:
            limit_mb = f"{max_bytes / 1_000_000:g}"
            lines.append(f"🚫 Can't send: {human_bytes(e.size)} — file size must be less than {limit_mb} MB")
        except FileBrowserError as e:
            lines.append(f"🚫 {e}")
        buttons.append([("⬅️ Back", f"f:{tok}:b")])
        return "\n".join(lines), buttons

    async def _files_show(self, cid: int, mid: int | None, sess: dict, tok: str,
                          detail_rel: str | None = None) -> None:
        if detail_rel is not None:
            text, buttons = self._files_detail(sess, tok, detail_rel)
        else:
            text, buttons, page_entries = self._files_render(sess, tok)
            sess["entries"] = [e.rel for e in page_entries]
        self.db.pending_put(tok, "files", sess)
        if mid is None:
            await self.tg.send(cid, text, buttons)
        else:
            try:
                await self.tg.edit(cid, mid, text, buttons)
            except TelegramError:
                pass

    async def c_files(self, cid: int, arg: str) -> None:
        root = self.cfg.path("downloads")
        rel = ""
        arg = arg.strip()
        if arg:
            if not arg.isdigit():
                await self.tg.send(cid, "Usage: /files [job-id]")
                return
            try:
                match = next((e for e in list_entries(root, "")
                              if e.is_dir and e.name.startswith(arg + "-")), None)
            except FileBrowserError as e:
                await self.tg.send(cid, f"🚫 {e}")
                return
            if match is None:
                await self.tg.send(cid, f"No job folder for #{arg}.")
                return
            rel = match.rel
        tok = secrets.token_urlsafe(9)
        sess = {"dir": rel, "page": 0, "entries": [], "chat": cid, "file": None}
        await self._files_show(cid, None, sess, tok)

    async def on_files_callback(self, cq: dict, data: str) -> None:
        msg = cq.get("message") or {}
        cid, mid = msg.get("chat", {}).get("id"), msg.get("message_id")
        parts = data.split(":")
        if len(parts) < 3 or not cid or not mid:
            await self.tg.answer(cq["id"])
            return
        tok, action = parts[1], parts[2]
        arg = parts[3] if len(parts) > 3 else ""
        sess = self._files_session(tok)
        if sess is None or sess.get("chat") != cid:
            await self.tg.answer(cq["id"], "Menu expired — run /files again")
            return
        root = self.cfg.path("downloads")
        if action == "n":
            await self.tg.answer(cq["id"])
            return
        if action == "q":
            self.db.pending_delete(tok)
            await self.tg.answer(cq["id"])
            await self.tg.delete(cid, mid)
            return
        if action == "x":
            if self._upload_task and not self._upload_task.done() and self._upload_tok == tok:
                self._upload_task.cancel()
                await self.tg.answer(cq["id"], "Cancelling…")
            else:
                await self.tg.answer(cq["id"])
            return
        if action == "p":
            try:
                sess["page"] = int(arg)
            except ValueError:
                await self.tg.answer(cq["id"])
                return
            await self.tg.answer(cq["id"])
            await self._files_show(cid, mid, sess, tok)
            return
        if action == "r":
            sess["dir"], sess["page"] = "", 0
            await self.tg.answer(cq["id"])
            await self._files_show(cid, mid, sess, tok)
            return
        if action == "u":
            sess["dir"] = sess["dir"].rsplit("/", 1)[0] if "/" in sess["dir"] else ""
            sess["page"] = 0
            await self.tg.answer(cq["id"])
            await self._files_show(cid, mid, sess, tok)
            return
        if action == "b":
            await self.tg.answer(cq["id"])
            await self._files_show(cid, mid, sess, tok)
            return
        if action == "o":
            try:
                rel = sess["entries"][int(arg)]
            except (ValueError, IndexError, KeyError):
                await self.tg.answer(cq["id"], "List changed")
                await self._files_show(cid, mid, sess, tok)
                return
            p = resolve_inside(root, rel)
            if p is None or not p.exists():
                await self.tg.answer(cq["id"], "Gone — list refreshed")
                await self._files_show(cid, mid, sess, tok)
                return
            await self.tg.answer(cq["id"])
            if p.is_dir():
                sess["dir"], sess["page"] = rel, 0
                await self._files_show(cid, mid, sess, tok)
            else:
                try:
                    await self._files_show(cid, mid, sess, tok, detail_rel=rel)
                except FileBrowserError:
                    await self._files_show(cid, mid, sess, tok)
            return
        if action == "s":
            rel = sess.get("file")
            if not rel:
                await self.tg.answer(cq["id"], "Menu expired — run /files again")
                return
            if self._upload_task and not self._upload_task.done():
                await self.tg.answer(cq["id"], "An upload is already running")
                return
            _page_size, max_bytes, _ttl = self._files_cfg()
            try:
                path, size = check_sendable(root, rel, max_bytes)
            except TooBig as e:
                await self.tg.answer(cq["id"], f"Too big: {human_bytes(e.size)}")
                await self._files_show(cid, mid, sess, tok, detail_rel=rel)
                return
            except FileBrowserError as e:
                await self.tg.answer(cq["id"], str(e))
                await self._files_show(cid, mid, sess, tok)
                return
            await self.tg.answer(cq["id"], "Uploading…")
            self._upload_tok = tok
            self._upload_task = asyncio.create_task(self._files_upload(cid, mid, tok, path, size, rel))
            return
        await self.tg.answer(cq["id"])

    async def _files_upload(self, cid: int, mid: int, tok: str, path: Path, size: int, rel: str) -> None:
        name = path.name
        back = [[("📂 Back to files", f"f:{tok}:b")]]
        try:
            await self.tg.edit(cid, mid, f"⬆️ Uploading {name} ({human_bytes(size)})…",
                               [[("✖️ Cancel", f"f:{tok}:x")]])
            timeout = min(1800.0, 60 + size / 32768)
            try:
                await self.tg.send_document(cid, path, caption=f"📄 {name}", timeout=timeout)
            except TelegramError as e:
                if e.retry_after and e.retry_after <= 180:
                    await asyncio.sleep(e.retry_after)
                    await self.tg.send_document(cid, path, caption=f"📄 {name}", timeout=timeout)
                else:
                    raise
            log.info("file sent: %s (%d bytes)", rel, size)
            await self.tg.edit(cid, mid, f"✅ Sent {name} ({human_bytes(size)})", back)
        except asyncio.CancelledError:
            log.info("file upload cancelled: %s", rel)
            try:
                await self.tg.edit(cid, mid, "🛑 Upload cancelled", back)
            except TelegramError:
                pass
        except TelegramError as e:
            log.warning("file upload failed: %s: %s", rel, e)
            try:
                await self.tg.edit(cid, mid, f"❌ Upload failed: {e}", back)
            except TelegramError:
                pass
        finally:
            if self._upload_tok == tok:
                self._upload_task, self._upload_tok = None, None

    async def c_health(self, cid: int, _a: str) -> None:
        rows: list[str] = []

        def row(ok: bool | None, name: str, detail: str = "") -> None:
            rows.append(f"{'✅' if ok else '➖' if ok is None else '❌'} {name} {detail}".rstrip())

        for key in ("aria2", "torrent"):
            ad = self.adapters.get(key)
            if key == "torrent" and not self.cfg.g("torrent.enabled", False):
                row(None, "torrent RPC + VPN", "(disabled: no VPN credentials)")
                continue
            if ad is not None:
                ok, msg = await ad.health()
                row(ok, f"{key} RPC", msg)
        if self.cfg.g("torrent.enabled", False):
            row(await self.sched.vpn_ok(), "VPN tunnel")
        free = self.sched.free_bytes()
        row(free > float(self.cfg.g("downloads.min_free_gb", 3.0)) * 1024**3, "disk", f"{human_bytes(free)} free")
        try:
            self.db.c.execute("SELECT 1").fetchone()
            row(True, "database")
        except Exception:  # noqa: BLE001
            row(False, "database")
        row(shutil.which("ffmpeg") is not None, "ffmpeg")
        row(True, "yt-dlp", await self.adapters["ytdlp"].version())
        lb = self.db.meta_get("last_backup")
        age = (time.time() - float(lb)) / 3600 if lb else None
        row(age is not None and age < 36, "last backup", f"{age:.0f} h ago" if age is not None else "never")
        await self.tg.send(cid, "\n".join(rows))

    async def c_server(self, cid: int, _a: str) -> None:
        await self.tg.send(cid, "🛠️ Server\nTap a check:", buttons=self._server_buttons())

    async def c_info(self, cid: int, _a: str) -> None:
        env = clean_env(self.cfg)
        rc, out = await capture(["ffmpeg", "-version"], cwd=self.cfg.path("state"), env=env, timeout=8)
        ff = out.decode().splitlines()[0].split()[2] if rc == 0 and out else "missing"
        up = int(time.time() - self.started)
        lines = [f"dlbot · up {up // 3600}h{up % 3600 // 60:02d}m · python {sys.version.split()[0]}",
                 f"yt-dlp {await self.adapters['ytdlp'].version()} · gallery-dl {await self.adapters['gallerydl'].version()}",
                 f"aria2: {await self.adapters['aria2'].version()} · ffmpeg {ff}",
                 f"torrent: {'enabled' if self.cfg.g('torrent.enabled', False) else 'disabled (no VPN credentials)'}",
                 f"limits: jobs {self.sched.max_jobs()} · speed {human_bytes(self.sched.speed_cap()) + '/s' if self.sched.speed_cap() else 'off'}",
                 f"ignored messages from others: {self.ignored}"]
        await self.tg.send(cid, "\n".join(lines))

    async def c_limit(self, cid: int, a: str) -> None:
        t = a.split()
        try:
            if not t:
                await self.tg.send(cid, self._limit_text(), buttons=self._limit_buttons())
            elif t[0].lower() == "jobs" and len(t) == 2 and t[1].isdigit() and 1 <= int(t[1]) <= 10:
                self.db.meta_set("limit.jobs", t[1])
                self.sched.wake.set()
                await self.tg.send(cid, f"concurrency set to {t[1]}")
            else:
                cap = parse_rate(t[0])
                self.db.meta_set("limit.speed", "off" if cap == 0 else t[0])
                await self.sched.apply_speed()
                await self.tg.send(cid, "speed cap: " + (human_bytes(cap) + "/s (aria2 now; yt-dlp/gallery-dl from the next job)" if cap else "off"))
        except ValueError:
            await self.tg.send(cid, "Usage: /limit [2M|500K|off] or /limit jobs <1-10>")

    async def c_rules(self, cid: int, _a: str) -> None:
        if not self.cfg.rules:
            await self.tg.send(cid, "No domain rules (rules.toml).")
            return
        lines = [f"{r.get('domain')} → {r.get('adapter')}" + (f" preset={r['preset']}" if r.get("preset") else "") +
                 (f" profile={r['profile']}" if r.get("profile") else "") for r in self.cfg.rules]
        await self.tg.send(cid, "Domain rules (read-only):\n" + "\n".join(lines))

    async def c_cookie(self, cid: int, a: str) -> None:
        parts = a.split()
        if parts[:1] == ["pins"]:
            text, buttons = self._cookie_pins_view()
            await self.tg.send(cid, text, buttons=buttons)
            return
        if parts[:1] == ["unpin"]:
            if len(parts) != 2:
                await self.tg.send(cid, "Usage: /cookie unpin <host|all>")
                return
            pins = self._cookie_pins()
            target = parts[1].lower()
            if target == "all":
                removed = len(pins)
                pins = {}
            else:
                host = normalize_cookie_host(target)
                keep = {scope: pin for scope, pin in pins.items()
                        if scope != target and normalize_cookie_host(str(pin.get("host") or "")) != host}
                removed = len(pins) - len(keep)
                pins = keep
            self._save_cookie_pins(pins)
            await self.tg.send(cid, f"🍪 Cookie pins removed: {removed}")
            return
        if parts not in ([], ["list"]):
            await self.tg.send(cid, "Usage: /cookie list · /cookie pins · /cookie unpin <host|all>")
            return
        try:
            entries = await CookieJar(self.cfg).list_entries()
        except CookieJarError as e:
            await self.tg.send(cid, f"🚫 Cookie jar unavailable: {e}")
            return
        pins = self._cookie_pins()
        if not entries and not pins:
            await self.tg.send(cid, "🍪 Cookie jar is empty. Send a Cookie Master Bot encrypted bundle .json to import cookies.")
            return
        lines = ["🍪 Cookies"]
        if not entries:
            lines.append("Cookie jar is empty. Send a Cookie Master Bot encrypted bundle .json to import cookies.")
        for e in entries:
            selector = f"{e['site']}/{e['profile']}"
            used_by = [name for name in getattr(self.cfg, "profiles", {}) if self.cfg.profile_cookie_jar(name) == (e["site"], e["profile"])]
            pinned = [cookie_scope_label(scope) for scope, pin in sorted(pins.items()) if pin.get("selector") == selector]
            suffix = f" · used by {', '.join(sorted(used_by))}" if used_by else ""
            if pinned:
                suffix += f" · pinned for {', '.join(pinned)}"
            lines.append(f"• {e['site']} / {e['profile']} (id {e['id']}, saved {e['saved_at']}){suffix}")
        if pins:
            lines.append("Pins:")
            for scope in sorted(pins):
                lines.append(f"• {cookie_scope_label(scope)} → {pins[scope].get('selector')}")
        else:
            lines.append("Pins: none")
        _text, buttons = self._cookie_pins_view()
        await self.tg.send(cid, "\n".join(lines), buttons=buttons if pins else None)

    async def c_update(self, cid: int, _a: str) -> None:
        req = self.cfg.path("state") / "update.request"
        req.write_text(str(int(time.time())))  # a root .path unit runs the FIXED updater; nothing else is possible
        await self.tg.send(cid, "🔄 Update requested (pinned updater only)…")
        for _ in range(36):
            await asyncio.sleep(5)
            if not req.exists():
                break
        logf = Path("/var/log/dlbot-update.log")
        tail = logf.read_text(errors="replace").splitlines()[-6:] if logf.exists() else []
        await self.tg.send(cid, ("Updater finished:\n" if not req.exists() else "Updater still pending:\n") + "\n".join(tail))

    # ================================================================ notifier (scheduler callbacks)
    async def finished(self, job: Job, text: str, ok: bool) -> None:
        cid = job.chat_id or self.owner
        if job.msg_id:
            try:
                await self.tg.edit(cid, job.msg_id, fmt_job(job))
            except TelegramError:
                pass
        await self.tg.send(cid, text)  # a NEW message so the phone actually notifies

    async def send_files(self, job: Job) -> None:
        """Send configured script outputs back to chat (transcripts only by config)."""
        if job.adapter != "script":
            return
        entry = self.cfg.scripts.get(str((job.options or {}).get("script", "")), {})
        patterns = entry.get("send_files") or []
        if not patterns:
            return
        cid = job.chat_id or self.owner
        jobdir = (self.cfg.path("downloads") / (job.dirname or "")).resolve()
        limit = self._tg_max_bytes()
        sent = 0
        for pattern in patterns:
            for path in sorted(jobdir.glob(str(pattern))):
                if sent >= 5:
                    return
                resolved = path.resolve()
                if jobdir not in resolved.parents or path.is_symlink() or not resolved.is_file():
                    continue
                if resolved.stat().st_size > limit:
                    await self.tg.send(cid, f"📄 #{job.id} file saved on the server, but it is too large to send back.")
                    continue
                caption = (f"📦 #{job.id} Move to PC report" if resolved.name == "movetopc-report.txt" else
                           f"📦 #{job.id} transcripts" if resolved.suffix.lower() == ".zip" else f"📄 #{job.id} transcript")
                await self.tg.send_document(cid, resolved, caption=caption)
                sent += 1

    async def ask_confirm(self, job: Job, nc: NeedsConfirm) -> None:
        tok = self._pend("confirm", {"job_id": job.id})
        await self.tg.send(job.chat_id or self.owner,
                           f"🧲 Large {nc.kind}: {nc.title or job.url_display}\n{human_bytes(nc.size)}. Download it?",
                           [[("Download", f"x:{tok}:yes"), ("Cancel", f"x:{tok}:no")]])

    async def event(self, text: str) -> None:
        if self.owner:
            await self.tg.send(self.owner, text)

    async def progress_loop(self) -> None:
        every = float(self.cfg.g("downloads.progress_edit_seconds", 7))
        while not self.sched.stopping:
            await asyncio.sleep(2)
            now = time.time()
            for jid in list(self.sched.tasks):
                job = self.db.get(jid)
                if not job or job.state != "downloading" or not job.msg_id:
                    continue
                if now - self._edit_ts.get(jid, 0) < every:
                    continue
                txt = fmt_job(job)
                if txt == self._edit_txt.get(jid):
                    continue
                self._edit_ts[jid], self._edit_txt[jid] = now, txt
                try:
                    await self.tg.edit(job.chat_id or self.owner, job.msg_id, txt, job_buttons(job))
                except TelegramError as e:
                    if e.retry_after:
                        self._edit_ts[jid] = now + e.retry_after
