"""Tests: /movetopc command and movetopc.py safety contract."""
from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import sqlite3
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from types import SimpleNamespace

from dlbot.bot import Bot, COMMAND_MENU, empty_trash, fmt_job, trash_entries
from dlbot.config import Config, DEFAULTS
from dlbot.db import DB, Crypto

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def load_movetopc():
    spec = importlib.util.spec_from_file_location("movetopc_script", SCRIPTS / "movetopc.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


movetopc = load_movetopc()


@pytest.fixture
def db(tmp_path):
    return DB(str(tmp_path / "t.db"), Crypto(Fernet.generate_key().decode()))


@pytest.fixture
def cfg(tmp_path):
    import copy
    d = copy.deepcopy(DEFAULTS)
    for k in ("downloads", "state", "logs", "backups", "etc", "scripts"):
        d["paths"][k] = str(tmp_path / k)
        (tmp_path / k).mkdir()
    return Config(d)


def test_movetopc_in_command_menu_and_dispatch(cfg, db):
    assert "movetopc" in {c["command"] for c in COMMAND_MENU}
    bot = Bot(cfg, db, object(), None, {}, object())  # type: ignore[arg-type]
    assert bot.cmds["movetopc"] == bot.c_movetopc


def test_movetopc_command_enqueues_script(cfg, db, monkeypatch):
    cfg.scripts = {"movetopc.py": {"path": "/opt/dlbot/scripts/movetopc.py", "needs_url": False, "user_args": True}}
    bot = Bot(cfg, db, object(), None, {}, object())  # type: ignore[arg-type]
    seen = {}

    async def fake_enqueue(cid, url, adapter, preset, profile, options):
        seen.update(cid=cid, url=url, adapter=adapter, options=options)

    monkeypatch.setattr(bot, "_enqueue", fake_enqueue)
    asyncio.run(bot.c_movetopc(123, "dry"))
    assert seen == {"cid": 123, "url": "script://movetopc.py", "adapter": "script",
                    "options": {"script": "movetopc.py", "script_args": ["dry"]}}


def test_parse_args():
    assert movetopc.parse_args([]) == (False, None)
    assert movetopc.parse_args(["dry"]) == (True, None)
    assert movetopc.parse_args(["only:12-example"]) == (False, "12-example")
    with pytest.raises(SystemExit):
        movetopc.parse_args(["only:../etc"])
    with pytest.raises(SystemExit):
        movetopc.parse_args(["rm"])


def test_manifest_hashes_files_and_refuses_symlinks(tmp_path):
    job = tmp_path / "1-example"
    (job / "sub").mkdir(parents=True)
    (job / "a.txt").write_text("hello")
    (job / "sub" / "b.bin").write_bytes(b"\x00\x01")
    lines, files, size, problem = movetopc.manifest(job)
    assert problem is None and files == 2 and size == 7
    assert f"{hashlib.sha256(b'hello').hexdigest()} 5 a.txt" in lines
    (job / "link").symlink_to(job / "a.txt")
    _lines, _files, _size, problem = movetopc.manifest(job)
    assert problem and "non-regular" in problem


def test_clean_job_dirs_only_selects_clean(tmp_path, monkeypatch):
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    for name in ("1-clean", "2-quarantined", "3-downloading"):
        (downloads / name).mkdir()
    dbfile = tmp_path / "jobs.db"
    con = sqlite3.connect(dbfile)
    con.execute("CREATE TABLE jobs (id INTEGER, state TEXT, dirname TEXT, adapter TEXT, options TEXT)")
    con.executemany("INSERT INTO jobs VALUES (?, ?, ?, ?, ?)",
                    [(1, "clean", "1-clean", "ytdlp", "{}"), (2, "quarantined", "2-quarantined", "ytdlp", "{}"),
                     (3, "downloading", "3-downloading", "ytdlp", "{}"), (4, "clean", "../escape", "ytdlp", "{}")])
    con.commit()
    con.close()
    monkeypatch.setenv("DLBOT_DOWNLOADS", str(downloads))
    monkeypatch.setenv("DLBOT_DB", str(dbfile))
    monkeypatch.delenv("DLBOT_JOB_ID", raising=False)
    assert [(i, d) for i, d, _p in movetopc.clean_job_dirs(None)] == [(1, "1-clean")]
    assert movetopc.clean_job_dirs("2-quarantined") == []


def test_movetopc_job_ui_has_no_cookie_or_speed():
    job = SimpleNamespace(id=7, adapter="script", state="downloading", title=None,
                          url_display="script:movetopc.py", size_done=123, size_total=None,
                          speed=999.0, eta=5, note=None, error=None, attempts=1,
                          dirname="7-script-movetopc-py",
                          options={"script": "movetopc.py", "cookie_report": "🍪 Cookie: none"})
    text = fmt_job(job, detail=True)
    assert "Move to PC" in text
    assert "Cookie" not in text
    assert "/s" not in text and "ETA" not in text


def test_delete_only_empties_trash(tmp_path):
    keep = tmp_path / "5-job"; keep.mkdir(); (keep / "a.bin").write_bytes(b"keep")
    trash = tmp_path / "trash"; (trash / "1-job").mkdir(parents=True)
    (trash / "1-job" / "b.bin").write_bytes(b"12345")
    (trash / "loose.txt").write_bytes(b"xy")
    assert [p.name for p in trash_entries(tmp_path)] == ["1-job", "loose.txt"]
    count, total = empty_trash(tmp_path)
    assert count == 2 and total == 7
    assert (keep / "a.bin").exists() and trash_entries(tmp_path) == []


def test_delete_in_command_menu_and_dispatch(cfg, db):
    assert "delete" in {c["command"] for c in COMMAND_MENU}
    bot = Bot.__new__(Bot)
    assert callable(getattr(bot, "c_delete"))
