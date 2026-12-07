"""Tests: intake parsing for multi-URL messages, Telegram media, bulk files,
reply triggers, inline queries, message templates and job buttons."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from dlbot.adapters.base import AdapterError
from dlbot.adapters.telegram import TelegramAdapter, safe_filename
import dlbot.bot as bot_module
from dlbot.bot import COMMAND_MENU, HELP, Bot, extract_message_urls, extract_urls, is_text_document, job_buttons, media_from_message, parse_inline_query, parse_method_tokens, parse_save_tokens
from dlbot.help_topics import HELP_INDEX, HELP_TOPICS, help_keyboard
from dlbot.cookiejar import CookieJar, CookieJarError, is_bundle_document, parse_bundle
from dlbot.config import render_template


class FakeCfg:
    def g(self, dotted, default=None):
        return default


class FakeTG:
    def __init__(self, file_bytes=b""):
        self.sent: list[str] = []
        self.sent_buttons: list = []
        self.edits: list = []
        self.answers: list[str] = []
        self.guest_answers: list[str] = []
        self.file_bytes = file_bytes

    async def send(self, cid, text, buttons=None):
        self.sent.append(text)
        self.sent_buttons.append(buttons)
        return {"message_id": len(self.sent)}

    async def edit(self, cid, mid, text, buttons=None):
        self.edits.append((cid, mid, text, buttons))

    async def answer(self, cb_id, text=""):
        self.answers.append(cb_id)

    async def get_file_bytes(self, file_id, max_bytes):
        return self.file_bytes

    async def answer_guest_query(self, guest_query_id, text):
        self.guest_answers.append(text)


class FakeDB:
    def __init__(self):
        self.meta = {"owner_id": "42"}
        self.pending = {}

    def meta_get(self, key, default=None):
        return self.meta.get(key, default)

    def meta_set(self, key, value):
        if value is None:
            self.meta.pop(key, None)
        else:
            self.meta[key] = value

    def pending_put(self, tok, kind, payload):
        self.pending[tok] = (kind, payload)

    def pending_pop(self, tok):
        return self.pending.pop(tok, None)

    def pending_get(self, tok, max_age=None):
        return self.pending.get(tok)


def make_bot(tg=None):
    return Bot(FakeCfg(), None, tg or FakeTG(), None, {}, None)  # type: ignore[arg-type]


# ------------------------------------------------------------------ urls
def test_extract_urls_dedupes_and_strips_punctuation():
    text = "see (https://a.com/x), https://a.com/x and magnet:?xt=urn:btih:abc."
    assert extract_urls(text) == ["https://a.com/x", "magnet:?xt=urn:btih:abc"]


def test_parse_method_tokens():
    assert parse_method_tokens("@downloader96bot ytdlp 720p") == ("ytdlp", "720p", None)
    assert parse_method_tokens("gdl p=main") == ("gallerydl", None, "main")
    assert parse_method_tokens("just some words") == (None, None, None)
    assert parse_method_tokens("check this https://a.com/x") == (None, None, None)
    assert parse_method_tokens("") == (None, None, None)


def test_parse_inline_query():
    out = parse_inline_query("aria2c https://files.net/a.zip")
    assert out["force"] == "aria2" and out["urls"] == ["https://files.net/a.zip"]
    assert parse_inline_query("ytdlp")["urls"] == []


def test_parse_save_tokens_and_message_urls():
    assert parse_save_tokens("@save ytdlp 720p") == ("ytdlp", "720p", None)
    assert parse_save_tokens("@downloader96bot save gdl") == ("gallerydl", None, None)
    assert parse_save_tokens("@downloader96bot auto") == (None, None, None)
    m = {"text": "watch this", "entities": [{"type": "text_link", "url": "https://example.com/v"}]}
    assert extract_message_urls(m) == ["https://example.com/v"]
    dup = {"text": "https://www.youtube.com/watch?v=c5TSRxrDEK8", "link_preview_options": {"url": "https://youtube.com/watch?v=c5TSRxrDEK8"}}
    assert extract_message_urls(dup) == ["https://www.youtube.com/watch?v=c5TSRxrDEK8"]


def test_guest_message_queues_replied_link():
    tg = FakeTG()
    bot = Bot(FakeCfg(), FakeDB(), tg, None, {}, None)  # type: ignore[arg-type]
    seen = []

    async def fake_submit(cid, url, **kw):
        seen.append((cid, url, kw.get("force")))
        return "queued"

    bot.submit = fake_submit  # type: ignore[method-assign]
    msg = {
        "guest_query_id": "g1",
        "guest_bot_caller_user": {"id": 42},
        "text": "@downloader96bot ytdlp",
        "reply_to_message": {"text": "watch", "entities": [{"type": "text_link", "url": "https://example.com/v"}]},
    }
    asyncio.run(bot.on_guest_message(msg))
    assert seen == [(42, "https://example.com/v", "ytdlp")]
    assert "Queued" in tg.guest_answers[0]


def test_guest_bare_mention_sends_picker_instead_of_queueing():
    tg = FakeTG()
    bot = Bot(FakeCfg(), FakeDB(), tg, None, {}, None)  # type: ignore[arg-type]
    seen = []

    async def fake_submit(cid, url, **kw):
        seen.append((cid, url, kw.get("force")))
        return "queued"

    bot.submit = fake_submit  # type: ignore[method-assign]
    msg = {
        "guest_query_id": "g2",
        "guest_bot_caller_user": {"id": 42},
        "text": "@downloader96bot",
        "reply_to_message": {"text": "watch", "entities": [{"type": "text_link", "url": "https://example.com/v"}]},
    }
    asyncio.run(bot.on_guest_message(msg))
    assert seen == []  # nothing queued until the owner picks
    assert "What should I do with it?" in tg.sent[0]
    flat = [b for row in tg.sent_buttons[0] for b in row]
    assert flat[0][0] == "🎬 Video" and flat[2][0] == "📝 Subtitles"
    callbacks = [d for _, d in flat]
    assert any(d.endswith(":subs") for d in callbacks)
    assert any(d.endswith(":ytdlp") for d in callbacks)
    assert "Check your private chat" in tg.guest_answers[0]


def test_guest_picker_choice_enqueues(monkeypatch):
    tg = FakeTG()
    db = FakeDB()
    bot = Bot(FakeCfg(), db, tg, None, {}, None)  # type: ignore[arg-type]
    seen = []

    async def fake_submit(cid, url, **kw):
        seen.append((cid, url, kw.get("force"), kw.get("preset")))
        return "queued"

    bot.submit = fake_submit  # type: ignore[method-assign]
    tok = bot._pend("guest_pick", {"url": "https://example.com/v"})
    asyncio.run(bot.on_callback({"id": "cb1", "data": f"x:{tok}:audio",
                                 "message": {"chat": {"id": 42}, "message_id": 7}}))
    assert seen == [(42, "https://example.com/v", "ytdlp", "audio")]
    assert tg.edits[0][2] == "OK: Audio"
    assert db.pending == {}  # one-shot: the picker token is consumed


def test_guest_picker_subtitles_runs_sub_script():
    tg = FakeTG()
    bot = Bot(FakeCfg(), FakeDB(), tg, None, {}, None)  # type: ignore[arg-type]
    seen = []

    async def fake_c_script(cid, args):
        seen.append(args)

    bot.c_script = fake_c_script  # type: ignore[method-assign]
    tok = bot._pend("guest_pick", {"url": "https://example.com/v"})
    asyncio.run(bot.on_callback({"id": "cb1", "data": f"x:{tok}:subs",
                                 "message": {"chat": {"id": 42}, "message_id": 7}}))
    assert seen == ["sub.py https://example.com/v"]
    assert tg.edits[0][2] == "OK: subtitles"


# ------------------------------------------------------------------ media
def test_media_photo_picks_largest():
    m = {"photo": [
        {"file_id": "s", "file_unique_id": "us", "file_size": 10, "width": 90},
        {"file_id": "l", "file_unique_id": "ul", "file_size": 999, "width": 800},
    ]}
    media = media_from_message(m)
    assert media["file_id"] == "l" and media["kind"] == "photo"


def test_media_document_and_unsupported():
    doc = media_from_message({"document": {"file_id": "d", "file_unique_id": "ud",
                                           "file_name": "links.txt", "mime_type": "text/plain", "file_size": 5}})
    assert doc["kind"] == "document" and is_text_document(doc)
    assert media_from_message({"voice": {"file_id": "v"}})["unsupported"] is True
    assert media_from_message({"text": "hi"}) is None
    assert not is_text_document({"kind": "document", "file_name": "a.zip", "mime": "application/zip"})


def test_safe_filename_strips_traversal():
    assert safe_filename("../../etc/passwd", "x") == "passwd"
    assert safe_filename("a/b\\c:d?.mp4", "x") == "b_c_d_.mp4"
    assert safe_filename(None, "fallback") == "fallback"


def test_telegram_adapter_refuses_oversize_without_calling_api(tmp_path):
    class Boom:
        async def get_file(self, file_id):
            raise AssertionError("API must not be called for oversize media")

    adapter = TelegramAdapter(FakeCfg(), Boom())  # type: ignore[arg-type]
    job = SimpleNamespace(options={"file_id": "f", "file_size": 21 * 1024 * 1024})
    with pytest.raises(AdapterError):
        asyncio.run(adapter.run(job, "telegram://file/u", tmp_path, lambda p: None))


def test_handle_media_refuses_oversize():
    tg = FakeTG()
    bot = make_bot(tg)
    media = {"kind": "video", "file_id": "v", "unique": "uv", "file_size": 25 * 1024 * 1024,
             "file_name": "big.mp4", "mime": "video/mp4"}
    assert asyncio.run(bot.handle_media(1, media)) is True
    assert "at most 20 MB" in tg.sent[0]


def test_cookie_bundle_parse_and_detection():
    raw = b'{"version":1,"kind":"cookie-master-bot-bundle","site":"example.com","profile":"Default","recipient":"age1x","encrypted_cookies":"abc"}'
    assert parse_bundle(raw)["site"] == "example.com"
    with pytest.raises(CookieJarError):
        parse_bundle(b'{"version":1,"kind":"other"}')
    media = {"kind": "document", "file_name": "cookie-master-example.com-Default.json", "mime": "application/json"}
    assert is_bundle_document(media)
    assert not is_bundle_document({"kind": "document", "file_name": "links.txt", "mime": "text/plain"})


def test_cookie_jar_list_and_selector_resolution(monkeypatch):
    jar = CookieJar(FakeCfg())

    async def fake_run(argv, timeout=30.0):
        assert argv[-1] == "list"
        return 0, "\nID     Site                            Profile               Saved At\n───────────────────────────────────────────────────────────────────────────\n1      www.karigoripathsala.com        Default               2026-12-03 18:55:25\n", ""

    monkeypatch.setattr(jar, "_run", fake_run)
    entries = asyncio.run(jar.list_entries())
    assert entries == [{"id": "1", "site": "www.karigoripathsala.com", "profile": "Default", "saved_at": "2026-12-03 18:55:25"}]
    assert asyncio.run(jar.resolve_selector("1")) == ("www.karigoripathsala.com", "Default")
    assert asyncio.run(jar.resolve_selector("Default")) == ("www.karigoripathsala.com", "Default")


def test_handle_media_imports_cookie_bundle(monkeypatch):
    tg = FakeTG(b"bundle-bytes")
    bot = make_bot(tg)

    class FakeJar:
        def __init__(self, cfg):
            self.cfg = cfg

        async def import_bundle_bytes(self, raw):
            assert raw == b"bundle-bytes"
            return "example.com", "Default"

    monkeypatch.setattr(bot_module, "CookieJar", FakeJar)
    media = {"kind": "document", "file_id": "d", "unique": "ud", "file_size": 12,
             "file_name": "cookie-master-example.com-Default.json", "mime": "application/json"}
    assert asyncio.run(bot.handle_media(1, media)) is True
    assert tg.sent == ["🍪 Imported cookies: example.com / Default"]


def test_bulk_file_queues_and_summarises():
    tg = FakeTG(b"https://a.com/1\nhttps://a.com/1 https://b.com/2\n")
    bot = make_bot(tg)
    seen: list[str] = []

    async def fake_submit(cid, url, **kw):
        seen.append(url)
        return "queued"

    bot.submit = fake_submit  # type: ignore[method-assign]
    media = {"kind": "document", "file_id": "d", "unique": "ud", "file_size": 40,
             "file_name": "links.txt", "mime": "text/plain"}
    assert asyncio.run(bot.handle_media(1, media)) is True
    assert seen == ["https://a.com/1", "https://b.com/2"]
    assert "2 queued" in tg.sent[-1]


# ------------------------------------------------------------------ templates / buttons
def test_render_template_falls_back_on_bad_placeholder():
    values = {"id": 7, "title": "x"}
    assert render_template("#{id} {title}", values, "d") == "#7 x"
    assert render_template("#{nope}", values, "#{id}") == "#7"


def test_job_buttons_by_state():
    assert job_buttons(SimpleNamespace(id=3, state="downloading"))[0][0][1] == "j:3:pause"
    assert job_buttons(SimpleNamespace(id=3, state="failed")) == [[("Retry", "j:3:retry")]]
    assert job_buttons(SimpleNamespace(id=3, state="clean")) is None
    assert job_buttons(SimpleNamespace(id=3, state="clean", dirname="3-foo")) == [[("📂 Browse files", "b:3")]]
    assert job_buttons(SimpleNamespace(id=3, state="failed", dirname="3-foo"))[1] == [("📂 Browse files", "b:3")]


def test_help_covers_every_intake_feature():
    all_help = HELP_INDEX + "\n" + "\n".join(t["body"] for t in HELP_TOPICS.values())
    for phrase in ("several links", "20 MB", ".txt", "Reply:", "Guest:", "Pause", "/cookie list",
                   "/script sub.py <url>", "transcript", "Duplicate links", "Torrents"):
        assert phrase in all_help
    assert set(HELP_TOPICS) == {"download", "scripts", "cookies", "torrents", "jobs", "files", "server"}
    assert all(len(t["body"]) <= 4000 for t in HELP_TOPICS.values())
    assert len(HELP_INDEX) <= 4000
    assert all(f"/help {key}" in HELP_INDEX for key in HELP_TOPICS)
    # Every menu command is named in exactly one topic (help itself in the index).
    coverage = {c: [k for k, t in HELP_TOPICS.items() if f"/{c}" in t["body"]] for c in
                ("ytdlp", "aria2c", "gdl", "script", "queue", "status", "cancel", "pause", "resume",
                 "retry", "logs", "disk", "files", "health", "server", "info", "limit", "rules", "cookie", "update")}
    assert all(len(v) == 1 for v in coverage.values())
    descriptions = {c["command"]: c["description"] for c in COMMAND_MENU}
    assert "[topic]" in descriptions["help"]
    assert "<url>..." in descriptions["ytdlp"]
    assert "drive.py" in descriptions["script"] and "mega.py" in descriptions["script"]
    assert HELP == HELP_INDEX
    assert {d for row in help_keyboard() for _, d in row} == {f"h:{k}" for k in HELP_TOPICS}


def test_help_index_topic_alias_and_unknown():
    tg = FakeTG()
    bot = make_bot(tg)
    asyncio.run(bot.c_help(1, ""))
    assert tg.sent[0] == HELP_INDEX
    assert ("Scripts", "h:scripts") in [b for row in tg.sent_buttons[0] for b in row]
    asyncio.run(bot.c_help(1, "scripts"))
    assert "sub.py" in tg.sent[1] and tg.sent_buttons[1] == [[("← All topics", "h:index")]]
    asyncio.run(bot.c_help(1, "file"))
    assert "/files" in tg.sent[2]
    asyncio.run(bot.c_help(1, "bogus"))
    assert tg.sent[3].startswith("Unknown help topic: bogus")
    assert HELP_INDEX in tg.sent[3]


def test_help_callback_edits_topic_and_back():
    tg = FakeTG()
    bot = make_bot(tg)
    asyncio.run(bot.on_callback({"id": "cb1", "data": "h:jobs",
                                 "message": {"chat": {"id": 1}, "message_id": 9}}))
    assert tg.answers == ["cb1"]
    assert "/queue" in tg.edits[0][2]
    assert tg.edits[0][3] == [[("← All topics", "h:index")]]
    asyncio.run(bot.on_callback({"id": "cb2", "data": "h:index",
                                 "message": {"chat": {"id": 1}, "message_id": 9}}))
    assert tg.edits[1][2] == HELP_INDEX


def test_command_menu_commands_are_dispatched():
    bot = make_bot()
    menu = {c["command"] for c in COMMAND_MENU}
    assert menu <= set(bot.cmds)
    assert bot.cmds["cookie"].__func__ is Bot.c_cookie


def test_cookie_pins_are_scoped_and_reported():
    bot = make_bot()
    bot.db = FakeDB()
    options = {"cookie_selector": "youtube.com/Default", "cookie_source": "explicit",
               "cookie_explicit": True, "cookie_saved_at": "2026-12-04 00:00:00"}
    bot._remember_cookie_pin("ytdlp", "https://www.youtube.com/watch?v=x", options)
    pin = bot._pin_for("ytdlp", "https://youtube.com/watch?v=y")
    assert pin is not None and pin[0] == "ytdlp:youtube.com"
    assert pin[1]["selector"] == "youtube.com/Default"
    assert bot._pin_for("gallerydl", "https://youtube.com/watch?v=y") is None
    assert bot._pin_for("ytdlp", "https://example.com/watch?v=y") is None
    assert "explicit cookie= override" in bot._cookie_report("ytdlp", None, options, "https://www.youtube.com/watch?v=x")
    pinned = {"cookie_selector": "youtube.com/Default", "cookie_source": "pin", "cookie_scope": "ytdlp:youtube.com"}
    assert bot._cookie_report("ytdlp", None, pinned) == "🍪 Cookie: youtube.com/Default · pinned for yt-dlp · youtube.com"
    assert bot._cookie_report("ytdlp", None, {}) == "🍪 Cookie: none"


def test_cookie_pins_command_and_unpin():
    tg = FakeTG()
    bot = make_bot(tg)
    bot.db = FakeDB()
    bot._remember_cookie_pin("script", "https://www.youtube.com/watch?v=x",
                             {"script": "sub.py", "cookie_selector": "youtube.com/Default",
                              "cookie_explicit": True, "cookie_saved_at": "2026-12-04 00:00:00"})
    asyncio.run(bot.c_cookie(42, "pins"))
    assert "script sub.py · youtube.com" in tg.sent[-1]
    asyncio.run(bot.c_cookie(42, "unpin youtube.com"))
    assert tg.sent[-1] == "🍪 Cookie pins removed: 1"
    assert bot._cookie_pins() == {}


def test_cookie_file_expiry_detection(tmp_path):
    expired = tmp_path / "expired.txt"
    expired.write_text(".youtube.com\tTRUE\t/\tTRUE\t1\tSID\tsecret\n")
    session = tmp_path / "session.txt"
    session.write_text(".youtube.com\tTRUE\t/\tTRUE\t0\tSID\tsecret\n")
    assert CookieJar._cookie_file_expired(expired) is True
    assert CookieJar._cookie_file_expired(session) is False
