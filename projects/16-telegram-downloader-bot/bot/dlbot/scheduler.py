"""Scheduler: concurrency limits, disk pre/mid-flight checks, watchdogs, restart recovery.

The bot never downloads anything; this module turns queued jobs into adapter tasks and
drives the state machine  queued -> downloading -> scanning -> clean | quarantined | failed.
"""
from __future__ import annotations

import asyncio
import logging
import re
import shutil
import time
from collections import Counter
from pathlib import Path
from typing import Any, Protocol

import httpx

from .adapters.base import Adapter, AdapterError, NeedsConfirm, Progress
from .config import human_bytes, parse_rate, render_template
from .db import DB, TERMINAL, Job
from .redact import redact
from .scan import quarantine, scan_job

log = logging.getLogger("dlbot.sched")
GIB = 1024**3


class Notifier(Protocol):
    async def finished(self, job: Job, text: str, ok: bool) -> None: ...
    async def ask_confirm(self, job: Job, nc: NeedsConfirm) -> None: ...
    async def event(self, text: str) -> None: ...
    async def send_files(self, job: Job) -> None: ...


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "job"


class Scheduler:
    def __init__(self, cfg: Any, db: DB, adapters: dict[str, Adapter], notify: Notifier, hub: Any = None):
        self.cfg, self.db, self.adapters, self.notify, self.hub = cfg, db, adapters, notify, hub
        self.tasks: dict[int, asyncio.Task] = {}
        self.reasons: dict[int, str] = {}
        self.adapter_of: dict[int, str] = {}
        self.last_change: dict[int, tuple[int, float]] = {}
        self.live: dict[int, Progress] = {}
        self._last_db: dict[int, float] = {}
        self._warned: dict[str, float] = {}
        self.wake = asyncio.Event()
        self.stopping = False
        self.vpn_ok_cached: bool | None = None
        self._bg: set[asyncio.Task] = set()  # strong refs to fire-and-forget follow-up tasks

    # ---- limits (runtime overrides live in the DB meta table) ----------------------------------------
    def max_jobs(self) -> int:
        return int(self.db.meta_get("limit.jobs") or self.cfg.g("limits.jobs", 3))

    def speed_cap(self) -> int:
        v = self.db.meta_get("limit.speed")
        return parse_rate(v if v is not None else self.cfg.g("limits.speed", ""))

    def adapter_limit(self, name: str) -> int:
        return int(self.cfg.g(f"limits.{name}", 1))

    def downloads(self) -> Path:
        return self.cfg.path("downloads")

    def free_bytes(self) -> int:
        return shutil.disk_usage(self.downloads()).free

    def _warn_once(self, key: str, every: float = 3600) -> bool:
        now = time.time()
        if now - self._warned.get(key, 0) < every:
            return False
        self._warned[key] = now
        return True

    async def apply_speed(self) -> None:
        cap = self.speed_cap()
        for name in ("aria2", "torrent"):
            if name == "torrent" and not self.cfg.g("torrent.enabled", False):
                continue  # backend is not running until the VPN stack is configured
            a = self.adapters.get(name)
            if a is not None and hasattr(a, "apply_limits"):
                try:
                    await a.apply_limits(cap)  # type: ignore[attr-defined]
                except Exception as e:  # noqa: BLE001
                    log.warning("could not apply speed cap to %s: %s", name, e)

    # ---- VPN gate for torrents ---------------------------------------------------------------------
    async def vpn_ok(self) -> bool:
        if not self.cfg.g("torrent.enabled", False):
            return False
        url = self.cfg.g("torrent.vpn_status_url", "")
        if not url:
            return False
        try:
            async with httpx.AsyncClient(timeout=4, trust_env=False) as c:
                r = await c.get(url)
            ok = r.status_code == 200 and str(r.json().get("status", "")).lower() == "running"
        except Exception:  # noqa: BLE001
            ok = False
        return ok

    # ---- main loop ------------------------------------------------------------------------------------
    async def loop(self) -> None:
        while not self.stopping:
            try:
                await asyncio.wait_for(self.wake.wait(), 3)
            except asyncio.TimeoutError:
                pass
            self.wake.clear()
            try:
                await self._dispatch()
            except Exception:  # noqa: BLE001
                log.exception("dispatch failed")

    async def _dispatch(self) -> None:
        counts = Counter(self.adapter_of.get(j) for j in self.tasks)
        vpn: bool | None = None
        for job in self.db.list({"queued"}, limit=200):
            if len(self.tasks) >= self.max_jobs():
                break
            if float(job.options.get("retry_at", 0)) > time.time():
                continue
            if counts[job.adapter] >= self.adapter_limit(job.adapter):
                continue
            ad = self.adapters.get(job.adapter)
            if ad is None:
                self.db.set_state(job.id, "failed", error=f"adapter '{job.adapter}' unavailable")
                continue
            if job.adapter == "torrent":
                if vpn is None:
                    vpn = await self.vpn_ok()
                if not vpn:
                    why = ("torrents are disabled (no VPN configured)" if not self.cfg.g("torrent.enabled", False)
                           else "VPN is down; torrent held (no leak possible)")
                    self._wait(job, why)
                    continue
            need = int(job.options.get("size_hint") or 0) + int(float(self.cfg.g("downloads.min_free_gb", 3.0)) * GIB)
            if self.free_bytes() < need:
                self._wait(job, "waiting for disk space")
                if self._warn_once("disk-pre"):
                    await self._hub("disk-low", f"job #{job.id} waiting: only {self.free_bytes() / GIB:.1f} GB free")
                continue
            self._begin(job)
            counts[job.adapter] += 1

    def _wait(self, job: Job, why: str) -> None:
        if job.note != why:
            self.db.update(job.id, note=why)
            self.db.event(job.id, "wait", why)

    # ---- starting jobs ----------------------------------------------------------------------------------
    def _begin(self, job: Job) -> None:
        dirname = job.dirname or f"{job.id}-{slug(job.url_display.split('/')[2] if '://' in job.url_display else job.url_display)}"
        jobdir = self.downloads() / dirname
        jobdir.mkdir(mode=0o750, parents=True, exist_ok=True)
        self.db.set_state(job.id, "downloading", note="")
        self.db.update(job.id, dirname=dirname, attempts=job.attempts + 1, error=None)
        self._launch(self.db.get(job.id))  # type: ignore[arg-type]

    def _launch(self, job: Job) -> None:
        """Start (or re-attach) the adapter task for a job already in 'downloading'."""
        n_sub = sum(1 for j, a in self.adapter_of.items() if a in ("ytdlp", "gallerydl"))
        cap = self.speed_cap()
        if cap and job.adapter in ("ytdlp", "gallerydl"):
            job.options = {**job.options, "rate": max(1, cap // (n_sub + 1))}  # in-memory only
        self.adapter_of[job.id] = job.adapter
        self.last_change[job.id] = (job.size_done, time.time())
        task = asyncio.create_task(self._run(job), name=f"job-{job.id}")
        task.add_done_callback(lambda t, jid=job.id: self._task_done(jid, t))
        self.tasks[job.id] = task

    def _task_done(self, jid: int, task: asyncio.Task) -> None:
        """Cover a task cancelled before its first step.

        asyncio throws CancelledError into a coroutine that has not started yet *outside* its
        try/except/finally, so _run() never gets to clean up or apply the pause/cancel/fail reason.
        If the task is still registered when it finishes cancelled, _run() never ran its cleanup.
        """
        if not task.cancelled() or self.tasks.get(jid) is not task:
            return
        self.tasks.pop(jid, None)
        self.adapter_of.pop(jid, None)
        self.live.pop(jid, None)
        reason = self.reasons.pop(jid, None)
        if reason is not None and not self.stopping:
            job = self.db.get(jid)
            if job is not None:
                follow = asyncio.get_running_loop().create_task(self._after_cancel(job, reason), name=f"after-cancel-{jid}")
                self._bg.add(follow)
                follow.add_done_callback(self._bg.discard)
        self.wake.set()

    def _report(self, jid: int, p: Progress) -> None:
        now = time.time()
        cur = self.live.setdefault(jid, Progress())
        for f in ("done", "total", "speed", "eta", "title", "note"):
            v = getattr(p, f)
            if v is not None:
                setattr(cur, f, v)
        if p.done is not None and p.done != self.last_change.get(jid, (None, 0))[0]:
            self.last_change[jid] = (p.done, now)
        if p.ext_id:
            self.db.update(jid, ext_id=p.ext_id)  # immediately: needed for restart recovery
        if now - self._last_db.get(jid, 0) >= 2.0:
            self._last_db[jid] = now
            f: dict[str, Any] = {"progress_ts": now}
            if cur.done is not None:
                f["size_done"] = int(cur.done)
            if cur.total is not None:
                f["size_total"] = int(cur.total)
            if cur.speed is not None:
                f["speed"] = float(cur.speed)
            f["eta"] = cur.eta
            if cur.title:
                f["title"] = cur.title[:200]
            self.db.update(jid, **f)

    async def _run(self, job: Job) -> None:
        jid = job.id
        adapter = self.adapters[job.adapter]
        try:
            url = self.db.get_url(jid)
            jobdir = self.downloads() / (job.dirname or "")
            await adapter.run(job, url, jobdir, lambda p: self._report(jid, p))
        except asyncio.CancelledError:
            reason = self.reasons.pop(jid, None)
            if reason is None:  # service shutdown: leave the job as-is, recovery resumes it
                raise
            asyncio.current_task().uncancel()  # type: ignore[union-attr]
            await self._after_cancel(job, reason)
            return
        except NeedsConfirm as nc:
            self.db.set_state(jid, "paused", note=f"awaiting your OK ({nc.kind}, {(nc.size or 0) / GIB:.1f} GB)")
            await self._safe(self.notify.ask_confirm(self.db.get(jid), nc))  # type: ignore[arg-type]
            return
        except AdapterError as e:
            await self._failed(jid, redact(str(e)), retryable=e.retryable)
            return
        except Exception as e:  # noqa: BLE001
            log.exception("job %s crashed", jid)
            await self._failed(jid, redact(f"internal error: {type(e).__name__}"), retryable=False)
            return
        finally:
            self.tasks.pop(jid, None)
            self.adapter_of.pop(jid, None)
            self.live.pop(jid, None)
            self.wake.set()
        await self._scan_stage(jid)

    async def _after_cancel(self, job: Job, reason: str) -> None:
        adapter = self.adapters[job.adapter]
        cur = self.db.get(job.id)
        if cur is None or cur.state in TERMINAL:
            return
        if reason == "pause":
            await adapter.stop(cur, remove=False)
            self.db.set_state(job.id, "paused", note="paused")
        elif reason == "cancel":
            await adapter.stop(cur, remove=True)
            self.db.set_state(job.id, "cancelled", note="cancelled")
            await self._safe(self.notify.finished(self.db.get(job.id), self._render(job, "cancelled", "🛑 #{id} cancelled"), False))  # type: ignore[arg-type]
        elif reason.startswith("fail:"):
            await adapter.stop(cur, remove=True)
            await self._failed(job.id, reason[5:], retryable=False)

    async def _failed(self, jid: int, msg: str, *, retryable: bool) -> None:
        job = self.db.get(jid)
        if job is None or job.state in TERMINAL:
            return
        max_att = int(self.cfg.g("limits.max_attempts", 3))
        if job.state == "downloading" and retryable and job.attempts < max_att:
            delay = 60 * job.attempts
            self.db.update(jid, options={**job.options, "retry_at": time.time() + delay})
            self.db.set_state(jid, "queued", error=msg, note=f"retrying in {delay}s ({job.attempts}/{max_att})")
            self.wake.set()
            return
        if job.state in ("downloading", "scanning", "queued", "paused"):
            self.db.set_state(jid, "failed", error=msg)
        job = self.db.get(jid)
        await self._safe(self.notify.finished(job, self._render(job, "failed", "❌ #{id} failed: {error}", error=msg), False))  # type: ignore[arg-type]
        await self._hub("failed", f"job #{jid} failed: {msg}", job)

    # ---- scanning --------------------------------------------------------------------------------------------
    def spawn_scan(self, jid: int) -> None:
        self.tasks[jid] = asyncio.create_task(self._scan_stage(jid), name=f"scan-{jid}")

    async def _scan_stage(self, jid: int) -> None:
        job = self.db.get(jid)
        if job is None:
            return
        try:
            if job.state == "downloading":
                job = self.db.set_state(jid, "scanning")
            jobdir = self.downloads() / (job.dirname or "")
            res = await asyncio.to_thread(scan_job, jobdir, self.cfg)
            if res.verdict == "clean":
                self.db.update(jid, size_done=res.size, size_total=res.size, speed=0, eta=None)
                self.db.set_state(jid, "clean", note=f"{res.files} file(s)")
                if job.adapter == "script" and str((job.options or {}).get("script", "")) == "movetopc.py":
                    dry = "dry" in ((job.options or {}).get("script_args") or [])
                    text = f"✅ #{jid} Move to PC {'dry run ' if dry else ''}done\nReport sent below."
                else:
                    text = self._render(job, "finished", "✅ #{id} done: {title}\n{files} file(s), {size}\n📁 {dir}",
                                        files=res.files, size=human_bytes(res.size))
                if res.notes:
                    text += "\nℹ️ " + "; ".join(res.notes[:3])
                await self._safe(self.notify.finished(self.db.get(jid), text, True))  # type: ignore[arg-type]
                send_files = getattr(self.notify, "send_files", None)
                if send_files is not None:
                    await self._safe(send_files(self.db.get(jid)))  # type: ignore[arg-type]
            else:
                dst = await asyncio.to_thread(quarantine, jobdir, self.downloads())
                self.db.set_state(jid, "quarantined", note="; ".join(res.findings[:3])[:300])
                text = (self._render(job, "quarantined", "⚠️ #{id} QUARANTINED → {dir}",
                                     dir=str(dst.relative_to(self.downloads()))) + "\n" +
                        "\n".join("• " + f for f in res.findings[:6]))
                await self._safe(self.notify.finished(self.db.get(jid), text, False))  # type: ignore[arg-type]
                await self._hub("quarantined", f"job #{jid} quarantined: {'; '.join(res.findings[:3])}", self.db.get(jid))
        except Exception as e:  # noqa: BLE001
            log.exception("scan failed for %s", jid)
            await self._failed(jid, redact(f"scan error: {type(e).__name__}"), retryable=False)
        finally:
            self.tasks.pop(jid, None)
            self.wake.set()

    # ---- user actions ------------------------------------------------------------------------------------------
    async def cancel(self, jid: int) -> str:
        job = self.db.get(jid)
        if job is None:
            return f"no job #{jid}"
        if jid in self.tasks and job.state == "downloading":
            self.reasons[jid] = "cancel"
            self.tasks[jid].cancel()
            return f"cancelling #{jid}…"
        if job.state in ("queued", "paused"):
            ad = self.adapters.get(job.adapter)
            if ad and job.ext_id:
                await ad.stop(job, remove=True)
            self.db.set_state(jid, "cancelled", note="cancelled")
            return f"🛑 #{jid} cancelled"
        return f"#{jid} is {job.state}; nothing to cancel"

    async def pause(self, jid: int) -> str:
        job = self.db.get(jid)
        if job is None:
            return f"no job #{jid}"
        if jid in self.tasks and job.state == "downloading":
            self.reasons[jid] = "pause"
            self.tasks[jid].cancel()
            return f"⏸ pausing #{jid}…"
        if job.state == "queued":
            self.db.set_state(jid, "paused", note="paused")
            return f"⏸ #{jid} paused"
        return f"#{jid} is {job.state}; cannot pause"

    def resume(self, jid: int) -> str:
        job = self.db.get(jid)
        if job is None or job.state != "paused":
            return f"#{jid} is not paused"
        self.db.set_state(jid, "queued", note="")
        self.wake.set()
        return f"▶️ #{jid} resumed"

    def retry(self, jid: int) -> str:
        job = self.db.get(jid)
        if job is None or job.state not in ("failed", "cancelled"):
            return f"#{jid} is not failed/cancelled"
        opts = {k: v for k, v in job.options.items() if k != "retry_at"}
        self.db.update(jid, attempts=0, error=None, options=opts)
        self.db.set_state(jid, "queued", note="retry")
        self.wake.set()
        return f"🔁 #{jid} re-queued"

    # ---- watchdog (every 10 s) ---------------------------------------------------------------------------------------
    async def watchdog(self) -> None:
        while not self.stopping:
            await asyncio.sleep(10)
            try:
                await self._watch_once()
            except Exception:  # noqa: BLE001
                log.exception("watchdog failed")

    async def _watch_once(self) -> None:
        now = time.time()
        free = self.free_bytes()
        floor = int(float(self.cfg.g("downloads.hard_floor_gb", 1.0)) * GIB)
        stall = float(self.cfg.g("limits.no_progress_minutes", 20)) * 60
        maxrun = float(self.cfg.g("limits.max_runtime_hours", 12)) * 3600
        for jid, task in list(self.tasks.items()):
            job = self.db.get(jid)
            if job is None or job.state != "downloading" or task.done() or jid in self.reasons:
                continue
            reason = None
            if free < floor:
                reason = f"disk below hard floor ({free / GIB:.1f} GB free)"
            elif now - self.last_change.get(jid, (0, now))[1] > stall:
                reason = f"no progress for {int(stall // 60)} min"
            elif job.started and now - job.started > maxrun:
                reason = f"max runtime exceeded ({int(maxrun // 3600)} h)"
            if reason:
                if reason.startswith("disk") and self._warn_once("disk-hard", 600):
                    await self._hub("disk-low", reason, job)
                self.reasons[jid] = "fail:" + reason
                task.cancel()
        if self.cfg.g("torrent.enabled", False):
            ok = await self.vpn_ok()
            if self.vpn_ok_cached is True and not ok:
                await self._hub("vpn-down", "VPN tunnel is down; torrents are held")
                await self._safe(self.notify.event("🔌 VPN is down. Torrent jobs are held (nothing can leak)."))
            self.vpn_ok_cached = ok

    # ---- restart recovery -----------------------------------------------------------------------------------------------
    async def recover(self) -> dict[str, int]:
        """Reconcile the DB with reality after a restart. Returns counters for the log."""
        out = Counter()
        max_att = int(self.cfg.g("limits.max_attempts", 3))
        for job in self.db.list({"scanning"}, limit=500):
            self.spawn_scan(job.id)
            out["rescan"] += 1
        for job in self.db.list({"downloading"}, limit=500):
            ad = self.adapters.get(job.adapter)
            st = None
            if job.adapter in ("aria2", "torrent") and job.ext_id and hasattr(ad, "status"):
                try:
                    st = await ad.status(job.ext_id)  # type: ignore[union-attr]
                except Exception:  # noqa: BLE001
                    st = None
            if st and st.get("status") in ("active", "waiting", "paused", "complete"):
                self._launch(job)  # re-attach; the adapter finds the gid again
                out["reattached"] += 1
            elif job.attempts >= max_att:
                self.db.set_state(job.id, "failed", error="interrupted by restart; attempts exhausted")
                out["failed"] += 1
            else:
                self.db.set_state(job.id, "queued", note="re-queued after restart")
                out["requeued"] += 1
        # orphan downloads inside aria2 that no job owns
        for name in ("aria2", "torrent"):
            if name == "torrent" and not self.cfg.g("torrent.enabled", False):
                continue
            ad = self.adapters.get(name)
            if ad is None or not hasattr(ad, "known_gids"):
                continue
            try:
                owned = {j.ext_id for j in self.db.list({"downloading", "paused", "queued"}, limit=500)
                         if j.adapter == name and j.ext_id}
                for gid in await ad.known_gids():  # type: ignore[attr-defined]
                    if gid not in owned:
                        await ad.remove(gid)  # type: ignore[attr-defined]
                        self.db.event(None, "orphan", f"removed orphan aria2 download {gid} ({name})")
                        out["orphans"] += 1
            except Exception as e:  # noqa: BLE001
                log.warning("orphan check for %s skipped: %s", name, e)
        self.wake.set()
        return dict(out)

    # ---- helpers --------------------------------------------------------------------------------------------------------------
    def _render(self, job: Job, key: str, default: str, **extra: Any) -> str:
        values: dict[str, Any] = {
            "id": job.id, "adapter": job.adapter, "title": job.title or job.url_display,
            "state": job.state, "size": human_bytes(job.size_total or job.size_done), "files": "",
            "dir": job.dirname or "-", "error": job.error or "", "url": job.url_display,
        }
        values.update(extra)
        return render_template(str(self.cfg.g(f"messages.{key}", default)), values, default)

    async def _safe(self, coro: Any) -> None:
        try:
            await coro
        except Exception:  # noqa: BLE001 - notification trouble must never break the queue
            log.warning("notification failed", exc_info=True)

    async def _hub(self, kind: str, text: str, job: Job | None = None) -> None:
        if self.hub is not None:
            await self._safe(self.hub.push(kind, text, job))

    async def shutdown(self) -> None:
        self.stopping = True
        for t in list(self.tasks.values()):
            t.cancel()  # no reason registered => states are left for recovery
        await asyncio.gather(*self.tasks.values(), return_exceptions=True)
