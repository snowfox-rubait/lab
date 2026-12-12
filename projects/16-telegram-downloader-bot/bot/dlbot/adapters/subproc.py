"""gallery-dl adapter + registered custom-script adapter (both subprocess, argv only)."""
from __future__ import annotations

import asyncio
import os
import shutil
import stat
from pathlib import Path
from typing import Any

from ..cookiejar import CookieJar, CookieJarError
from ..redact import redact
from .base import (Adapter, AdapterError, Progress, Report, capture, clean_env, dir_size,
                   run_proc, watch_dir)


class GalleryDl(Adapter):
    name = "gallerydl"

    def __init__(self, cfg: Any):
        self.cfg = cfg

    def build_argv(self, job: Any, url: str, jobdir: Path, *, rate: int = 0, cookies: str | None = None) -> list[str]:
        argv = ["gallery-dl", "--config-ignore", "--no-input", "-D", str(jobdir),
                "--retries", "5", "--http-timeout", "30"]
        conf = self.cfg.path("etc") / "gallery-dl.conf"  # server-side, root-owned
        if conf.exists():
            argv += ["-c", str(conf)]
        proxy = self.cfg.g("downloads.proxy", "")
        if proxy:
            argv += ["--proxy", proxy]
        ck = cookies if cookies is not None else self.cfg.profile_cookies(job.profile)
        if ck:
            argv += ["--cookies", ck]
        if rate:
            argv += ["--limit-rate", str(rate)]
        argv += ["--", url]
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
            count = 0

            def on_line(line: str) -> None:
                nonlocal count
                if line.startswith("#"):  # skipped/already-present markers
                    return
                count += 1
                report(Progress(note=f"{count} files"))

            watcher = asyncio.create_task(watch_dir(jobdir, report))
            try:
                rc, tail = await run_proc(argv, cwd=jobdir, env=clean_env(self.cfg), on_line=on_line)
            finally:
                watcher.cancel()
            if rc != 0:
                errs = [ln for ln in tail if "error" in ln.lower()] or tail[-1:]
                msg = redact(errs[-1] if errs else f"gallery-dl exited with {rc}")[:300]
                raise AdapterError(msg, retryable=any(k in msg.lower() for k in ("timeout", "timed out", "connection reset", "temporary failure")))
            report(Progress(done=await asyncio.to_thread(dir_size, jobdir)))
        finally:
            jar.cleanup(cookies, temporary)

    async def version(self) -> str:
        rc, out = await capture(["gallery-dl", "--version"], cwd=self.cfg.path("state"), env=clean_env(self.cfg), timeout=10)
        return out.decode().strip() if rc == 0 and out else "unavailable"


class ScriptAdapter(Adapter):
    """Runs a script that is REGISTERED BY NAME in scripts.toml. There is no way to run anything else.

    scripts.toml:
        [script."fetch_site.py"]
        path = "/opt/dlbot/scripts/fetch_site.py"   # must live under paths.scripts
        needs_url = true
        args = ["--quality", "high"]                # fixed, server-side arguments
        user_args = false                           # opt-in: chat may add validated script_args
        timeout_minutes = 60
    """
    name = "script"

    def __init__(self, cfg: Any):
        self.cfg = cfg

    def resolve(self, name: str) -> tuple[Path, dict]:
        entry = self.cfg.scripts.get(name)
        if not entry:
            raise AdapterError(f"script '{name}' is not registered")
        root = self.cfg.path("scripts").resolve()
        path = Path(entry.get("path") or (root / name)).resolve()
        if root not in path.parents:
            raise AdapterError("script path is outside the scripts directory")
        st = path.stat() if path.exists() else None
        if st is None or not stat.S_ISREG(st.st_mode):
            raise AdapterError("script file is missing")
        # the unprivileged service user must not be able to modify what it executes
        if st.st_uid != 0 or (st.st_mode & 0o022):
            raise AdapterError("script must be root-owned and not group/world-writable")
        return path, entry

    def build_argv(self, job: Any, url: str | None, name: str) -> list[str]:
        path, entry = self.resolve(name)
        argv: list[str] = []
        prlimit = shutil.which("prlimit")
        if prlimit:
            argv += [prlimit, "--nofile=1024", "--nproc=128", "--cpu=3600", "--as=2147483648", "--"]
        interp = ["python3"] if path.suffix == ".py" else []
        argv += [*interp, str(path), *[str(a) for a in entry.get("args", [])]]
        script_args: list[str] = []
        if entry.get("user_args"):
            raw_args = (job.options or {}).get("script_args") or []
            if isinstance(raw_args, list):
                script_args = [str(a) for a in raw_args if isinstance(a, str) and "\x00" not in a and len(a) <= 64][:4]
        if entry.get("needs_url", True) and url:
            argv += ["--", url, *script_args]
        else:
            argv += script_args
        return argv

    async def run(self, job: Any, url: str, jobdir: Path, report: Report) -> None:
        name = (job.options or {}).get("script", "")
        _path, entry = self.resolve(name)
        argv = self.build_argv(job, None if url.startswith("script://") else url, name)
        env = clean_env(self.cfg)
        env["DLBOT_JOB_DIR"] = str(jobdir)
        env["DLBOT_JOB_ID"] = str(job.id)
        movetopc = name == "movetopc.py"
        jar = CookieJar(self.cfg)
        cookies: str | None = None
        temporary = False
        if not movetopc:  # movetopc never uses cookies; do not materialize any
            try:
                cookies, temporary = await jar.cookie_path(job.profile, job.id, selector=(job.options or {}).get("cookie_selector"))
            except CookieJarError as e:
                raise AdapterError(f"cookie-jar: {e}") from None
            if cookies:
                env["DLBOT_COOKIE_FILE"] = cookies
        if movetopc:
            report(Progress(title="Move clean downloads to PC",
                            note="Checking PC, copying clean downloads, verifying checksums…"))
            watcher = None
        else:
            watcher = asyncio.create_task(watch_dir(jobdir, report))
        timeout = float(entry.get("timeout_minutes", 60)) * 60
        try:
            rc, tail = await asyncio.wait_for(run_proc(argv, cwd=jobdir, env=env), timeout)
        except asyncio.TimeoutError:
            raise AdapterError(f"script exceeded {int(timeout // 60)} min") from None
        finally:
            if watcher is not None:
                watcher.cancel()
            jar.cleanup(cookies, temporary)
        if rc != 0:
            msg = redact(tail[-1] if tail else f"script exited with {rc}")[:300]
            raise AdapterError(msg, retryable=any(k in msg.lower() for k in (
                "429", "too many requests", "timed out", "timeout", "connection reset", "temporary failure")))
        if movetopc:
            report(Progress(note="Move to PC finished; report sent to chat"))
        else:
            report(Progress(done=await asyncio.to_thread(dir_size, jobdir)))
