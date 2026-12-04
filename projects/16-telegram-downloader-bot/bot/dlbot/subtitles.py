"""Subtitle transcript helpers shared by the yt-dlp adapter and sub.py."""
from __future__ import annotations

import html
import re
from pathlib import Path

TIMESTAMP = re.compile(
    r"^\d{2}:\d{2}:\d{2}[,.]\d{3}\s+-->\s+\d{2}:\d{2}:\d{2}[,.]\d{3}"
)
TAG = re.compile(r"<[^>]+>")
SPACE = re.compile(r"\s+")
SUBTITLE_FILE = re.compile(r"^(?P<base>.*)\.[A-Za-z0-9_-]+\.(?:srt|vtt)$", re.I)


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


def _subtitle_base(path: Path) -> str:
    m = SUBTITLE_FILE.match(path.name)
    return m.group("base") if m else path.stem


def write_transcripts(jobdir: Path) -> int:
    """Parse downloaded subtitle files into transcripts/*.txt and delete raw subs.

    Raw subtitle files are deleted only after a non-empty transcript is written.
    If parsing yields no text, the raw file is kept for diagnosis/retry.
    """
    groups: dict[str, list[Path]] = {}
    for path in sorted([*jobdir.glob("*.srt"), *jobdir.glob("*.vtt")]):
        if path.is_file():
            groups.setdefault(_subtitle_base(path), []).append(path)
    if not groups:
        return 0
    transcripts = jobdir / "transcripts"
    written = 0
    for files in groups.values():
        subtitle = pick_subtitle(files)
        text = clean_srt_text(subtitle.read_text(encoding="utf-8", errors="replace"))
        if not text.strip():
            continue
        transcripts.mkdir(parents=True, exist_ok=True)
        (transcripts / output_name(subtitle)).write_text(text, encoding="utf-8")
        written += 1
        for raw in files:
            raw.unlink(missing_ok=True)
    return written
