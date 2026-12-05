#!/usr/bin/env python3
"""Download a Google Drive file or folder with gdown.

Bot contract: run by dlbot's ScriptAdapter with cwd = the job directory and
DLBOT_JOB_DIR set. Only drive.google.com / docs.google.com URLs are accepted;
the bot already SSRF-checked the URL, and this script re-validates the host.
Public/shared links work without cookies; when the job carries a cookie
profile, DLBOT_COOKIE_FILE is passed through as gdown's cookies file.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

ALLOWED_HOSTS = {"drive.google.com", "docs.google.com"}


def classify_url(url: str) -> str:
    """Return 'file' or 'folder'; raise ValueError for anything else."""
    u = urlsplit(url.strip())
    if u.scheme.lower() != "https" or (u.hostname or "").lower() not in ALLOWED_HOSTS:
        raise ValueError("only https://drive.google.com or https://docs.google.com URLs are accepted")
    return "folder" if "/folders/" in u.path else "file"


def _inside(jobdir: Path, produced: str) -> Path:
    p = Path(produced).resolve()
    if p != jobdir and not p.is_relative_to(jobdir):
        raise ValueError("downloaded file escaped the job directory")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download a Google Drive file or folder")
    parser.add_argument("--output-dir", default=None, help="job directory (default: DLBOT_JOB_DIR or cwd)")
    parser.add_argument("url")
    args = parser.parse_args(argv)

    try:
        kind = classify_url(args.url)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2

    try:
        import gdown
    except ImportError:
        print("gdown is not installed", file=sys.stderr)
        return 1

    jobdir = Path(args.output_dir or os.environ.get("DLBOT_JOB_DIR") or Path.cwd()).resolve()
    jobdir.mkdir(parents=True, exist_ok=True)
    cookie_file = os.environ.get("DLBOT_COOKIE_FILE")
    cookies = cookie_file if cookie_file and Path(cookie_file).is_file() else None

    try:
        if kind == "folder":
            produced = gdown.download_folder(args.url, output=str(jobdir), quiet=False,
                                             use_cookies=bool(cookies), cookies_file=cookies)
            files = [_inside(jobdir, p) for p in (produced or []) if isinstance(p, str)]
            if not files:
                print("Drive folder download produced no files", file=sys.stderr)
                return 1
            print(f"Downloaded {len(files)} file(s) from Drive folder")
        else:
            out = gdown.download(args.url, output=str(jobdir) + "/", quiet=False,
                                 use_cookies=bool(cookies), cookies_file=cookies)
            if not out or not isinstance(out, str):
                print("Drive download failed (no output file)", file=sys.stderr)
                return 1
            p = _inside(jobdir, out)
            print(f"Downloaded: {p.name} ({p.stat().st_size} bytes)")
        return 0
    except Exception as e:  # noqa: BLE001 - last line becomes the job error
        first = (str(e).splitlines() or [type(e).__name__])[0]
        print(f"gdown failed: {type(e).__name__}: {first}"[:300], file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
