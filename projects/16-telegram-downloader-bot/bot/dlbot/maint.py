"""Hub integration (Project 09) and maintenance (backups, retention).

Hub: when [hub] webhook_url is set, failed / quarantined / disk-low / vpn-down events are
POSTed as HMAC-SHA256-signed JSON. Empty URL = disabled (the bot's own Telegram messages
are then the only channel).
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Any

import httpx

from .db import DB, Job
from .redact import redact, redact_url

log = logging.getLogger("dlbot.maint")


class Hub:
    def __init__(self, url: str, secret: str):
        self.url, self.secret = url, secret

    @property
    def enabled(self) -> bool:
        return bool(self.url and self.secret)

    async def push(self, kind: str, text: str, job: Job | None = None) -> None:
        if not self.enabled:
            return
        body = {"source": "downloader-bot", "kind": kind, "text": redact(text)[:500], "ts": int(time.time())}
        if job is not None:
            body["job"] = {"id": job.id, "adapter": job.adapter, "target": redact_url(job.url_display), "state": job.state}
        raw = json.dumps(body, separators=(",", ":")).encode()
        sig = hmac.new(self.secret.encode(), raw, hashlib.sha256).hexdigest()
        try:
            async with httpx.AsyncClient(timeout=5, trust_env=False) as c:
                await c.post(self.url, content=raw, headers={"Content-Type": "application/json",
                                                             "X-Signature": f"sha256={sig}"})
        except httpx.HTTPError as e:
            log.warning("hub push failed: %s", type(e).__name__)


# ---------------------------------------------------------------------------- backups
def backup(cfg: Any, db: DB) -> Path:
    """SQLite online backup + rules/profile CONFIG. Never secrets, never cookies."""
    root = cfg.path("backups")
    root.mkdir(mode=0o750, parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dst = root / f"dlbot-{stamp}"
    dst.mkdir(mode=0o750)
    out = sqlite3.connect(dst / "jobs.db")
    try:
        db.c.backup(out)
    finally:
        out.close()
    etc = cfg.path("etc")
    for name in ("config.toml", "rules.toml", "scripts.toml", "gallery-dl.conf"):
        if (etc / name).exists():
            shutil.copy2(etc / name, dst / name)
    pdir = etc / "profiles"
    if pdir.is_dir():  # profile *.toml only: they hold names/paths, credentials live in sibling files
        (dst / "profiles").mkdir()
        for f in pdir.glob("*.toml"):
            shutil.copy2(f, dst / "profiles" / f.name)
    keep = int(cfg.g("retention.backups_keep", 14))
    for old in sorted(root.glob("dlbot-*"))[:-keep]:
        shutil.rmtree(old, ignore_errors=True)
    db.meta_set("last_backup", str(time.time()))
    return dst


# ---------------------------------------------------------------------------- retention
def cleanup(cfg: Any, db: DB) -> dict[str, int]:
    """Remove partial files of failed/cancelled jobs after N days, prune old rows."""
    downloads = cfg.path("downloads").resolve()
    now = time.time()
    out = {"dirs": 0, "rows": 0}
    cutoff = now - float(cfg.g("retention.failed_partial_days", 3)) * 86400
    for job in db.list({"failed", "cancelled"}, limit=1000):
        if not job.dirname or not job.finished or job.finished > cutoff:
            continue
        p = (downloads / job.dirname).resolve()
        # only a directory the DB knows about, directly inside downloads/, never anything else
        if p.parent == downloads and p.is_dir() and not p.is_symlink():
            shutil.rmtree(p, ignore_errors=True)
            db.update(job.id, dirname=None, note="partial files removed")
            db.event(job.id, "cleanup", "partial files removed")
            out["dirs"] += 1
    rows_cut = now - float(cfg.g("retention.job_rows_days", 180)) * 86400
    old = db.c.execute("SELECT id,url_hash FROM jobs WHERE finished IS NOT NULL AND finished<? "
                       "AND state IN ('clean','quarantined','failed','cancelled')", (rows_cut,)).fetchall()
    for r in old:
        db.c.execute("DELETE FROM events WHERE job_id=?", (r["id"],))
        db.c.execute("DELETE FROM jobs WHERE id=?", (r["id"],))
        db.c.execute("DELETE FROM seen WHERE url_hash=?", (r["url_hash"],))
        out["rows"] += 1
    db.pending_gc()
    return out


async def maintenance_loop(cfg: Any, db: DB) -> None:
    last_backup = float(db.meta_get("last_backup") or 0)
    while True:
        try:
            r = await asyncio.to_thread(cleanup, cfg, db)
            if r["dirs"] or r["rows"]:
                log.info("cleanup: %s", r)
            if time.time() - last_backup >= 86400:
                p = await asyncio.to_thread(backup, cfg, db)
                last_backup = time.time()
                log.info("backup written: %s", p.name)
        except Exception:  # noqa: BLE001
            log.exception("maintenance failed")
        await asyncio.sleep(3600)
