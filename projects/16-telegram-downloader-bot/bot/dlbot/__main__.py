"""dlbot entry point.

    python -m dlbot run          # the service (systemd runs this)
    python -m dlbot claim-code   # print a fresh one-time ownership code (run on the server, shown once)
    python -m dlbot check        # validate config + secrets, print a summary
"""
from __future__ import annotations

import asyncio
import logging
import logging.handlers
import os
import signal
import sys
from pathlib import Path

from .adapters.aria2 import Aria2Adapter, Aria2RPC
from .adapters.subproc import GalleryDl, ScriptAdapter
from .adapters.telegram import TelegramAdapter
from .adapters.ytdlp import YtDlp
from .bot import Bot
from .config import Config, Secrets, parse_rate
from .db import DB, Crypto
from .maint import Hub, maintenance_loop
from .redact import RedactingFilter, register_secret
from .scheduler import Scheduler
from .tg import Telegram


def setup_logging(cfg: Config, secrets: Secrets) -> None:
    for s in secrets.values():
        register_secret(s)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stderr)]
    logdir = cfg.path("logs")
    try:
        logdir.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.handlers.RotatingFileHandler(logdir / "dlbot.log", maxBytes=2_000_000, backupCount=3))
    except OSError:
        pass
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for h in handlers:
        h.setFormatter(fmt)
        h.addFilter(RedactingFilter())  # redact every record before any handler sees it
        root.addHandler(h)
    for noisy in ("httpx", "httpcore"):  # httpx logs full request URLs, which contain the bot token
        logging.getLogger(noisy).setLevel(logging.WARNING)


def build(cfg: Config, secrets: Secrets):
    cfg.path("state").mkdir(parents=True, exist_ok=True)
    for sub in ("home", "cache", "xdg"):
        (cfg.path("state") / sub).mkdir(exist_ok=True)
    db = DB(str(cfg.path("state") / "jobs.db"), Crypto(secrets.db_key))
    adapters = {
        "ytdlp": YtDlp(cfg),
        "gallerydl": GalleryDl(cfg),
        "script": ScriptAdapter(cfg),
        "aria2": Aria2Adapter(cfg, Aria2RPC(cfg.g("aria2.direct_rpc"), secrets.aria2_secret)),
        "torrent": Aria2Adapter(cfg, Aria2RPC(cfg.g("aria2.torrent_rpc"), secrets.torrent_secret), torrent=True),
    }
    return db, adapters


async def run() -> None:
    cfg, secrets = Config.load(), Secrets.from_env()
    setup_logging(cfg, secrets)
    log = logging.getLogger("dlbot")
    if not secrets.token or not secrets.db_key:
        sys.exit("DLBOT_TOKEN and DLBOT_DB_KEY must be set (see /etc/dlbot/secrets.env)")
    db, adapters = build(cfg, secrets)
    hub = Hub(cfg.g("hub.webhook_url", ""), secrets.hub_hmac)
    tg = Telegram(secrets.token, proxy=cfg.g("telegram.proxy", ""), poll_timeout=int(cfg.g("telegram.poll_timeout", 50)))
    adapters["telegram"] = TelegramAdapter(cfg, tg)
    sched = Scheduler(cfg, db, adapters, notify=None, hub=hub)  # type: ignore[arg-type]
    bot = Bot(cfg, db, tg, sched, adapters, hub)
    sched.notify = bot  # type: ignore[assignment]
    me = await tg.me()
    log.info("connected as @%s; owner %s", me.get("username"), "claimed" if bot.owner else "NOT claimed (run: python -m dlbot claim-code)")
    await sched.apply_speed()
    log.info("recovery: %s", await sched.recover())

    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    tasks = [asyncio.create_task(c, name=n) for n, c in (
        ("poll", bot.poll()), ("sched", sched.loop()), ("watchdog", sched.watchdog()),
        ("progress", bot.progress_loop()), ("maint", maintenance_loop(cfg, db)))]
    await stop.wait()
    log.info("shutting down (running jobs are left for recovery)")
    await sched.shutdown()
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    await tg.close()
    db.close()


def claim_code() -> None:
    cfg, secrets = Config.load(), Secrets.from_env()
    db, adapters = build(cfg, secrets)
    bot = Bot(cfg, db, None, None, adapters, None)  # type: ignore[arg-type]
    if bot.owner:
        sys.exit(f"Ownership is already claimed (id {bot.owner}). To re-claim: delete meta key owner_id first.")
    ttl = int(cfg.g("telegram.claim_ttl_minutes", 15))
    print(f"One-time claim code (valid {ttl} min, single use):\n\n    {bot.new_claim_code()}\n\nSend to the bot:  /claim <code>")


def check() -> None:
    cfg, secrets = Config.load(), Secrets.from_env()
    problems = []
    for name, val in (("DLBOT_TOKEN", secrets.token), ("DLBOT_DB_KEY", secrets.db_key),
                      ("DLBOT_ARIA2_SECRET", secrets.aria2_secret)):
        if not val:
            problems.append(f"{name} missing")
    print("paths:", {k: str(cfg.path(k)) for k in ("downloads", "state", "etc")})
    print("rules:", len(cfg.rules), "scripts:", len(cfg.scripts), "profiles:", len(cfg.profiles))
    print("speed cap:", parse_rate(cfg.g("limits.speed", "")), "| torrent enabled:", cfg.g("torrent.enabled"))
    if problems:
        sys.exit("PROBLEMS: " + "; ".join(problems))
    print("config OK")


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        asyncio.run(run())
    elif cmd == "claim-code":
        claim_code()
    elif cmd == "check":
        check()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
