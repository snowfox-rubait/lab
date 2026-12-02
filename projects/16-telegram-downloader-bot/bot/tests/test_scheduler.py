"""Scheduler integration tests with fake adapters (no network, no real downloaders)."""
from __future__ import annotations

import asyncio
import copy
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from dlbot.adapters.base import Adapter, AdapterError, NeedsConfirm, Progress
from dlbot.config import Config, DEFAULTS
from dlbot.db import DB, Crypto
from dlbot.scheduler import Scheduler


class Note:
    def __init__(self):
        self.msgs: list[str] = []
        self.confirms: list = []

    async def finished(self, job, text, ok):
        self.msgs.append(text)

    async def ask_confirm(self, job, nc):
        self.confirms.append((job.id, nc.size))

    async def event(self, text):
        self.msgs.append(text)


class Fake(Adapter):
    def __init__(self, behaviour="ok", delay=0.05):
        self.behaviour, self.delay, self.runs, self.stopped = behaviour, delay, 0, []

    async def run(self, job, url, jobdir, report):
        self.runs += 1
        b = self.behaviour
        if b == "hang":
            await asyncio.sleep(60)
        if b == "fail":
            raise AdapterError("boom", retryable=False)
        if b == "flaky" and self.runs == 1:
            raise AdapterError("timed out", retryable=True)
        if b == "confirm" and not (job.options or {}).get("confirmed"):
            raise NeedsConfirm(9 * 1024**3, "Big.iso")
        await asyncio.sleep(self.delay)
        (jobdir / "file.txt").write_text("hello")
        report(Progress(done=5, total=5))

    async def stop(self, job, *, remove):
        self.stopped.append((job.id, remove))


@pytest.fixture
def env(tmp_path):
    d = copy.deepcopy(DEFAULTS)
    for k in ("downloads", "state", "logs", "backups", "etc", "scripts"):
        d["paths"][k] = str(tmp_path / k)
        (tmp_path / k).mkdir()
    d["downloads"]["min_free_gb"] = 0.0
    d["downloads"]["hard_floor_gb"] = 0.0
    cfg = Config(d)
    db = DB(str(tmp_path / "t.db"), Crypto(Fernet.generate_key().decode()))
    return cfg, db


async def settle(sched, db, jid, states, timeout=5.0):
    end = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < end:
        sched.wake.set()
        await sched._dispatch()
        j = db.get(jid)
        if j.state in states:
            return j
        await asyncio.sleep(0.05)
    raise AssertionError(f"job {jid} stuck in {db.get(jid).state}")


def mk(db, adapter="aria2", url="https://a.com/f"):
    return db.create_job(url=url, display="a.com/f", adapter=adapter)


async def test_happy_path_reaches_clean(env):
    cfg, db = env
    note = Note(); sched = Scheduler(cfg, db, {"aria2": Fake()}, note)
    j = mk(db)
    done = await settle(sched, db, j.id, {"clean"})
    assert done.note == "1 file(s)" and any("done" in m for m in note.msgs)
    assert (Path(cfg.path("downloads")) / done.dirname / "file.txt").exists()


async def test_failure_is_recorded_and_notified(env):
    cfg, db = env
    note = Note(); sched = Scheduler(cfg, db, {"aria2": Fake("fail")}, note)
    j = mk(db)
    done = await settle(sched, db, j.id, {"failed"})
    assert done.error == "boom" and any("failed" in m for m in note.msgs)


async def test_retryable_error_requeues_then_succeeds(env):
    cfg, db = env
    ad = Fake("flaky"); sched = Scheduler(cfg, db, {"aria2": ad}, Note())
    j = mk(db)
    await settle(sched, db, j.id, {"queued"})          # first run failed, re-queued with retry_at
    assert db.get(j.id).options.get("retry_at")
    db.update(j.id, options={})                        # skip the backoff delay
    await settle(sched, db, j.id, {"clean"})
    assert ad.runs == 2


async def test_cancel_running_job(env):
    cfg, db = env
    ad = Fake("hang"); sched = Scheduler(cfg, db, {"aria2": ad}, Note())
    j = mk(db)
    await settle(sched, db, j.id, {"downloading"})
    assert "cancelling" in await sched.cancel(j.id)
    await settle(sched, db, j.id, {"cancelled"})
    assert ad.stopped == [(j.id, True)]


async def test_pause_and_resume(env):
    cfg, db = env
    ad = Fake("hang"); sched = Scheduler(cfg, db, {"aria2": ad}, Note())
    j = mk(db)
    await settle(sched, db, j.id, {"downloading"})
    await sched.pause(j.id)
    await settle(sched, db, j.id, {"paused"})
    assert "resumed" in sched.resume(j.id)
    assert db.get(j.id).state == "queued"


async def test_concurrency_limit_per_adapter(env):
    cfg, db = env
    cfg.data["limits"]["aria2"] = 1
    ad = Fake("hang"); sched = Scheduler(cfg, db, {"aria2": ad}, Note())
    a, b = mk(db, url="https://a.com/1"), mk(db, url="https://a.com/2")
    await settle(sched, db, a.id, {"downloading"})
    await sched._dispatch()
    assert db.get(b.id).state == "queued"
    await sched.shutdown()


async def test_large_torrent_asks_for_confirmation(env):
    cfg, db = env
    cfg.data["torrent"]["enabled"] = True
    note = Note(); sched = Scheduler(cfg, db, {"torrent": Fake("confirm")}, note)
    async def ok(): return True
    sched.vpn_ok = ok
    j = mk(db, "torrent", "magnet:?xt=urn:btih:" + "a" * 40)
    done = await settle(sched, db, j.id, {"paused"})
    assert "awaiting your OK" in done.note and note.confirms == [(j.id, 9 * 1024**3)]
    db.update(j.id, options={"confirmed": True}); sched.resume(j.id)
    await settle(sched, db, j.id, {"clean"})


async def test_torrent_held_without_vpn(env):
    cfg, db = env
    sched = Scheduler(cfg, db, {"torrent": Fake()}, Note())   # torrent.enabled is False by default
    j = mk(db, "torrent", "magnet:?xt=urn:btih:" + "b" * 40)
    await sched._dispatch()
    assert db.get(j.id).state == "queued" and "VPN" in db.get(j.id).note


async def test_disk_precheck_holds_job(env):
    cfg, db = env
    cfg.data["downloads"]["min_free_gb"] = 10**6
    sched = Scheduler(cfg, db, {"aria2": Fake()}, Note())
    j = mk(db)
    await sched._dispatch()
    assert db.get(j.id).state == "queued" and "disk" in db.get(j.id).note


async def test_watchdog_kills_stalled_job(env):
    cfg, db = env
    cfg.data["limits"]["no_progress_minutes"] = 0
    ad = Fake("hang"); sched = Scheduler(cfg, db, {"aria2": ad}, Note())
    j = mk(db)
    await settle(sched, db, j.id, {"downloading"})
    await asyncio.sleep(0.1)
    await sched._watch_once()
    done = await settle(sched, db, j.id, {"failed"})
    assert "no progress" in done.error


async def test_recovery_requeues_orphaned_subprocess_job(env):
    cfg, db = env
    j = mk(db, "ytdlp"); db.set_state(j.id, "downloading")      # simulates a crash mid-download
    sched = Scheduler(cfg, db, {"ytdlp": Fake()}, Note())
    out = await sched.recover()
    assert out["requeued"] == 1 and db.get(j.id).state == "queued"


async def test_recovery_fails_when_attempts_exhausted(env):
    cfg, db = env
    j = mk(db, "ytdlp"); db.set_state(j.id, "downloading"); db.update(j.id, attempts=3)
    sched = Scheduler(cfg, db, {"ytdlp": Fake()}, Note())
    await sched.recover()
    assert db.get(j.id).state == "failed"


async def test_quarantine_moves_directory(env):
    cfg, db = env
    class Evil(Fake):
        async def run(self, job, url, jobdir, report):
            (jobdir / "setup.exe").write_bytes(b"MZ")
    note = Note(); sched = Scheduler(cfg, db, {"aria2": Evil()}, note)
    j = mk(db)
    done = await settle(sched, db, j.id, {"quarantined"})
    assert (Path(cfg.path("downloads")) / ".quarantine" / done.dirname / "setup.exe").exists()


async def test_cancel_after_task_started(env):
    """Same as test_cancel_running_job but the adapter task has already begun running."""
    cfg, db = env
    ad = Fake("hang"); sched = Scheduler(cfg, db, {"aria2": ad}, Note())
    j = mk(db)
    await settle(sched, db, j.id, {"downloading"})
    await asyncio.sleep(0.1)                           # let the task take its first step
    assert "cancelling" in await sched.cancel(j.id)
    await settle(sched, db, j.id, {"cancelled"})
    assert ad.stopped == [(j.id, True)] and j.id not in sched.tasks


async def test_pause_after_task_started(env):
    cfg, db = env
    ad = Fake("hang"); sched = Scheduler(cfg, db, {"aria2": ad}, Note())
    j = mk(db)
    await settle(sched, db, j.id, {"downloading"})
    await asyncio.sleep(0.1)
    await sched.pause(j.id)
    await settle(sched, db, j.id, {"paused"})
    assert ad.stopped == [(j.id, False)] and j.id not in sched.tasks


async def test_cancel_before_first_step_leaves_no_stale_task(env):
    """Regression: a task cancelled before it starts must not stay registered or leave the job 'downloading'."""
    cfg, db = env
    ad = Fake("hang"); sched = Scheduler(cfg, db, {"aria2": ad}, Note())
    j = mk(db)
    await settle(sched, db, j.id, {"downloading"})
    await sched.cancel(j.id)                           # no await between task creation and cancel
    await settle(sched, db, j.id, {"cancelled"})
    assert j.id not in sched.tasks and j.id not in sched.adapter_of and j.id not in sched.reasons
