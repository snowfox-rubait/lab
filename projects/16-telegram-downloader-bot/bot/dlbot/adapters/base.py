"""Adapter base: one adapter per download tool.

Rules every adapter follows:
  * argument ARRAYS only (never a shell string); user text never reaches a shell
  * clean environment (no proxy variables, no bot token, no secrets)
  * run() is a coroutine; cancelling it must stop the work (finally: kill)
  * run() is idempotent for re-attachment after a restart where the tool allows it
"""
from __future__ import annotations

import asyncio
import os
import signal
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


class AdapterError(Exception):
    def __init__(self, msg: str, retryable: bool = False):
        super().__init__(msg)
        self.retryable = retryable


class NeedsConfirm(Exception):
    """Raised by an adapter when the user must approve a large job (e.g. a big torrent)."""

    def __init__(self, size: int | None, title: str | None, kind: str = "torrent"):
        super().__init__(f"confirmation needed ({kind})")
        self.size = size
        self.title = title
        self.kind = kind


@dataclass
class Progress:
    done: int | None = None
    total: int | None = None
    speed: float | None = None
    eta: int | None = None
    title: str | None = None
    ext_id: str | None = None
    note: str | None = None


Report = Callable[[Progress], None]


class Adapter:
    name = "base"

    async def run(self, job: Any, url: str, jobdir: Path, report: Report) -> None:  # pragma: no cover
        raise NotImplementedError

    async def stop(self, job: Any, *, remove: bool) -> None:
        """Called after a pause (remove=False) or cancel/fail (remove=True). Default: nothing."""

    async def health(self) -> tuple[bool, str]:
        return True, "ok"

    async def version(self) -> str:
        return "?"


# --------------------------------------------------------------------------- helpers
def clean_env(cfg: Any) -> dict[str, str]:
    """Minimal environment for downloader subprocesses.

    Proxy variables are deliberately NOT inherited (downloads and Telegram use separate
    proxy paths), and nothing from the service environment (token, DB key, RPC secrets)
    is passed on.
    """
    state = str(cfg.path("state"))
    venv_bin = str(Path(os.environ.get("DLBOT_VENV", "/opt/dlbot/venv")) / "bin")
    return {
        "PATH": f"{venv_bin}:/usr/local/bin:/usr/bin:/bin",
        "HOME": f"{state}/home",
        "XDG_CACHE_HOME": f"{state}/cache",
        "XDG_CONFIG_HOME": f"{state}/xdg",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONIOENCODING": "utf-8",
    }


def dir_size(path: Path) -> int:
    total = 0
    try:
        for root, _dirs, files in os.walk(path, followlinks=False):
            for f in files:
                try:
                    total += os.lstat(os.path.join(root, f)).st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total


async def kill_group(proc: asyncio.subprocess.Process, grace: float = 8.0) -> None:
    if proc.returncode is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        return
    try:
        await asyncio.wait_for(proc.wait(), grace)
    except asyncio.TimeoutError:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        await proc.wait()


async def run_proc(argv: list[str], *, cwd: Path, env: dict[str, str],
                   on_line: Callable[[str], None] | None = None, tail: int = 40) -> tuple[int, list[str]]:
    """Run argv (no shell), stream merged output line by line, kill the whole group on cancel."""
    proc = await asyncio.create_subprocess_exec(
        *argv, cwd=str(cwd), env=env, stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        start_new_session=True, limit=1 << 20,
    )
    lines: deque[str] = deque(maxlen=tail)
    try:
        assert proc.stdout is not None
        while True:
            try:
                raw = await proc.stdout.readline()
            except ValueError:  # line longer than the stream limit: drop it, keep going
                continue
            if not raw:
                break
            line = raw.decode("utf-8", "replace").rstrip()
            if line:
                lines.append(line)
                if on_line:
                    on_line(line)
        rc = await proc.wait()
        return rc, list(lines)
    finally:
        if proc.returncode is None:
            await asyncio.shield(kill_group(proc))


async def capture(argv: list[str], *, cwd: Path, env: dict[str, str], timeout: float = 45.0,
                  max_bytes: int = 8 << 20) -> tuple[int, bytes]:
    """Run argv, return (rc, stdout). Hard timeout; output capped."""
    proc = await asyncio.create_subprocess_exec(
        *argv, cwd=str(cwd), env=env, stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, start_new_session=True,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
        return proc.returncode or 0, out[:max_bytes]
    except asyncio.TimeoutError:
        await kill_group(proc, 2.0)
        return 124, b""
    finally:
        if proc.returncode is None:
            await asyncio.shield(kill_group(proc, 2.0))


async def watch_dir(jobdir: Path, report: Report, interval: float = 3.0) -> None:
    """Report directory growth so stall detection works for tools without usable progress."""
    while True:
        await asyncio.sleep(interval)
        report(Progress(done=await asyncio.to_thread(dir_size, jobdir)))
