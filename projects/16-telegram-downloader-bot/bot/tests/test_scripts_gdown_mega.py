"""Tests: drive.py and mega.py script contracts (host validation, output handling)."""
from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
MEGA_HOST = ".".join(("mega", "nz"))


def load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


gdown_script = load("gdown_script", "drive.py")
mega_script = load("mega_script", "mega.py")


# ------------------------------------------------------------------ gdown
def test_gdown_classify_file_and_folder():
    assert gdown_script.classify_url("https://drive.google.com/file/d/ABC123/view") == "file"
    assert gdown_script.classify_url("https://drive.google.com/drive/folders/ABC123") == "folder"
    assert gdown_script.classify_url("https://docs.google.com/document/d/ABC123") == "file"


def test_gdown_classify_rejects_other_hosts():
    for bad in ("https://example.com/file/d/ABC123", "http://drive.google.com/file/d/ABC123",
                "https://drive.google.com.evil.example/file/d/ABC123"):
        with pytest.raises(ValueError):
            gdown_script.classify_url(bad)


def test_gdown_main_downloads_file(tmp_path, monkeypatch):
    fake = types.SimpleNamespace()

    def fake_download(url, output=None, **kw):
        out = Path(output) / "report.pdf"
        out.write_bytes(b"%PDF-fake")
        return str(out)

    fake.download = fake_download
    fake.download_folder = lambda *a, **kw: []
    monkeypatch.setitem(sys.modules, "gdown", fake)
    rc = gdown_script.main(["--output-dir", str(tmp_path),
                            "https://drive.google.com/file/d/ABC123/view"])
    assert rc == 0
    assert (tmp_path / "report.pdf").read_bytes() == b"%PDF-fake"


def test_gdown_main_rejects_bad_host(tmp_path):
    assert gdown_script.main(["--output-dir", str(tmp_path), "https://example.com/x"]) == 2


def test_gdown_main_failure_returns_1(tmp_path, monkeypatch):
    fake = types.SimpleNamespace(download=lambda *a, **kw: None,
                                 download_folder=lambda *a, **kw: [])
    monkeypatch.setitem(sys.modules, "gdown", fake)
    rc = gdown_script.main(["--output-dir", str(tmp_path),
                            "https://drive.google.com/file/d/ABC123/view"])
    assert rc == 1


# ------------------------------------------------------------------ mega
def test_mega_validate_url():
    assert mega_script.validate_url(f"https://{MEGA_HOST}/file/ABC#key") == f"https://{MEGA_HOST}/file/ABC#key"
    for bad in ("https://example.com/file/ABC", f"http://{MEGA_HOST}/file/ABC",
                f"https://{MEGA_HOST}.evil.example/file/ABC"):
        with pytest.raises(ValueError):
            mega_script.validate_url(bad)


def test_mega_build_command(tmp_path):
    cmd = mega_script.build_command(f"https://{MEGA_HOST}/file/ABC#key", tmp_path)
    assert cmd == ["megadl", "--path", str(tmp_path), "--", f"https://{MEGA_HOST}/file/ABC#key"]


def test_mega_main_success_and_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(mega_script.shutil, "which", lambda name: "/usr/bin/megadl")

    class Ok:
        returncode = 0
        stdout = "done"

    def fake_run(cmd, **kw):
        (tmp_path / "movie.mkv").write_bytes(b"x" * 10)
        return Ok()

    monkeypatch.setattr(mega_script.subprocess, "run", fake_run)
    assert mega_script.main(["--output-dir", str(tmp_path), f"https://{MEGA_HOST}/file/ABC#key"]) == 0

    class Fail:
        returncode = 3
        stdout = "ERROR: invalid link"

    monkeypatch.setattr(mega_script.subprocess, "run", lambda cmd, **kw: Fail())
    assert mega_script.main(["--output-dir", str(tmp_path), f"https://{MEGA_HOST}/file/ABC#key"]) == 3


def test_mega_main_no_files_returns_1(tmp_path, monkeypatch):
    monkeypatch.setattr(mega_script.shutil, "which", lambda name: "/usr/bin/megadl")

    class Ok:
        returncode = 0
        stdout = ""

    monkeypatch.setattr(mega_script.subprocess, "run", lambda cmd, **kw: Ok())
    assert mega_script.main(["--output-dir", str(tmp_path), f"https://{MEGA_HOST}/file/ABC#key"]) == 1
