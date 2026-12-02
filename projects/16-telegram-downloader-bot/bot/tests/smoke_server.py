"""Server-side smoke test (not collected by pytest): REAL aria2 + yt-dlp adapters through the REAL scheduler.

Run inside LXC 255 (aria2-direct must be running):
    set -a; . /etc/dlbot/secrets.env; set +a
    runuser -u dl --preserve-environment -- /opt/dlbot/venv/bin/python /root/dlbot-src/bot/tests/smoke_server.py

Uses a throw-away DB and download dir and a loopback HTTP server. It never touches the live queue or Telegram.
"""
from __future__ import annotations

import asyncio
import copy
import functools
import http.server
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

from cryptography.fernet import Fernet

from dlbot import ssrf
from dlbot.adapters.aria2 import Aria2Adapter, Aria2RPC
from dlbot.adapters.ytdlp import YtDlp
from dlbot.classify import classify
from dlbot.config import Config, DEFAULTS
from dlbot.db import DB, Crypto
from dlbot.scheduler import Scheduler

PORT = 8099
RESULTS: list[bool] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}".rstrip())


class Note:
    def __init__(self) -> None:
        self.msgs: list[str] = []

    async def finished(self, job, text, ok):
        self.msgs.append(text)

    async def ask_confirm(self, job, nc):
        self.msgs.append(f"confirm {nc.kind}")

    async def event(self, text):
        self.msgs.append(text)


def serve(root: Path) -> http.server.ThreadingHTTPServer:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    handler.log_message = lambda *a, **k: None  # type: ignore[attr-defined]
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


async def wait_state(sched: Scheduler, db: DB, jid: int, states: set[str], timeout: float = 90) -> str:
    end = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < end:
        sched.wake.set()
        await sched._dispatch()
        st = db.get(jid).state
        if st in states:
            return st
        await asyncio.sleep(0.3)
    return db.get(jid).state


async def main() -> int:
    secret = os.environ.get("DLBOT_ARIA2_SECRET", "")
    if not secret:
        sys.exit("DLBOT_ARIA2_SECRET not in the environment (source /etc/dlbot/secrets.env first)")
    dl_root = Path(tempfile.mkdtemp(prefix=".smoke-", dir="/srv/downloads"))  # inside aria2-direct's write path
    state = Path(tempfile.mkdtemp(prefix="dlbot-smoke-state-"))
    www = Path(tempfile.mkdtemp(prefix="dlbot-smoke-www-"))
    for sub in ("home", "cache", "xdg"):
        (state / sub).mkdir()
    (www / "payload.bin").write_bytes(os.urandom(2 * 1024 * 1024))
    (www / "clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + os.urandom(200_000))
    (www / "setup.exe").write_bytes(b"MZ" + os.urandom(50_000))
    srv = serve(www)

    d = copy.deepcopy(DEFAULTS)
    d["paths"].update(downloads=str(dl_root), state=str(state), logs=str(state), backups=str(state))
    d["downloads"]["min_free_gb"] = 0.0
    d["downloads"]["hard_floor_gb"] = 0.0
    cfg = Config(d)
    db = DB(str(state / "smoke.db"), Crypto(Fernet.generate_key().decode()))
    adapters = {"aria2": Aria2Adapter(cfg, Aria2RPC(cfg.g("aria2.direct_rpc"), secret)), "ytdlp": YtDlp(cfg)}
    sched = Scheduler(cfg, db, adapters, Note())

    print("-- tool versions")
    ver_a, ver_y = await adapters["aria2"].version(), await adapters["ytdlp"].version()
    check("aria2 RPC reachable with secret", bool(ver_a), str(ver_a))
    check("yt-dlp runs", bool(ver_y), str(ver_y))

    print("-- classifier + SSRF")
    for url in ("http://10.10.10.10/", "http://192.168.1.1/x.iso", f"http://127.0.0.1:{PORT}/payload.bin",
                "http://169.254.169.254/latest/meta-data/", "ftp://example.com/x"):
        try:
            dec = await classify(url, cfg)
            check(f"blocked {url}", False, f"classified as {dec.adapter}")
        except ssrf.SSRFError:
            check(f"blocked {url}", True)
    dec = await classify("magnet:?xt=urn:btih:" + "a" * 40, cfg)
    check("magnet -> torrent", dec.adapter == "torrent")
    try:
        dec = await classify("https://www.youtube.com/watch?v=dQw4w9WgXcQ", cfg)
        check("youtube -> ytdlp (offline match)", dec.adapter == "ytdlp", dec.reason)
    except Exception as e:  # noqa: BLE001 - DNS/egress problem is reported, not hidden
        check("youtube -> ytdlp (needs DNS)", False, type(e).__name__)
    try:
        dec = await classify("https://www.gnu.org/licenses/gpl-3.0.txt", cfg)
        check("plain file via HEAD -> aria2", dec.adapter == "aria2", f"{dec.adapter}: {dec.reason}")
    except Exception as e:  # noqa: BLE001
        check("plain file via HEAD (needs egress)", False, type(e).__name__)

    print("-- real downloads through the scheduler")
    j = db.create_job(url=f"http://127.0.0.1:{PORT}/payload.bin", display="127.0.0.1/payload.bin", adapter="aria2")
    st = await wait_state(sched, db, j.id, {"clean", "failed", "quarantined"})
    job = db.get(j.id)
    f = dl_root / (job.dirname or "x") / "payload.bin"
    check("aria2 direct -> clean", st == "clean", f"state={st} err={job.error}")
    check("aria2 file complete (2 MiB)", f.exists() and f.stat().st_size == 2 * 1024 * 1024)
    check("job dir owned by service user", f.exists() and f.stat().st_uid == os.getuid())

    j = db.create_job(url=f"http://127.0.0.1:{PORT}/setup.exe", display="127.0.0.1/setup.exe", adapter="aria2")
    st = await wait_state(sched, db, j.id, {"clean", "failed", "quarantined"})
    check("executable download is quarantined", st == "quarantined", f"state={st} err={db.get(j.id).error}")
    check("quarantined dir moved under .quarantine", any((dl_root / ".quarantine").glob("*/setup.exe")))

    j = db.create_job(url=f"http://127.0.0.1:{PORT}/clip.mp4", display="127.0.0.1/clip.mp4", adapter="ytdlp")
    st = await wait_state(sched, db, j.id, {"clean", "failed", "quarantined"}, timeout=60)
    print(f"INFO  yt-dlp on a local direct link ended in state={st} err={db.get(j.id).error}")

    srv.shutdown()
    db.close()
    for p in (dl_root, state, www):
        shutil.rmtree(p, ignore_errors=True)
    bad = RESULTS.count(False)
    print(f"\n{len(RESULTS) - bad}/{len(RESULTS)} checks passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
