#!/usr/bin/env python3
"""Download English subtitles for one URL and write a cleaned transcript.

Bot contract: run by dlbot's ScriptAdapter with cwd = the job directory and
DLBOT_JOB_DIR set. The transcript is written to <jobdir>/transcripts/*.txt.
Cookies, when the job has a profile/selector, arrive as DLBOT_COOKIE_FILE;
this script never reads browser profiles.
"""
from __future__ import annotations

import argparse
import html
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

TIMESTAMP = re.compile(
    r"^\d{2}:\d{2}:\d{2}[,.]\d{3}\s+-->\s+\d{2}:\d{2}:\d{2}[,.]\d{3}"
)
TAG = re.compile(r"<[^>]+>")
SPACE = re.compile(r"\s+")


def clean_srt_text(text: str) -> str:
    out: list[str] = []
    last = ""
    for raw in text.splitlines():
        line = SPACE.sub(" ", html.unescape(TAG.sub("", raw))).strip()
        if not line or line.isdigit() or TIMESTAMP.match(line):
            continue
        if line in {"WEBVTT", "Kind: captions", "Language: en"} or line.startswith(("NOTE", "STYLE")):
            continue
        if line == last:  # rolling auto-captions repeat the previous line
            continue
        out.append(line)
        last = line
    return "\n".join(out) + ("\n" if out else "")


def clean_subtitle(input_file: Path, output_file: Path) -> None:
    output_file.write_text(clean_srt_text(input_file.read_text(encoding="utf-8", errors="replace")), encoding="utf-8")


def output_name(subtitle: Path) -> str:
    name = re.sub(r"\.[^.]+\.(srt|vtt)$", ".txt", subtitle.name)
    name = name.replace("/", "_").replace("\\", "_").strip() or "transcript.txt"
    return name if name.endswith(".txt") else name + ".txt"


def pick_subtitle(files: list[Path]) -> Path:
    def key(p: Path) -> tuple[int, int]:
        exact_en = 1 if re.search(r"\.en\.(srt|vtt)$", p.name) else 0
        return (exact_en, p.stat().st_size)

    return max(files, key=key)


def build_command(url: str, tmpdir: Path, cookie_file: str | None) -> list[str]:
    cmd = [
        "yt-dlp",
        "--ignore-config",
        "--no-playlist",
        "--skip-download",
        "--write-subs",
        "--write-auto-subs",
        "--sub-langs", "en",
        "--sub-format", "vtt/srt/best",
        "--retries", "3",
        "--retry-sleep", "5",
        "--sleep-requests", "1",
        "--no-progress",
        "-o", str(tmpdir / "%(title)s [%(id)s].%(ext)s"),
    ]
    if cookie_file and Path(cookie_file).is_file():
        cmd += ["--cookies", cookie_file]
    cmd += ["--", url]
    return cmd


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download subtitles and write a cleaned transcript")
    parser.add_argument("--output-dir", default=None, help="job directory (default: DLBOT_JOB_DIR or cwd)")
    parser.add_argument("url")
    args = parser.parse_args(argv)

    if shutil.which("yt-dlp") is None:
        print("yt-dlp is not installed", file=sys.stderr)
        return 1

    jobdir = Path(args.output_dir or os.environ.get("DLBOT_JOB_DIR") or Path.cwd()).resolve()
    transcripts = jobdir / "transcripts"
    tmpdir = jobdir / ".subtitle-tmp"
    transcripts.mkdir(parents=True, exist_ok=True)
    if tmpdir.exists():
        shutil.rmtree(tmpdir)
    tmpdir.mkdir(parents=True)

    try:
        result = subprocess.run(
            build_command(args.url, tmpdir, os.environ.get("DLBOT_COOKIE_FILE")),
            cwd=jobdir,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=1800,
        )
        subtitle_files = sorted([*tmpdir.glob("*.srt"), *tmpdir.glob("*.vtt")])
        if result.returncode != 0 and not subtitle_files:
            tail = "\n".join((result.stdout or "").splitlines()[-8:])
            print(tail or f"yt-dlp exited with {result.returncode}", file=sys.stderr)
            return result.returncode

        if not subtitle_files:
            print("No English subtitles found for this URL", file=sys.stderr)
            return 2

        subtitle = pick_subtitle(subtitle_files)
        output = transcripts / output_name(subtitle)
        clean_subtitle(subtitle, output)
        if not output.read_text(encoding="utf-8").strip():
            print("Subtitle file contained no transcript text", file=sys.stderr)
            return 3
        print(f"Transcript: {output}")
        return 0
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
