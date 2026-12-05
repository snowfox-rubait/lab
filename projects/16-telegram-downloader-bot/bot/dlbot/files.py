"""File browser core for /files: jailed, read-only listing of the downloads root.

Security model: every path is resolved (symlinks followed) and must stay
inside the downloads root. Entries that escape the root, and anything that is
not a regular file or directory (FIFOs, sockets, devices), are invisible and
unsendable. Sendability is re-checked at upload time, never trusted from the
listing.
"""
from __future__ import annotations

import os
import re
import stat
import time
from dataclasses import dataclass
from pathlib import Path

PARTIAL_SUFFIXES = (".aria2", ".part", ".ytdl", ".tmp")
_JOBNUM = re.compile(r"^(\d+)-")


class FileBrowserError(Exception):
    """A listing/send refusal with a user-facing message."""


class TooBig(FileBrowserError):
    def __init__(self, size: int):
        super().__init__("file too big")
        self.size = size


@dataclass
class Entry:
    name: str
    rel: str  # posix path relative to the downloads root
    is_dir: bool
    size: int | None
    mtime: float
    partial: bool = False


def resolve_inside(root: Path, rel: str) -> Path | None:
    """Resolve rel under root; return None if it escapes the root."""
    if not rel:
        return root.resolve()
    if rel.startswith("/") or "\x00" in rel:
        return None
    root_r = root.resolve()
    cand = (root_r / rel).resolve()
    if cand != root_r and not cand.is_relative_to(root_r):
        return None
    return cand


def _is_partial(path: Path) -> bool:
    if path.name.lower().endswith(PARTIAL_SUFFIXES):
        return True
    return path.with_name(path.name + ".aria2").exists()


def list_entries(root: Path, rel: str) -> list[Entry]:
    """List one directory inside the root, dirs first.

    Root-level job dirs sort by job number descending (newest job first);
    other dirs sort by name; files sort by modification time descending.
    """
    d = resolve_inside(root, rel)
    if d is None or not d.is_dir():
        raise FileBrowserError("directory not found")
    root_r = root.resolve()
    entries: list[Entry] = []
    try:
        scanned = list(os.scandir(d))
    except OSError as e:
        raise FileBrowserError(f"cannot list directory: {e.strerror or e}") from None
    for e in scanned:
        try:
            st = e.stat(follow_symlinks=True)
        except OSError:
            continue
        p = Path(e.path).resolve()
        if p != root_r and not p.is_relative_to(root_r):
            continue  # symlink escape: invisible
        rel_e = p.relative_to(root_r).as_posix()
        if stat.S_ISDIR(st.st_mode):
            entries.append(Entry(e.name, rel_e, True, None, st.st_mtime))
        elif stat.S_ISREG(st.st_mode):
            entries.append(Entry(e.name, rel_e, False, st.st_size, st.st_mtime,
                                 _is_partial(Path(e.path))))
        # anything else (fifo, socket, device) is skipped

    def dir_key(e: Entry) -> tuple[int, str]:
        if rel:
            return (0, e.name.lower())
        m = _JOBNUM.match(e.name)
        return (-int(m.group(1)) if m else 0, e.name.lower())

    entries.sort(key=lambda e: (0, dir_key(e)) if e.is_dir else (1, (-e.mtime, e.name.lower())))
    return entries


def paginate(entries: list[Entry], page: int, page_size: int) -> tuple[list[Entry], int, int]:
    """Return (page entries, clamped page, page count)."""
    page_size = max(1, page_size)
    pages = max(1, (len(entries) + page_size - 1) // page_size)
    page = min(max(0, page), pages - 1)
    return entries[page * page_size:(page + 1) * page_size], page, pages


def check_sendable(root: Path, rel: str, max_bytes: int) -> tuple[Path, int]:
    """Re-validate a file at upload time. Raises FileBrowserError/TooBig."""
    p = resolve_inside(root, rel)
    if p is None:
        raise FileBrowserError("outside the downloads folder")
    try:
        st = p.stat()
    except OSError:
        raise FileBrowserError("file not found") from None
    if not stat.S_ISREG(st.st_mode):
        raise FileBrowserError("not a file")
    if _is_partial(p):
        raise FileBrowserError("still downloading")
    if st.st_size > max_bytes:
        raise TooBig(st.st_size)
    return p, st.st_size


def breadcrumb(rel: str) -> str:
    return "downloads" + (f"/{rel}" if rel else "")


def truncate_label(name: str, limit: int = 34) -> str:
    return name if len(name) <= limit else name[:limit - 1] + "…"


def fmt_mtime(ts: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(ts))
