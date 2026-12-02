"""The bot: a thin relay. It authenticates, parses, creates jobs and reports state.
It never downloads anything itself.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import os
import re
import secrets
import shutil
import sys
import time
from pathlib import Path
from typing import Any

from . import ssrf
from .adapters.base import Adapter, NeedsConfirm, capture, clean_env
from .classify import Decision, classify, is_magnet
from .config import human_bytes, parse_rate
from .db import DB, TERMINAL, Job
from .redact import redact, redact_url
from .scheduler import Scheduler
from .tg import Telegram, TelegramError

log = logging.getLogger("dlbot.bot")
URL_RE = re.compile(r"(?:https?://|magnet:\?)[^\s<>\"']+", re.I)
ICON = {"queued": "⏳", "downloading": "⬇️", "paused": "⏸", "scanning": "🔍", "clean": "✅",
        "quarantined": "⚠️", "failed": "❌", "cancelled": "🛑"}
NAMES = {"ytdlp": "yt-dlp", "aria2": "aria2", "torrent": "torrent", "gallerydl": "gallery-dl", "script": "script"}
HELP = """Send a link (or magnet) and the server downloads it. Files stay at home.

/ytdlp <url> [preset] · /aria2c <url> · /gdl <url> · /script <name.py> [url]
/queue · /status [id] · /cancel <id|all> · /pause <id> · /resume <id> · /retry <id>
/logs [id] · /disk · /health · /info · /limit [2M|off|jobs N] · /rules · /update"""


def bar(done: int | None, total: int | None, width: int = 12) -> str:
    if not total or done is None:
        return ""
    f = min(width, int(width * done / total))
    return "▰" * f + "▱" * (width - f) + f" {100 * done / total:.0f}%"


def fmt_eta(s: int | None) -> str:
    if s is None:
        return "?"
    return f"{s // 3600}h{s % 3600 // 60:02d}m" if s >= 3600 else f"{s // 60}m{s % 60:02d}s"


def fmt_job(j: Job, detail: bool = False) -> str:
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
    return "\n".join(parts)


class Bot:
    def __init__(self, cfg: Any, db: DB, tg: Telegram, sched: Scheduler, adapters: dict[str, Adapter], hub: Any):
        self.cfg, self.db, self.tg, self.sched, self.adapters, self.hub = cfg, db, tg, sched, adapters, hub
        self.started = time.time()
        self.ignored = 0
        self._claim_fail: list[float] = []
        self._edit_ts: dict[int, float] = {}
        self._edit_txt: dict[int, str] = {}
        self.cmds = {
            "start": self.c_help, "help": self.c_help, "info": self.c_info, "queue": self.c_queue,
            "status": self.c_status, "cancel": self.c_cancel, "pause": self.c_pause, "resume": self.c_resume,
            "retry": self.c_retry, "logs": self.c_logs, "disk": self.c_disk, "health": self.c_health,
            "limit": self.c_limit, "rules": self.c_rules, "update": self.c_update,
            "ytdlp": self.c_ytdlp, "aria2c": self.c_aria2c, "gdl": self.c_gdl, "script": self.c_script,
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
        await self.tg.send(chat_id, "✅ Ownership claimed. You are now the only allowed user.\n\n" + HELP)

    # ================================================================ polling
    async def poll(self) -> None:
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
        if "callback_query" in u:
            cq = u["callback_query"]
            if cq["from"]["id"] != self.owner:
                self.ignored += 1
                return
            await self.on_callback(cq)
            return
        m = u.get("message")
        if not m or "text" not in m:
            return
        uid, chat = m["from"]["id"], m["chat"]
        text = m["text"].strip()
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
        if text.startswith("/"):
            name, _, rest = text[1:].partition(" ")
            name = name.split("@")[0].lower()
            fn = self.cmds.get(name)
            if fn is None:
                await self.tg.send(cid, "Unknown command. /help")
                return
            await fn(cid, rest.strip())
            return
        urls = URL_RE.findall(text)
        if not urls:
            await self.tg.send(cid, "Send me a link or magnet, or use /help.")
            return
        for url in urls[:10]:
            await self.submit(cid, url.rstrip(").,;]>"))
        if len(urls) > 10:
            await self.tg.send(cid, f"Only the first 10 of {len(urls)} links were processed.")

    # ================================================================ link intake
    async def submit(self, cid: int, url: str, *, force: str | None = None, preset: str | None = None,
                     profile: str | None = None, options: dict | None = None, skip_dup: bool = False) -> None:
        options = dict(options or {})
        try:
            if force and not is_magnet(url) and force != "script":
                await ssrf.check_url(url)
                dec = Decision(force, "forced by command", preset, profile)
            else:
                dec = await classify(url, self.cfg, head_proxy=self.cfg.g("downloads.proxy", "") or None)
                dec.preset, dec.profile = preset or dec.preset, profile or dec.profile
        except ssrf.SSRFError as e:
            await self.tg.send(cid, f"🚫 Refused: {e}")
            return
        if dec.adapter == "ask":
            tok = self._pend("adapter", {"url": url, "preset": preset, "profile": profile, "options": options})
            await self.tg.send(cid, f"❓ Can't tell how to fetch this ({dec.reason}).\n{redact_url(url)}\nUse:",
                               [[("yt-dlp", f"x:{tok}:ytdlp"), ("aria2", f"x:{tok}:aria2"), ("gallery-dl", f"x:{tok}:gallerydl")],
                                [("Cancel", f"x:{tok}:no")]])
            return
        if dec.size_hint:
            options.setdefault("size_hint", dec.size_hint)
        if not skip_dup:
            dup = self.db.find_duplicate(url)
            if dup:
                tok = self._pend("dup", {"url": url, "adapter": dec.adapter, "preset": dec.preset,
                                         "profile": dec.profile, "options": options})
                await self.tg.send(cid, f"♻️ Already seen: #{dup.id} is {dup.state}\n{redact_url(url)}\nDownload again?",
                                   [[("Download again", f"x:{tok}:yes"), ("Cancel", f"x:{tok}:no")]])
                return
        if dec.adapter == "ytdlp" and "playlist" not in options:
            info = await self.adapters["ytdlp"].probe(url, dec.profile)  # type: ignore[attr-defined]
            if info.get("type") == "playlist":
                n, limit = info["count"], int(self.cfg.g("limits.playlist_confirm_items", 2))
                if n > limit:
                    tok = self._pend("playlist", {"url": url, "preset": dec.preset, "profile": dec.profile, "options": options})
                    more = "+" if info.get("more") else ""
                    await self.tg.send(cid, f"📚 Playlist: {info.get('title') or '?'} ({n}{more} items)",
                                       [[(f"All {n}{more}", f"x:{tok}:all"), ("First only", f"x:{tok}:first")],
                                        [("Cancel", f"x:{tok}:no")]])
                    return
                options["playlist"] = "all"
        await self._enqueue(cid, url, dec.adapter, dec.preset, dec.profile, options)

    async def _enqueue(self, cid: int, url: str, adapter: str, preset: str | None, profile: str | None, options: dict) -> Job:
        display = "script:" + options["script"] if adapter == "script" and url.startswith("script://") else redact_url(url)
        job = self.db.create_job(url=url, display=display, adapter=adapter, preset=preset, profile=profile,
                                 options=options, chat_id=cid)
        sent = await self.tg.send(cid, f"📥 #{job.id} queued · {NAMES.get(adapter, adapter)}\n{display}")
        self.db.update(job.id, msg_id=sent["message_id"])
        self.sched.wake.set()
        return job

    def _pend(self, kind: str, payload: dict) -> str:
        tok = secrets.token_urlsafe(6)
        self.db.pending_put(tok, kind, payload)
        return tok

    async def on_callback(self, cq: dict) -> None:
        data, msg = cq.get("data", ""), cq.get("message") or {}
        cid, mid = msg.get("chat", {}).get("id"), msg.get("message_id")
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
        if choice == "no":
            if kind == "confirm":
                await self.tg.edit(cid, mid, redact(await self.sched.cancel(p["job_id"])))
            else:
                await self.tg.edit(cid, mid, "Cancelled.")
            return
        await self.tg.edit(cid, mid, f"OK: {choice}")
        if kind == "adapter":
            await self.submit(cid, p["url"], force=choice, preset=p["preset"], profile=p["profile"], options=p["options"])
        elif kind == "dup":
            await self.submit(cid, p["url"], force=p["adapter"], preset=p["preset"], profile=p["profile"],
                              options=p["options"], skip_dup=True)
        elif kind == "playlist":
            await self._enqueue(cid, p["url"], "ytdlp", p["preset"], p["profile"], {**p["options"], "playlist": choice})
        elif kind == "confirm":
            job = self.db.get(p["job_id"])
            if job:
                self.db.update(job.id, options={**job.options, "confirmed": True})
                await self.tg.send(cid, self.sched.resume(job.id))

    # ================================================================ explicit commands
    def _split(self, args: str) -> tuple[str | None, list[str]]:
        m = URL_RE.search(args)
        if not m:
            return None, args.split()
        rest = (args[:m.start()] + " " + args[m.end():]).split()
        return m.group(0).rstrip(").,;]>"), rest

    def _tokens(self, rest: list[str]) -> tuple[str | None, str | None]:
        preset = profile = None
        for t in rest:
            if t.startswith("p=") or t.startswith("profile="):
                profile = t.split("=", 1)[1]
            else:
                preset = t
        return preset, profile

    async def c_ytdlp(self, cid: int, args: str) -> None:
        url, rest = self._split(args)
        if not url:
            await self.tg.send(cid, "Usage: /ytdlp <url> [preset] [p=profile]")
            return
        preset, profile = self._tokens(rest)
        presets = self.cfg.g("ytdlp.presets", {})
        if preset and preset not in presets:
            await self.tg.send(cid, f"Unknown preset '{preset}'. Known: {', '.join(sorted(presets))}")
            return
        await self.submit(cid, url, force="ytdlp", preset=preset, profile=profile)

    async def c_aria2c(self, cid: int, args: str) -> None:
        url, rest = self._split(args)
        if not url or is_magnet(url):
            await self.tg.send(cid, "Usage: /aria2c <http(s) url>  (magnets: just send the link)")
            return
        await self.submit(cid, url, force="aria2", profile=self._tokens(rest)[1])

    async def c_gdl(self, cid: int, args: str) -> None:
        url, rest = self._split(args)
        if not url or is_magnet(url):
            await self.tg.send(cid, "Usage: /gdl <url> [p=profile]")
            return
        await self.submit(cid, url, force="gallerydl", profile=self._tokens(rest)[1])

    async def c_script(self, cid: int, args: str) -> None:
        names = sorted(self.cfg.scripts)
        if not args:
            await self.tg.send(cid, "Registered scripts:\n" + ("\n".join("• " + n for n in names) or "(none; see scripts.toml)"))
            return
        url, rest = self._split(args)
        name = (rest[0] if rest else args.split()[0]).strip()
        if name not in self.cfg.scripts:
            await self.tg.send(cid, f"'{name}' is not a registered script.\n" + "\n".join("• " + n for n in names))
            return
        entry = self.cfg.scripts[name]
        if entry.get("needs_url", True):
            if not url:
                await self.tg.send(cid, f"/script {name} needs a URL.")
                return
            try:
                await ssrf.check_url(url)
            except ssrf.SSRFError as e:
                await self.tg.send(cid, f"🚫 Refused: {e}")
                return
        await self._enqueue(cid, url or f"script://{name}", "script", None, None, {"script": name})

    # ================================================================ management commands
    async def c_help(self, cid: int, _a: str) -> None:
        await self.tg.send(cid, HELP)

    async def c_queue(self, cid: int, _a: str) -> None:
        jobs = self.db.list({"queued", "downloading", "paused", "scanning"}, limit=30)
        if not jobs:
            await self.tg.send(cid, "Queue is empty.")
            return
        await self.tg.send(cid, "\n\n".join(fmt_job(j) for j in jobs))

    async def c_status(self, cid: int, a: str) -> None:
        if not a.strip().isdigit():
            jobs = self.db.list(limit=8)
            await self.tg.send(cid, "\n\n".join(fmt_job(j) for j in jobs) or "No jobs yet.")
            return
        j = self.db.get(int(a))
        if not j:
            await self.tg.send(cid, "No such job.")
            return
        ev = "\n".join(f"{time.strftime('%H:%M:%S', time.localtime(t))} {k}: {x}" for t, k, x in self.db.events(j.id, 8))
        await self.tg.send(cid, fmt_job(j, True) + "\n\n" + ev)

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
        await self.tg.send(cid, "\n".join(lines))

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
                cap = self.sched.speed_cap()
                await self.tg.send(cid, f"speed cap: {human_bytes(cap) + '/s' if cap else 'off'} · concurrency: {self.sched.max_jobs()}\n"
                                        "/limit 2M · /limit off · /limit jobs 2")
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
                    await self.tg.edit(job.chat_id or self.owner, job.msg_id, txt)
                except TelegramError as e:
                    if e.retry_after:
                        self._edit_ts[jid] = now + e.retry_after
