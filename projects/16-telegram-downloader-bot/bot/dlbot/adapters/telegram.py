"""Telegram media adapter: saves media sent to the bot into the job directory.

The Bot API can only download files up to 20 MB (getFile), so bigger media is
refused before enqueue and again here. Files land in the job directory and go
through the normal scan pipeline; nothing is sent back to Telegram.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..tg import Telegram, TelegramError
from .base import Adapter, AdapterError, Progress, Report

_SAFE = re.compile(r"[^A-Za-z0-9._ -]+")


def safe_filename(name: str | None, fallback: str) -> str:
    base = Path(name or "").name
    base = _SAFE.sub("_", base).strip(" .")
    return base[:120] or fallback


class TelegramAdapter(Adapter):
    name = "telegram"

    def __init__(self, cfg: Any, tg: Telegram):
        self.cfg, self.tg = cfg, tg

    def max_bytes(self) -> int:
        return int(float(self.cfg.g("limits.telegram_max_mb", 20)) * 1024 * 1024)

    async def run(self, job: Any, url: str, jobdir: Path, report: Report) -> None:
        opts = job.options or {}
        file_id = opts.get("file_id")
        if not file_id:
            raise AdapterError("telegram job has no file_id")
        cap = self.max_bytes()
        size_hint = int(opts.get("file_size") or 0)
        if size_hint > cap:
            raise AdapterError(f"Telegram media is {size_hint / 1e6:.1f} MB; bots can download at most {cap // (1024 * 1024)} MB")
        try:
            info = await self.tg.get_file(str(file_id))
        except TelegramError as e:
            raise AdapterError(str(e), retryable=e.retry_after is not None) from None
        file_path = info.get("file_path")
        if not file_path:
            raise AdapterError("Telegram returned no file_path")
        total = int(info.get("file_size") or size_hint or 0) or None
        if total and total > cap:
            raise AdapterError(f"Telegram media is {total / 1e6:.1f} MB; bots can download at most {cap // (1024 * 1024)} MB")
        name = safe_filename(opts.get("file_name"), Path(file_path).name or "telegram-file")
        dest = jobdir / name
        part = jobdir / (name + ".part")
        report(Progress(done=0, total=total, title=name))
        try:
            done = await self.tg.download_file(
                file_path, part, cap,
                report=lambda d, t: report(Progress(done=d, total=t or total, title=name)),
            )
        except TelegramError as e:
            part.unlink(missing_ok=True)
            raise AdapterError(str(e), retryable=e.retry_after is not None) from None
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        part.replace(dest)
        report(Progress(done=done, total=total or done, title=name))

    async def version(self) -> str:
        return "bot-api"
