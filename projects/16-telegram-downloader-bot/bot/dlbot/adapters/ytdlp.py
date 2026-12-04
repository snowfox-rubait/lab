"""yt-dlp adapter: subprocess, argv array, --ignore-config, never --exec."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from ..cookiejar import CookieJar, CookieJarError
from ..redact import redact
from ..subtitles import write_transcripts
from .base import (Adapter, AdapterError, Progress, Report, capture, clean_env, dir_size,
                   run_proc, watch_dir)

_TEMPLATE = ("download:dlb:%(progress.downloaded_bytes)s|%(progress.total_bytes)s|"
             "%(progress.total_bytes_estimate)s|%(progress.speed)s|%(progress.eta)s|%(info.title).80s")
_RETRYABLE = ("timed out", "timeout", "connection reset", "connection refused", "temporary failure",
              "http error 5", "unable to download", "remote end closed", "incompleteread", "network is unreachable")


def _num(s: str) -> float | None:
    try:
        return float(s)
    except ValueError:
        return None


class YtDlp(Adapter):
    name = "ytdlp"

    def __init__(self, cfg: Any):
        self.cfg = cfg

    # -- argv is built in one pure function so tests can assert on it -----------------
    def build_argv(self, job: Any, url: str, jobdir: Path, *, rate: int = 0, cookies: str | None = None) -> list[str]:
        presets = self.cfg.g("ytdlp.presets", {})
        preset = job.preset or self.cfg.g("ytdlp.default_preset", "best")
        if preset not in presets:
            raise AdapterError(f"unknown preset '{preset}' (known: {', '.join(sorted(presets))})")
        playlist = (job.options or {}).get("playlist")  # None | "all" | "first"
        out = "%(title).150B [%(id)s].%(ext)s"
        argv = ["yt-dlp", "--ignore-config", "--no-exec", "--no-color", "--newline",
                "--restrict-filenames", "--no-mtime", "--socket-timeout", "30",
                "--retries", "5", "--fragment-retries", "5",
                "--progress-template", _TEMPLATE, "-P", str(jobdir)]
        if playlist == "all":
            out = "%(playlist_index)s-" + out
            argv += ["--yes-playlist"]
        elif playlist == "first":
            argv += ["--yes-playlist", "--playlist-items", "1"]
        else:
            argv += ["--no-playlist"]
        argv += ["-o", out]
        proxy = self.cfg.g("downloads.proxy", "")
        argv += ["--proxy", proxy or ""]  # "" forces direct, ignoring any environment proxy
        ua = self.cfg.g("downloads.user_agent", "")
        if ua:
            argv += ["--user-agent", ua]
        cookies = cookies if cookies is not None else self.cfg.profile_cookies(job.profile)
        if cookies:
            argv += ["--cookies", cookies]
        if rate:
            argv += ["--limit-rate", str(rate)]
        if preset != "audio":
            argv += [
                "--write-description",
                "--write-thumbnail",
                "--convert-thumbnails", "jpg",
                "--write-subs",
                "--write-auto-subs",
                "--sub-langs", "en",
                "--sub-format", "vtt/srt",
                "--embed-subs",
                "--embed-thumbnail",
                "--merge-output-format", "mkv",
                "--remux-video", "mkv",
                "--no-write-playlist-metafiles",
            ]
        argv += list(presets[preset])
        argv += ["--", url]  # "--" so a hostile URL can never be parsed as an option
        return argv

    async def run(self, job: Any, url: str, jobdir: Path, report: Report) -> None:
        rate = int((job.options or {}).get("rate") or 0)
        jar = CookieJar(self.cfg)
        try:
            cookies, temporary = await jar.cookie_path(job.profile, job.id, selector=(job.options or {}).get("cookie_selector"))
        except CookieJarError as e:
            raise AdapterError(f"cookie-jar: {e}") from None
        try:
            argv = self.build_argv(job, url, jobdir, rate=rate, cookies=cookies)
            env = clean_env(self.cfg)

            def on_line(line: str) -> None:
                if not line.startswith("dlb:"):
                    return
                parts = line[4:].split("|", 5)
                if len(parts) < 6:
                    return
                total = _num(parts[1]) or _num(parts[2])
                speed, eta = _num(parts[3]), _num(parts[4])
                title = parts[5].strip()
                report(Progress(speed=speed or 0.0, eta=int(eta) if eta is not None else None,
                                total=None, title=title if title and title != "NA" else None,
                                note=f"stream {int(_num(parts[0]) or 0)}/{int(total) if total else '?'}"))

            watcher = asyncio.create_task(watch_dir(jobdir, report))
            try:
                rc, tail = await run_proc(argv, cwd=jobdir, env=env, on_line=on_line)
            finally:
                watcher.cancel()
            if rc != 0:
                errs = [ln for ln in tail if ln.startswith("ERROR")] or tail[-1:]
                msg = redact(errs[-1] if errs else f"yt-dlp exited with {rc}")[:300]
                raise AdapterError(msg, retryable=any(k in msg.lower() for k in _RETRYABLE))
            if (job.preset or self.cfg.g("ytdlp.default_preset", "best")) != "audio":
                await asyncio.to_thread(write_transcripts, jobdir)
            report(Progress(done=await asyncio.to_thread(dir_size, jobdir)))
        finally:
            jar.cleanup(cookies, temporary)

    async def probe(self, url: str, profile: str | None = None, limit: int = 51, selector: str | None = None) -> dict:
        """Flat metadata only (no download): {'type','count','title','more'}. Never raises."""
        argv = ["yt-dlp", "--ignore-config", "--no-exec", "--no-warnings", "--flat-playlist",
                "--playlist-end", str(limit), "-J",
                "--proxy", self.cfg.g("downloads.proxy", "") or ""]
        jar = CookieJar(self.cfg)
        cookies: str | None = None
        temporary = False
        try:
            cookies, temporary = await jar.cookie_path(profile, "probe", selector=selector)
            if cookies:
                argv += ["--cookies", cookies]
            argv += ["--", url]
            rc, out = await capture(argv, cwd=self.cfg.path("state"), env=clean_env(self.cfg), timeout=45)
            if rc != 0 or not out:
                return {"type": "unknown", "count": 0}
            data = json.loads(out)
        except Exception:  # noqa: BLE001 - probing is best effort
            return {"type": "unknown", "count": 0}
        finally:
            jar.cleanup(cookies, temporary)
        if data.get("_type") == "playlist":
            entries = data.get("entries") or []
            return {"type": "playlist", "count": len(entries), "title": data.get("title"),
                    "more": len(entries) >= limit}
        return {"type": "video", "count": 1, "title": data.get("title")}

    async def version(self) -> str:
        rc, out = await capture(["yt-dlp", "--version"], cwd=self.cfg.path("state"), env=clean_env(self.cfg), timeout=10)
        return out.decode().strip() if rc == 0 and out else "unavailable"
