"""Tests: /files browser jail, pagination, confirm card and upload flow."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

from dlbot.bot import Bot
from dlbot.files import (FileBrowserError, TooBig, check_sendable, list_entries,
                         paginate, resolve_inside)

MAX = 49_000_000


def make_tree(root: Path) -> Path:
    (root / "2-host-b").mkdir()
    (root / "10-host-a").mkdir()
    (root / "10-host-a" / "video.mp4").write_bytes(b"x" * 100)
    (root / "10-host-a" / "notes.txt").write_bytes(b"hello")
    (root / "2-host-b" / "song.mp3").write_bytes(b"y" * 10)
    return root


# ------------------------------------------------------------------ jail
def test_resolve_inside_rejects_escape(tmp_path):
    root = make_tree(tmp_path)
    assert resolve_inside(root, "../etc") is None
    assert resolve_inside(root, "/etc/passwd") is None
    assert resolve_inside(root, "10-host-a/../../etc") is None
    assert resolve_inside(root, "10-host-a/video.mp4") == (root / "10-host-a/video.mp4").resolve()
    assert resolve_inside(root, "") == root.resolve()


def test_symlink_escape_and_fifo_are_invisible(tmp_path):
    root = make_tree(tmp_path)
    outside = tmp_path.parent / "outside-secret.txt"
    outside.write_text("secret")
    os.symlink(outside, root / "10-host-a" / "escape.txt")
    os.symlink(root / "2-host-b" / "song.mp3", root / "10-host-a" / "inside-link.mp3")
    os.mkfifo(root / "10-host-a" / "pipe")
    names = [e.name for e in list_entries(root, "10-host-a")]
    assert "escape.txt" not in names
    assert "pipe" not in names
    assert "inside-link.mp3" in names  # symlink staying inside the root is fine
    with pytest.raises(FileBrowserError):
        check_sendable(root, "10-host-a/escape.txt", MAX)


def test_root_sorting_newest_job_first_and_files_by_mtime(tmp_path):
    root = make_tree(tmp_path)
    entries = list_entries(root, "")
    assert [e.name for e in entries] == ["10-host-a", "2-host-b"]
    older = root / "10-host-a" / "video.mp4"
    newer = root / "10-host-a" / "notes.txt"
    os.utime(older, (1000, 1000))
    os.utime(newer, (2000, 2000))
    assert [e.name for e in list_entries(root, "10-host-a")] == ["notes.txt", "video.mp4"]


def test_partial_files_refused(tmp_path):
    root = make_tree(tmp_path)
    (root / "10-host-a" / "video.mp4.aria2").write_bytes(b"ctrl")
    entry = next(e for e in list_entries(root, "10-host-a") if e.name == "video.mp4")
    assert entry.partial
    with pytest.raises(FileBrowserError, match="still downloading"):
        check_sendable(root, "10-host-a/video.mp4", MAX)


def test_size_boundary(tmp_path):
    root = make_tree(tmp_path)
    big = root / "10-host-a" / "big.bin"
    with open(big, "wb") as f:
        f.truncate(MAX)
    assert check_sendable(root, "10-host-a/big.bin", MAX)[1] == MAX
    with open(big, "wb") as f:
        f.truncate(MAX + 1)
    with pytest.raises(TooBig):
        check_sendable(root, "10-host-a/big.bin", MAX)


def test_paginate_edges(tmp_path):
    root = make_tree(tmp_path)
    for i in range(11):
        (root / "2-host-b" / f"f{i:02d}.txt").write_bytes(b"z")
    entries = list_entries(root, "2-host-b")
    assert len(entries) == 12  # 11 new + song.mp3
    page0, page, pages = paginate(entries, 0, 10)
    assert (len(page0), page, pages) == (10, 0, 2)
    page1, page, pages = paginate(entries, 99, 10)  # clamps
    assert (len(page1), page, pages) == (2, 1, 2)
    assert paginate([], 3, 10) == ([], 0, 1)


# ------------------------------------------------------------------ bot flow
class FakeCfg:
    def __init__(self, root: Path):
        self._root = root

    def g(self, dotted, default=None):
        return default

    def path(self, name):
        assert name == "downloads"
        return self._root


class FakeTG:
    def __init__(self):
        self.sent: list[tuple[str, list | None]] = []
        self.edits: list[tuple[str, list | None]] = []
        self.answers: list[str] = []
        self.documents: list[tuple[Path, str]] = []
        self.deleted: list[int] = []

    async def send(self, cid, text, buttons=None):
        self.sent.append((text, buttons))
        return {"message_id": 100 + len(self.sent)}

    async def edit(self, cid, mid, text, buttons=None):
        self.edits.append((text, buttons))

    async def answer(self, cb_id, text=""):
        self.answers.append(text)

    async def delete(self, cid, mid):
        self.deleted.append(mid)

    async def send_document(self, cid, path, caption="", timeout=None):
        self.documents.append((path, caption))
        return {"message_id": 999}


class FakeDB:
    def __init__(self):
        self.meta = {"owner_id": "42"}
        self.pending: dict[str, tuple[str, dict]] = {}

    def meta_get(self, key, default=None):
        return self.meta.get(key, default)

    def meta_set(self, key, value):
        if value is None:
            self.meta.pop(key, None)
        else:
            self.meta[key] = value

    def pending_put(self, token, kind, payload):
        self.pending[token] = (kind, dict(payload))

    def pending_get(self, token, max_age=None):
        return self.pending.get(token)

    def pending_pop(self, token):
        return self.pending.pop(token, None)

    def pending_delete(self, token):
        self.pending.pop(token, None)


def make_bot(root: Path):
    tg = FakeTG()
    return Bot(FakeCfg(root), FakeDB(), tg, None, {}, None), tg  # type: ignore[arg-type]


def button_data(buttons, needle: str) -> str:
    for row in buttons or []:
        for label, data in row:
            if needle in label:
                return data
    raise AssertionError(f"no button containing {needle!r} in {buttons}")


def cq(data: str, uid: int = 42) -> dict:
    return {"id": "cb1", "from": {"id": uid}, "data": data,
            "message": {"chat": {"id": 42}, "message_id": 101}}


def test_files_flow_confirm_then_upload(tmp_path):
    root = make_tree(tmp_path)
    bot, tg = make_bot(root)

    async def run():
        await bot.c_files(42, "")
        text, buttons = tg.sent[-1]
        assert "downloads" in text and "2 item(s)" in text
        await bot.on_files_callback(cq(button_data(buttons, "10-host-a")), button_data(buttons, "10-host-a"))
        _text, buttons = tg.edits[-1]
        await bot.on_files_callback(cq(button_data(buttons, "video.mp4")), button_data(buttons, "video.mp4"))
        text, buttons = tg.edits[-1]
        assert "video.mp4" in text and "size:" in text
        assert tg.documents == []  # confirm card first: nothing uploaded yet
        await bot.on_files_callback(cq(button_data(buttons, "Download")), button_data(buttons, "Download"))
        await bot._upload_task
        assert [p.name for p, _c in tg.documents] == ["video.mp4"]
        assert "Sent video.mp4" in tg.edits[-1][0]

    asyncio.run(run())


def test_files_oversize_has_no_download_button(tmp_path):
    root = make_tree(tmp_path)
    with open(root / "10-host-a" / "big.bin", "wb") as f:
        f.truncate(MAX + 1)
    bot, tg = make_bot(root)

    async def run():
        await bot.c_files(42, "10")
        _text, buttons = tg.sent[-1]
        await bot.on_files_callback(cq(button_data(buttons, "big.bin")), button_data(buttons, "big.bin"))
        text, buttons = tg.edits[-1]
        assert "less than 49 MB" in text
        labels = [label for row in buttons for label, _d in row]
        assert not any("Download" in label for label in labels)
        assert tg.documents == []

    asyncio.run(run())


def test_files_job_id_arg_and_unknown(tmp_path):
    root = make_tree(tmp_path)
    bot, tg = make_bot(root)

    async def run():
        await bot.c_files(42, "2")
        assert "downloads/2-host-b" in tg.sent[-1][0]
        await bot.c_files(42, "99")
        assert "No job folder for #99" in tg.sent[-1][0]

    asyncio.run(run())


def test_files_expired_session_and_non_owner(tmp_path):
    root = make_tree(tmp_path)
    bot, tg = make_bot(root)

    async def run():
        await bot.on_files_callback(cq("f:nosuchtoken:p:1"), "f:nosuchtoken:p:1")
        assert "expired" in tg.answers[-1]
        await bot.handle({"callback_query": cq("f:x:p:1", uid=99)})
        assert bot.ignored == 1 and tg.edits == []

    asyncio.run(run())
