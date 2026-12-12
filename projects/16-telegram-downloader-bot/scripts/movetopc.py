#!/usr/bin/env python3
"""Move clean downloader job folders to the owner's PC with restricted rsync.

Registered in scripts.toml as ``movetopc.py`` (needs_url=false, user_args=true).
Chat entry point is ``/movetopc`` (alias) or ``/script movetopc.py``.

Safety contract:
  * only jobs whose DB state is ``clean`` are candidates;
  * active/paused/scanning/quarantined/failed/cancelled jobs are never touched;
  * the PC is contacted over SSH with a dedicated key and a restricted
    receiver on the PC (df + manifest + rrsync write-only into one folder);
  * PC free space must cover the selected bytes plus a configured margin;
  * a destination folder that already exists with different content is a
    collision: that job is skipped, never overwritten and never deleted;
  * source folders are parked in trash/ only after the PC manifest (relative path,
    size, sha256 for every file) exactly matches the local manifest.

Arguments (validated here, never shell text): ``dry``/``check`` for preflight
only, and ``only:<dirname>`` to move one clean job folder.
"""
from __future__ import annotations

import fcntl
import hashlib
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tomllib
from pathlib import Path

DEFAULTS = {
    "host": "",
    "user": "test",
    "port": 2222,
    "target": "~/Downloads/downloaderBot",
    "key_file": "/etc/dlbot/movetopc_ed25519",
    "known_hosts": "/etc/dlbot/movetopc_known_hosts",
    "margin_gb": 1.0,
}
DIRNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024  # type: ignore[assignment]
    return f"{n} B"


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    path = Path(os.environ.get("DLBOT_CONFIG", "/etc/dlbot/config.toml"))
    try:
        data = tomllib.loads(path.read_text())
    except (OSError, tomllib.TOMLDecodeError):
        data = {}
    section = data.get("movetopc") or {}
    if isinstance(section, dict):
        cfg.update({k: v for k, v in section.items() if k in DEFAULTS})
    return cfg


def downloads_root() -> Path:
    return Path(os.environ.get("DLBOT_DOWNLOADS", "/srv/downloads")).resolve()


def db_path() -> Path:
    return Path(os.environ.get("DLBOT_DB", "/var/lib/dlbot/jobs.db"))


def parse_args(argv: list[str]) -> tuple[bool, str | None]:
    dry = False
    only: str | None = None
    for arg in argv:
        if arg in ("dry", "check", "--dry-run"):
            dry = True
        elif arg.startswith("only:"):
            only = arg[5:]
            if not DIRNAME_RE.match(only) or ".." in only:
                raise SystemExit(f"movetopc: bad only:<dirname> {only!r}")
        elif arg == "--":
            continue
        else:
            raise SystemExit(f"movetopc: unknown argument {arg!r} (use dry or only:<dirname>)")
    return dry, only


def clean_job_dirs(only: str | None) -> list[tuple[int, str, Path]]:
    root = downloads_root()
    current = os.environ.get("DLBOT_JOB_ID", "")
    con = sqlite3.connect(f"file:{db_path()}?mode=ro", uri=True, timeout=10)
    try:
        rows = con.execute(
            "SELECT id, dirname, adapter, options FROM jobs WHERE state='clean' AND dirname IS NOT NULL ORDER BY id"
        ).fetchall()
    finally:
        con.close()
    out: list[tuple[int, str, Path]] = []
    for job_id, dirname, adapter, options in rows:
        if str(job_id) == current:
            continue
        if adapter == "script" and '"movetopc.py"' in (options or ""):
            continue  # previous movetopc report folders are not downloads
        if only and dirname != only:
            continue
        if not dirname or "/" in dirname or dirname.startswith(".") or not DIRNAME_RE.match(dirname):
            continue
        path = (root / dirname).resolve()
        if root not in path.parents:
            continue
        out.append((int(job_id), str(dirname), path))
    return out


def manifest(path: Path) -> tuple[list[str], int, int, str | None]:
    """Return (manifest lines, file count, total bytes, problem)."""
    lines: list[str] = []
    total = 0
    if not path.exists():
        return lines, 0, 0, "missing on server"
    if path.is_symlink() or not path.is_dir():
        return lines, 0, 0, "not a real directory"
    for dirpath, dirnames, filenames in os.walk(path):
        dirnames.sort()
        for name in sorted(dirnames):
            if (Path(dirpath) / name).is_symlink():
                return lines, 0, 0, f"symlink directory {name!r} refused"
        for name in sorted(filenames):
            file = Path(dirpath) / name
            if file.is_symlink() or not file.is_file():
                return lines, 0, 0, f"non-regular file {name!r} refused"
            rel = file.relative_to(path).as_posix()
            digest = hashlib.sha256()
            size = 0
            with file.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    digest.update(chunk)
                    size += len(chunk)
            lines.append(f"{digest.hexdigest()} {size} {rel}")
            total += size
    lines.sort()
    return lines, len(lines), total, None


def ssh_base(cfg: dict) -> list[str]:
    return [
        "ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
        "-o", f"UserKnownHostsFile={cfg['known_hosts']}",
        "-o", "IdentitiesOnly=yes", "-o", "ConnectTimeout=10",
        "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4",
        "-i", str(cfg["key_file"]), "-p", str(cfg["port"]),
        f"{cfg['user']}@{cfg['host']}",
    ]


def run(cmd: list[str], timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)


def remote_df(cfg: dict) -> int:
    proc = run(ssh_base(cfg) + ["movetopc-df"], timeout=30)
    if proc.returncode != 0:
        raise RuntimeError(f"PC unreachable or receiver refused df: {(proc.stderr or proc.stdout).strip()[:200]}")
    try:
        return int(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise RuntimeError(f"bad df reply from PC receiver: {proc.stdout.strip()[:200]!r}") from None


def remote_manifest(cfg: dict, dirname: str) -> list[str]:
    proc = run(ssh_base(cfg) + [f"movetopc-manifest {dirname}"], timeout=3600)
    if proc.returncode != 0:
        raise RuntimeError(f"PC manifest failed for {dirname}: {(proc.stderr or proc.stdout).strip()[:200]}")
    return sorted(line for line in proc.stdout.splitlines() if line.strip())


def rsync_job(cfg: dict, path: Path, dirname: str) -> None:
    ssh_cmd = " ".join(ssh_base(cfg)[:-1])  # rsync -e takes the ssh command without host
    proc = run([
        "rsync", "-a", "--partial", "-e", ssh_cmd,  # no --protect-args: rrsync disables -s
        f"{path}/", f"{cfg['user']}@{cfg['host']}:{dirname}/",
    ], timeout=6 * 3600)
    if proc.returncode != 0:
        raise RuntimeError(f"rsync failed for {dirname}: {(proc.stderr or proc.stdout).strip()[-300:]}")


def main(argv: list[str]) -> int:
    dry, only = parse_args(argv)
    cfg = load_config()
    report: list[str] = []
    failures: list[str] = []

    def note(line: str) -> None:
        print(line, flush=True)
        report.append(line)

    lock_path = Path(os.environ.get("DLBOT_MOVETOPC_LOCK", "/var/lib/dlbot/movetopc.lock"))
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_fh = lock_path.open("w")
    try:
        fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("movetopc: another move is already running")
        return 1

    try:
        jobs = clean_job_dirs(only)
        planned: list[tuple[int, str, Path, list[str], int, int]] = []
        failures: list[str] = []
        already_moved = 0
        total_bytes = 0
        total_files = 0
        for job_id, dirname, path in jobs:
            lines, files, size, problem = manifest(path)
            if problem == "missing on server":
                already_moved += 1  # clean DB row whose folder was already moved/deleted
                continue
            if problem:
                failures.append(f"#{job_id} {dirname}: skipped ({problem})")
                continue
            planned.append((job_id, dirname, path, lines, files, size))
            total_bytes += size
            total_files += files
        if already_moved:
            note(f"{already_moved} clean job folder(s) already moved (missing on server); skipped.")
        if not planned and not failures:
            note("Nothing to move.")
            return 0
        if not cfg["host"]:
            raise RuntimeError("movetopc is not configured: set [movetopc] host in /etc/dlbot/config.toml")
        if not Path(str(cfg["key_file"])).exists():
            raise RuntimeError(f"movetopc key missing: {cfg['key_file']}")
        if not Path(str(cfg["known_hosts"])).exists():
            raise RuntimeError(f"movetopc known_hosts missing: {cfg['known_hosts']}")
        if shutil.which("rsync") is None or shutil.which("ssh") is None:
            raise RuntimeError("rsync/ssh client missing on the downloader server")

        free = remote_df(cfg)
        margin = int(float(cfg["margin_gb"]) * 1024**3)
        note(f"PC {cfg['user']}@{cfg['host']}:{cfg['target']} is alive; free {human(free)}")
        note(f"Clean job folders selected: {len(planned)} ({total_files} files, {human(total_bytes)})")
        if free < total_bytes + margin:
            raise RuntimeError(
                f"not enough PC free space: need {human(total_bytes + margin)} "
                f"including {human(margin)} margin, have {human(free)}; nothing copied or deleted"
            )
        if dry:
            for job_id, dirname, _path, _lines, files, size in planned:
                note(f"  would move #{job_id} {dirname} ({files} files, {human(size)})")
            note("Dry run only: nothing copied, nothing deleted.")
            return 1 if failures else 0
        if not planned:
            note("Nothing to move.")
            return 1 if failures else 0

        moved_bytes = 0
        moved_jobs = 0
        for job_id, dirname, path, lines, files, size in planned:
            try:
                existing = remote_manifest(cfg, dirname)
                if existing and existing != lines:
                    failures.append(f"#{job_id} {dirname}: PC folder already exists with different content; skipped, source kept")
                    continue
                if existing != lines:
                    rsync_job(cfg, path, dirname)
                    verified = remote_manifest(cfg, dirname)
                    if verified != lines:
                        failures.append(f"#{job_id} {dirname}: verification mismatch after copy; source kept")
                        continue
                # Verified identical on the PC: mark moved by parking the source
                # in trash/; only /delete empties trash, nothing is deleted here.
                trash = downloads_root() / "trash"
                trash.mkdir(exist_ok=True)
                dest = trash / dirname
                n = 2
                while dest.exists() or dest.is_symlink():
                    dest = trash / f"{dirname}-{n}"
                    n += 1
                shutil.move(str(path), str(dest))
                moved_jobs += 1
                moved_bytes += size
                note(f"Moved #{job_id} {dirname} ({files} files, {human(size)}); source in trash/ (use /delete to empty)")
            except Exception as exc:  # noqa: BLE001 - report per job, keep going
                failures.append(f"#{job_id} {dirname}: {exc}; source kept")
        note(f"Done: moved {moved_jobs}/{len(planned)} job folders, {human(moved_bytes)}; "
             f"PC free space before move was {human(free)}")
        for failure in failures:
            note(f"⚠️ {failure}")
        return 1 if failures else 0
    except Exception as exc:  # noqa: BLE001
        for failure in failures:
            note(f"⚠️ {failure}")
        note(f"movetopc failed: {exc}")  # last line: bot uses it as the error
        return 1
    finally:
        job_dir = os.environ.get("DLBOT_JOB_DIR")
        if job_dir and report:
            try:
                Path(job_dir, "movetopc-report.txt").write_text("\n".join(report) + "\n")
            except OSError:
                pass
        lock_fh.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
