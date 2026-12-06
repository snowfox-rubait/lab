#!/usr/bin/env python3
"""Download subtitles for one URL, or a batch of channel/playlist videos.

Bot contract: run by dlbot's ScriptAdapter with cwd = the job directory and
DLBOT_JOB_DIR set. Single-video transcripts are written to
<jobdir>/transcripts/*.txt. With the `list` selection, available subtitle
languages are written to <jobdir>/transcripts/subtitle-languages.txt. With
`last<n>`, per-video transcripts are written under <jobdir>/batch-transcripts/,
plus <jobdir>/transcripts/batch-index.txt and <jobdir>/transcripts.zip for
send-back. Cookies, when the job has a profile/selector, arrive as
DLBOT_COOKIE_FILE; this script never reads browser profiles.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from dlbot.subtitles import clean_srt_text, clean_subtitle, output_name, pick_subtitle

DEFAULT_LANG = "en"
MAX_BATCH = 500
BATCH_SOFT_DEADLINE_SECONDS = 330 * 60
BATCH_VIDEO_TIMEOUT = 300
LANG_RE = re.compile(r"^[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})*$")
LAST_RE = re.compile(r"^last([1-9][0-9]*)$", re.I)
SPACE = re.compile(r"\s+")
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}


def normalize_selections(selections: list[str] | None) -> tuple[str, str | None, int | None]:
    """Return (mode, language, batch_n). No selection means English."""
    tokens = [s.strip() for s in (selections or []) if s.strip()]
    if not tokens:
        return "download", DEFAULT_LANG, None
    if any(t.lower() == "list" for t in tokens):
        if len(tokens) == 1:
            return "list", None, None
        raise ValueError("Use /script sub.py <url> [list|<lang>|last<n> [lang]] with n from 1 to 500.")
    if len(tokens) > 2:
        raise ValueError("Use /script sub.py <url> [list|<lang>|last<n> [lang]] with n from 1 to 500.")
    lang: str | None = None
    batch_n: int | None = None
    for token in tokens:
        m = LAST_RE.match(token)
        if m:
            if batch_n is not None:
                raise ValueError("Use only one last<n> selection.")
            batch_n = int(m.group(1))
            if batch_n < 1 or batch_n > MAX_BATCH:
                raise ValueError(f"last<n> must be from 1 to {MAX_BATCH}.")
            continue
        if token.lower() == "all" or not LANG_RE.match(token):
            raise ValueError("Use /script sub.py <url> [list|<lang>|last<n> [lang]] with n from 1 to 500.")
        if lang is not None:
            raise ValueError("Use only one subtitle language.")
        lang = token
    if batch_n is not None:
        return "batch", lang or DEFAULT_LANG, batch_n
    return "download", lang or DEFAULT_LANG, None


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


def normalize_batch_url(url: str) -> str:
    u = urlsplit(url.strip())
    host = (u.hostname or "").lower()
    if host not in YOUTUBE_HOSTS:
        return url.strip()
    path = u.path.rstrip("/")
    if re.fullmatch(r"/@[^/]+", path) or re.fullmatch(r"/channel/[^/]+", path) \
            or re.fullmatch(r"/c/[^/]+", path) or re.fullmatch(r"/user/[^/]+", path):
        return urlunsplit(("https", "www.youtube.com", path + "/videos", "", ""))
    return url.strip()


def build_batch_list_command(url: str, cookie_file: str | None, batch_n: int) -> list[str]:
    cmd = [
        "yt-dlp",
        "--ignore-config",
        "--flat-playlist",
        "--playlist-items", f"1:{batch_n}",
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


def download_transcript(url: str, jobdir: Path, cookie_file: str | None, lang: str,
                        output_dir: Path, *, timeout: int = 1800) -> tuple[str, Path | None, str, int]:
    """Return (status, output, detail, code). Status: downloaded/no_subtitles/failed."""
    output_dir.mkdir(parents=True, exist_ok=True)
    tmpdir = jobdir / ".subtitle-tmp"
    if tmpdir.exists():
        shutil.rmtree(tmpdir)
    tmpdir.mkdir(parents=True)
    try:
        result = subprocess.run(
            build_command(url, tmpdir, cookie_file, lang),
            cwd=jobdir,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
        )
        subtitle_files = sorted([*tmpdir.glob("*.srt"), *tmpdir.glob("*.vtt")])
        if result.returncode != 0 and not subtitle_files:
            tail = (result.stdout or "").splitlines()
            detail = tail[-1] if tail else f"yt-dlp exited with {result.returncode}"
            return "failed", None, detail[:300], result.returncode
        if not subtitle_files:
            return "no_subtitles", None, f"no {lang} subtitles", 2
        subtitle = pick_subtitle_for_language(subtitle_files, lang)
        output = output_dir / output_name(subtitle)
        clean_subtitle(subtitle, output)
        if not output.read_text(encoding="utf-8").strip():
            return "failed", None, "Subtitle file contained no transcript text", 3
        return "downloaded", output, output.name, 0
    except subprocess.TimeoutExpired:
        return "failed", None, f"subtitle download timed out after {timeout}s", 1
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _entry_url(entry: dict[str, Any], source_url: str) -> str | None:
    for key in ("url", "webpage_url"):
        value = entry.get(key)
        if isinstance(value, str) and value.startswith(("https://", "http://")):
            return value
    video_id = entry.get("id")
    host = (urlsplit(source_url).hostname or "").lower()
    if video_id and host in YOUTUBE_HOSTS:
        return f"https://www.youtube.com/watch?v={video_id}"
    return None


def parse_batch_entries(info: dict[str, Any], source_url: str, batch_n: int) -> list[dict[str, str]]:
    entries = info.get("entries")
    if not isinstance(entries, list):
        return []
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        url = _entry_url(entry, source_url)
        if not url:
            continue
        video_id = str(entry.get("id") or url)
        if video_id in seen:
            continue
        seen.add(video_id)
        title = SPACE.sub(" ", str(entry.get("title") or "Untitled")).strip()[:160]
        out.append({"id": video_id, "title": title, "url": url})
        if len(out) >= batch_n:
            break
    return out


def format_batch_index(info: dict[str, Any], lang: str, batch_n: int,
                       results: list[dict[str, str]], partial: bool) -> str:
    title = SPACE.sub(" ", str(info.get("title") or "Batch subtitles")).strip()
    counts: dict[str, int] = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    lines = [
        f"Subtitle batch for {title}",
        "",
        f"Requested: last{batch_n}",
        f"Language: {lang}",
        f"Enumerated: {len(results)}",
        f"Downloaded: {counts.get('downloaded', 0)}",
        f"No subtitles: {counts.get('no_subtitles', 0)}",
        f"Failed: {counts.get('failed', 0)}",
        f"Not attempted: {counts.get('not_attempted', 0)}",
        f"Partial: {'yes' if partial else 'no'}",
        "",
    ]
    for i, r in enumerate(results, 1):
        detail = f" ({r['detail']})" if r.get("detail") else ""
        lines.append(f"- {i}. {r['id']} — {r['title']}: {r['status']}{detail}")
    return "\n".join(lines) + "\n"


def batch_transcripts(url: str, cookie_file: str | None, jobdir: Path, transcripts: Path,
                      lang: str, batch_n: int, *,
                      deadline_seconds: int = BATCH_SOFT_DEADLINE_SECONDS) -> int:
    batch_url = normalize_batch_url(url)
    result = subprocess.run(
        build_batch_list_command(batch_url, cookie_file, batch_n),
        cwd=jobdir,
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
        print("Could not parse channel/playlist list from yt-dlp", file=sys.stderr)
        return 1
    if not isinstance(info, dict):
        print("Could not parse channel/playlist list from yt-dlp", file=sys.stderr)
        return 1
    entries = parse_batch_entries(info, batch_url, batch_n)
    if not entries:
        print("last<n> needs a channel or playlist URL with videos", file=sys.stderr)
        return 2

    batch_dir = jobdir / "batch-transcripts"
    batch_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_path = jobdir / "batch-checkpoint.json"
    checkpoint: dict[str, Any] = {}
    if checkpoint_path.exists():
        try:
            loaded = json.loads(checkpoint_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                checkpoint = loaded
        except (OSError, json.JSONDecodeError):
            checkpoint = {}

    results: list[dict[str, str]] = []
    downloaded_files: list[Path] = []
    partial = False
    start = time.monotonic()
    for idx, entry in enumerate(entries, 1):
        key = entry["id"]
        saved = checkpoint.get(key)
        if isinstance(saved, dict) and saved.get("status") == "downloaded" and saved.get("file"):
            existing = batch_dir / str(saved["file"])
            if existing.is_file() and existing.stat().st_size > 0:
                downloaded_files.append(existing)
                results.append({**entry, "status": "downloaded", "detail": existing.name})
                print(f"Batch {idx}/{len(entries)}: skipped existing {key}")
                continue
        if isinstance(saved, dict) and saved.get("status") == "no_subtitles":
            results.append({**entry, "status": "no_subtitles", "detail": f"no {lang} subtitles"})
            print(f"Batch {idx}/{len(entries)}: skipped no-subtitles {key}")
            continue
        if time.monotonic() - start > deadline_seconds:
            partial = True
            for remaining in entries[idx - 1:]:
                results.append({**remaining, "status": "not_attempted", "detail": "batch deadline reached"})
            break
        status, output, detail, _code = download_transcript(
            entry["url"], jobdir, cookie_file, lang, batch_dir, timeout=BATCH_VIDEO_TIMEOUT)
        if status == "downloaded" and output is not None:
            downloaded_files.append(output)
            checkpoint[key] = {"status": "downloaded", "file": output.name}
            results.append({**entry, "status": "downloaded", "detail": output.name})
        elif status == "no_subtitles":
            checkpoint[key] = {"status": "no_subtitles"}
            results.append({**entry, "status": "no_subtitles", "detail": detail})
        else:
            partial = True
            results.append({**entry, "status": "failed", "detail": detail[:160]})
        checkpoint_path.write_text(json.dumps(checkpoint, sort_keys=True), encoding="utf-8")
        print(f"Batch {idx}/{len(entries)}: {status} {key}")

    if any(r["status"] in ("failed", "not_attempted") for r in results):
        partial = True
    index_path = transcripts / "batch-index.txt"
    index_path.write_text(format_batch_index(info, lang, batch_n, results, partial), encoding="utf-8")
    zip_path = jobdir / "transcripts.zip"
    if downloaded_files:
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(index_path, arcname="index.txt")
            for path in sorted(downloaded_files):
                if path.resolve().is_relative_to(batch_dir.resolve()):
                    zf.write(path, arcname=f"transcripts/{path.name}")
        print(f"Batch index: {index_path}")
        print(f"Batch zip: {zip_path} ({len(downloaded_files)} transcript(s))")
    else:
        zip_path.unlink(missing_ok=True)
        print(f"Batch index: {index_path} (no transcripts downloaded)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download subtitles and write a cleaned transcript")
    parser.add_argument("--output-dir", default=None, help="job directory (default: DLBOT_JOB_DIR or cwd)")
    parser.add_argument("url")
    parser.add_argument("selections", nargs="*", default=[],
                        help="list, a subtitle language code, and/or last<n> (default: en)")
    args = parser.parse_args(argv)

    try:
        mode, lang, batch_n = normalize_selections(args.selections)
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
    if mode == "batch":
        assert batch_n is not None
        return batch_transcripts(args.url, cookie_file, jobdir, transcripts, lang, batch_n)

    status, output, detail, code = download_transcript(args.url, jobdir, cookie_file, lang, transcripts)
    if status == "downloaded" and output is not None:
        print(f"Transcript: {output}")
        return 0
    if status == "no_subtitles":
        print(f"No subtitles found for language '{lang}' for this URL. "
              "Run /script sub.py <url> list to see available languages.", file=sys.stderr)
        return 2
    print(detail or "subtitle download failed", file=sys.stderr)
    return code or 1


if __name__ == "__main__":
    raise SystemExit(main())
