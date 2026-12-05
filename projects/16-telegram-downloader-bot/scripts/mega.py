#!/usr/bin/env python3
"""Download a public MEGA file or folder link with megatools (megadl).

Bot contract: run by dlbot's ScriptAdapter with cwd = the job directory and
DLBOT_JOB_DIR set. Only MEGA hosts are accepted; the bot already
SSRF-checked the URL, and this script re-validates the host.
Password-protected links are not supported (no secrets from chat).
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

ALLOWED_HOSTS = {".".join(("mega", "nz")), ".".join(("mega", "co", "nz"))}


def validate_url(url: str) -> str:
    u = urlsplit(url.strip())
    if u.scheme.lower() != "https" or (u.hostname or "").lower() not in ALLOWED_HOSTS:
        raise ValueError("only https MEGA URLs are accepted")
    return url.strip()


def build_command(url: str, jobdir: Path) -> list[str]:
    return ["megadl", "--path", str(jobdir), "--", url]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download a public MEGA link")
    parser.add_argument("--output-dir", default=None, help="job directory (default: DLBOT_JOB_DIR or cwd)")
    parser.add_argument("url")
    args = parser.parse_args(argv)

    try:
        url = validate_url(args.url)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2

    if shutil.which("megadl") is None:
        print("megatools (megadl) is not installed", file=sys.stderr)
        return 1

    jobdir = Path(args.output_dir or os.environ.get("DLBOT_JOB_DIR") or Path.cwd()).resolve()
    jobdir.mkdir(parents=True, exist_ok=True)
    before = {p for p in jobdir.rglob("*") if p.is_file()}

    result = subprocess.run(
        build_command(url, jobdir),
        cwd=jobdir,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=3600,
    )
    if result.returncode != 0:
        tail = "\n".join((result.stdout or "").splitlines()[-8:])
        print(tail or f"megadl exited with {result.returncode}", file=sys.stderr)
        return result.returncode

    new_files = [p for p in jobdir.rglob("*") if p.is_file() and p not in before]
    escaped = [p for p in new_files if not p.resolve().is_relative_to(jobdir)]
    if escaped:
        print("downloaded file escaped the job directory", file=sys.stderr)
        return 1
    if not new_files:
        print("MEGA download produced no files", file=sys.stderr)
        return 1
    total = sum(p.stat().st_size for p in new_files)
    print(f"Downloaded {len(new_files)} file(s) from MEGA ({total} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
