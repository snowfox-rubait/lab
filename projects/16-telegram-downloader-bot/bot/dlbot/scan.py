"""Post-download scan: sanitize names, flag executables / mismatches / bad archives, optional ClamAV.

Nothing is ever extracted or executed. Archive checks read METADATA only.
Verdict: clean | quarantined (the job directory is moved to downloads/.quarantine/).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tarfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

EXEC_EXT = {".exe", ".scr", ".bat", ".cmd", ".com", ".msi", ".ps1", ".vbs", ".vbe", ".wsf", ".lnk", ".jar",
            ".apk", ".appimage", ".desktop", ".dll", ".sh", ".run", ".pif", ".hta", ".reg"}
# signature -> label, checked against the first bytes of every regular file
EXEC_MAGIC = [(b"\x7fELF", "ELF executable"), (b"MZ", "Windows PE"), (b"#!", "script (shebang)"),
              (b"\xcf\xfa\xed\xfe", "Mach-O"), (b"\xfe\xed\xfa\xcf", "Mach-O"), (b"\xca\xfe\xba\xbe", "Mach-O/Java class")]
# extension -> acceptable leading signatures (offset, bytes)
MEDIA_MAGIC: dict[str, list[tuple[int, bytes]]] = {
    ".jpg": [(0, b"\xff\xd8\xff")], ".jpeg": [(0, b"\xff\xd8\xff")], ".png": [(0, b"\x89PNG")],
    ".gif": [(0, b"GIF8")], ".pdf": [(0, b"%PDF")], ".zip": [(0, b"PK")],
    ".mp4": [(4, b"ftyp")], ".m4a": [(4, b"ftyp")], ".mov": [(4, b"ftyp"), (4, b"moov"), (4, b"free"), (4, b"mdat")],
    ".mkv": [(0, b"\x1a\x45\xdf\xa3")], ".webm": [(0, b"\x1a\x45\xdf\xa3")],
    ".mp3": [(0, b"ID3"), (0, b"\xff\xfb"), (0, b"\xff\xf3"), (0, b"\xff\xf2")],
    ".7z": [(0, b"7z\xbc\xaf")], ".rar": [(0, b"Rar!")], ".webp": [(0, b"RIFF")],
}
_UNSAFE = re.compile(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069\u200b-\u200f]")  # control + bidi + zero-width


@dataclass
class ScanResult:
    verdict: str = "clean"
    findings: list[str] = field(default_factory=list)
    files: int = 0
    size: int = 0
    renamed: int = 0
    notes: list[str] = field(default_factory=list)

    def flag(self, msg: str) -> None:
        self.verdict = "quarantined"
        if len(self.findings) < 20:
            self.findings.append(msg)


def sanitize_names(root: Path) -> int:
    """Rename entries whose names hide their type or break tools (bidi tricks, control chars, leading dot/dash)."""
    n = 0
    for dirpath, dirs, files in os.walk(root, topdown=False):
        for name in [*files, *dirs]:
            new = _UNSAFE.sub("_", name).replace("\\", "_")
            new = re.sub(r"^[-.\s]+", "_", new)[:200] or "_"
            if new != name:
                src, dst = Path(dirpath) / name, Path(dirpath) / new
                i = 1
                while dst.exists():
                    dst = Path(dirpath) / f"{i}_{new}"
                    i += 1
                try:
                    src.rename(dst)
                    n += 1
                except OSError:
                    pass
    return n


def _head(path: Path, n: int = 16) -> bytes:
    try:
        with open(path, "rb") as f:
            return f.read(n)
    except OSError:
        return b""


def _unsafe_member(name: str) -> bool:
    p = name.replace("\\", "/")
    return p.startswith("/") or re.match(r"^[A-Za-z]:", p) is not None or ".." in p.split("/")


def _check_zip(path: Path, res: ScanResult, max_ratio: int) -> None:
    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            total_u = sum(i.file_size for i in infos)
            total_c = sum(i.compress_size for i in infos) or 1
            if total_u / total_c > max_ratio and total_u > 100 << 20:
                res.flag(f"{path.name}: suspicious compression ratio {total_u // total_c}:1 (possible zip bomb)")
            for i in infos[:20000]:
                if _unsafe_member(i.filename):
                    res.flag(f"{path.name}: path-traversal member '{i.filename[:60]}'")
                    break
    except zipfile.BadZipFile:
        res.flag(f"{path.name}: corrupt or fake zip")
    except Exception as e:  # noqa: BLE001
        res.notes.append(f"{path.name}: zip not inspected ({type(e).__name__})")


def _check_tar(path: Path, res: ScanResult) -> None:
    try:
        if path.stat().st_size > 2 << 30:
            res.notes.append(f"{path.name}: tar too large to list, not inspected")
            return
        with tarfile.open(path) as t:
            for i, m in enumerate(t):
                if i > 20000:
                    break
                if _unsafe_member(m.name) or (m.issym() or m.islnk()) and _unsafe_member(m.linkname):
                    res.flag(f"{path.name}: unsafe member '{m.name[:60]}'")
                    break
    except tarfile.TarError:
        res.flag(f"{path.name}: corrupt or fake tar")
    except Exception as e:  # noqa: BLE001
        res.notes.append(f"{path.name}: tar not inspected ({type(e).__name__})")


def scan_job(jobdir: Path, cfg: Any) -> ScanResult:
    res = ScanResult()
    if not jobdir.is_dir():
        res.flag("job directory is missing")
        return res
    res.renamed = sanitize_names(jobdir)
    max_ratio = int(cfg.g("scan.max_archive_ratio", 200))
    root = jobdir.resolve()
    for dirpath, _dirs, files in os.walk(jobdir, followlinks=False):
        for name in files:
            p = Path(dirpath) / name
            try:
                st = p.lstat()
            except OSError:
                continue
            if p.is_symlink():
                target = os.path.realpath(p)
                if root not in Path(target).parents and Path(target) != root:
                    res.flag(f"{p.relative_to(jobdir)}: symlink escapes the job directory")
                continue
            res.files += 1
            res.size += st.st_size
            rel = str(p.relative_to(jobdir))
            ext = p.suffix.lower()
            head = _head(p)
            if ext in EXEC_EXT:
                res.flag(f"{rel}: executable type ({ext})")
            elif st.st_mode & 0o111:
                res.flag(f"{rel}: has the executable bit set")
            for sig, label in EXEC_MAGIC:
                if head.startswith(sig) and ext not in EXEC_EXT and ext not in (".txt", ".md", ".py", ".json", ".toml"):
                    res.flag(f"{rel}: content looks like {label} but is named '{ext or 'no extension'}'")
                    break
            if ext in MEDIA_MAGIC and head and not any(head[o:o + len(s)] == s for o, s in MEDIA_MAGIC[ext]):
                res.flag(f"{rel}: content does not match its '{ext}' extension")
            if ext == ".zip" or (head.startswith(b"PK") and ext in (".cbz", ".jar", ".apk")):
                _check_zip(p, res, max_ratio)
            elif ext in (".tar", ".tgz", ".gz", ".bz2", ".xz") and tarfile.is_tarfile(p):
                _check_tar(p, res)
            elif ext in (".7z", ".rar"):
                res.notes.append(f"{rel}: {ext} archive not inspected (metadata check unavailable)")
    if cfg.g("scan.clamav", False):
        exe = shutil.which("clamdscan") or shutil.which("clamscan")
        if exe:
            try:
                r = subprocess.run([exe, "--no-summary", "-r", str(jobdir)], capture_output=True, text=True, timeout=1800)
                if r.returncode == 1:
                    res.flag("ClamAV: " + (r.stdout.strip().splitlines() or ["detection"])[0][:200])
                elif r.returncode not in (0, 1):
                    res.notes.append("ClamAV scan error")
            except Exception as e:  # noqa: BLE001
                res.notes.append(f"ClamAV unavailable ({type(e).__name__})")
        else:
            res.notes.append("ClamAV enabled but not installed")
    return res


def quarantine(jobdir: Path, downloads: Path) -> Path:
    qdir = downloads / ".quarantine"
    qdir.mkdir(mode=0o750, exist_ok=True)
    dst = qdir / jobdir.name
    i = 1
    while dst.exists():
        dst = qdir / f"{jobdir.name}.{i}"
        i += 1
    shutil.move(str(jobdir), str(dst))
    return dst
