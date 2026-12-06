#!/usr/bin/env python3
"""Download subtitles for one URL and write a cleaned transcript.

Bot contract: run by dlbot's ScriptAdapter with cwd = the job directory and
DLBOT_JOB_DIR set. The transcript is written to <jobdir>/transcripts/*.txt.
With the `list` selection, available subtitle languages are written to
<jobdir>/transcripts/subtitle-languages.txt instead. Cookies, when the job
has a profile/selector, arrive as DLBOT_COOKIE_FILE; this script never reads
browser profiles.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from dlbot.subtitles import clean_srt_text, clean_subtitle, output_name, pick_subtitle

DEFAULT_LANG = "en"
LANG_RE = re.compile(r"^[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})*$")
SPACE = re.compile(r"\s+")


def normalize_selection(selection: str | None) -> tuple[str, str | None]:
    """Return (mode, language). No selection means English."""
    if selection is None:
        return "download", DEFAULT_LANG
    token = selection.strip()
    if token.lower() == "list":
        return "list", None
    if token.lower() == "all" or not LANG_RE.match(token):
        raise ValueError("Use /script sub.py <url> list or /script sub.py <url> <lang> (for example bn).")
    return "download", token


def build_command(url: str, tmpdir: Path, cookie_file: str | None, lang: str = DEFAULT_LANG) -> list[str]:
    cmd = [
        "yt-dlp",
        "--ignore-config",
        "--no-playlist",
        "--skip-download",
        "--write-subs",
        "--write-auto-subs",
        "--sub-langs", lang,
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


def build_list_command(url: str, cookie_file: str | None) -> list[str]:
    cmd = [
        "yt-dlp",
        "--ignore-config",
        "--no-playlist",
        "--skip-download",
        "--dump-single-json",
        "--no-warnings",
        "--retries", "3",
        "--retry-sleep", "5",
        "--sleep-requests", "1",
    ]
    if cookie_file and Path(cookie_file).is_file():
        cmd += ["--cookies", cookie_file]
    cmd += ["--", url]
    return cmd


def _language_rows(mapping: Any) -> list[tuple[str, str, list[str]]]:
    if not isinstance(mapping, dict):
        return []
    rows: list[tuple[str, str, list[str]]] = []
    for code in sorted((str(k) for k in mapping.keys()), key=str.lower):
        raw = mapping.get(code) or []
        exts: list[str] = []
        name = ""
        if isinstance(raw, list):
            for item in raw:
                if not isinstance(item, dict):
                    continue
                ext = item.get("ext")
                if ext and str(ext) not in exts:
                    exts.append(str(ext))
                if not name and item.get("name"):
                    name = SPACE.sub(" ", str(item["name"])).strip()
        elif isinstance(raw, dict):
            exts = sorted(str(k) for k in raw.keys())
        rows.append((code, name, sorted(exts)))
    return rows


def parse_languages(info: dict[str, Any]) -> tuple[list[tuple[str, str, list[str]]], list[tuple[str, str, list[str]]]]:
    return _language_rows(info.get("subtitles")), _language_rows(info.get("automatic_captions"))


def format_language_list(info: dict[str, Any]) -> str:
    title = SPACE.sub(" ", str(info.get("title") or "Untitled")).strip()
    video_id = str(info.get("id") or "").strip()
    header = f"Subtitle languages for {title}" + (f" [{video_id}]" if video_id else "")
    manual, auto = parse_languages(info)
    lines = [header, ""]
    if not manual and not auto:
        lines.append("No subtitles available for this URL.")
        return "\n".join(lines) + "\n"

    def add_section(label: str, rows: list[tuple[str, str, list[str]]]) -> None:
        lines.append(label)
        if not rows:
            lines.append("- none")
            return
        for code, name, exts in rows:
            label_text = f"{code} — {name}" if name else code
            suffix = f" ({', '.join(exts)})" if exts else ""
            lines.append(f"- {label_text}{suffix}")

    add_section("Manual:", manual)
    lines.append("")
    add_section("Auto-generated:", auto)
    lines.extend(["", "Download one with: /script sub.py <url> <lang>", "No language means en."])
    return "\n".join(lines) + "\n"


def list_languages(url: str, cookie_file: str | None, transcripts: Path) -> int:
    result = subprocess.run(
        build_list_command(url, cookie_file),
        cwd=transcripts.parent,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=300,
    )
    if result.returncode != 0:
        tail = "\n".join(((result.stderr or "") + "\n" + (result.stdout or "")).splitlines()[-8:])
        print(tail or f"yt-dlp exited with {result.returncode}", file=sys.stderr)
        return result.returncode
    try:
        info = json.loads(result.stdout)
    except json.JSONDecodeError:
        print("Could not parse subtitle list from yt-dlp", file=sys.stderr)
        return 1
    if not isinstance(info, dict):
        print("Could not parse subtitle list from yt-dlp", file=sys.stderr)
        return 1
    output = transcripts / "subtitle-languages.txt"
    output.write_text(format_language_list(info), encoding="utf-8")
    print(f"Subtitle languages: {output}")
    return 0


def pick_subtitle_for_language(files: list[Path], lang: str) -> Path:
    pattern = re.compile(rf"\.{re.escape(lang)}\.(srt|vtt)$", re.I)
    matching = [p for p in files if pattern.search(p.name)]
    if matching:
        return max(matching, key=lambda p: p.stat().st_size)
    return pick_subtitle(files)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download subtitles and write a cleaned transcript")
    parser.add_argument("--output-dir", default=None, help="job directory (default: DLBOT_JOB_DIR or cwd)")
    parser.add_argument("url")
    parser.add_argument("selection", nargs="?", default=None,
                        help="list, or a subtitle language code (default: en)")
    args = parser.parse_args(argv)

    try:
        mode, lang = normalize_selection(args.selection)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2

    if shutil.which("yt-dlp") is None:
        print("yt-dlp is not installed", file=sys.stderr)
        return 1

    jobdir = Path(args.output_dir or os.environ.get("DLBOT_JOB_DIR") or Path.cwd()).resolve()
    transcripts = jobdir / "transcripts"
    transcripts.mkdir(parents=True, exist_ok=True)
    cookie_file = os.environ.get("DLBOT_COOKIE_FILE")

    if mode == "list":
        return list_languages(args.url, cookie_file, transcripts)

    assert lang is not None
    tmpdir = jobdir / ".subtitle-tmp"
    if tmpdir.exists():
        shutil.rmtree(tmpdir)
    tmpdir.mkdir(parents=True)

    try:
        result = subprocess.run(
            build_command(args.url, tmpdir, cookie_file, lang),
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
            print(f"No subtitles found for language '{lang}' for this URL. "
                  "Run /script sub.py <url> list to see available languages.", file=sys.stderr)
            return 2

        subtitle = pick_subtitle_for_language(subtitle_files, lang)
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
