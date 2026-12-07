"""Tests: SSRF, redaction, state machine, classifier, scanner, argv construction, claim flow."""
from __future__ import annotations

import asyncio
import os
import stat
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet

from dlbot import classify as C
from dlbot import ssrf
from dlbot.adapters.aria2 import ALLOWED_OPTS, Aria2Adapter
from dlbot.adapters.base import AdapterError, clean_env
from dlbot.adapters.subproc import GalleryDl, ScriptAdapter
from dlbot.adapters.ytdlp import YtDlp
from dlbot.bot import Bot
from dlbot.config import Config, DEFAULTS, parse_rate
from dlbot.db import DB, Crypto, IllegalTransition, normalize_url
from dlbot.redact import redact, redact_url
from dlbot.scan import scan_job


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
    return Config(d, rules=[{"domain": "example.org", "adapter": "aria2"}])


def job(**kw):
    base = dict(id=1, preset=None, profile=None, options={}, ext_id=None)
    base.update(kw)
    return SimpleNamespace(**base)


# ------------------------------------------------------------------ ssrf
@pytest.mark.parametrize("addr", ["127.0.0.1", "10.60.60.1", "192.168.1.1", "172.16.0.5", "169.254.169.254",
                                  "100.64.0.1", "::1", "fe80::1", "fc00::1", "0.0.0.0", "224.0.0.1"])
def test_private_addresses_blocked(addr):
    assert ssrf.ip_is_blocked(addr)


def test_public_address_allowed():
    assert not ssrf.ip_is_blocked("1.1.1.1")


def test_scheme_and_credentials_rejected():
    for bad in ("file:///etc/passwd", "ftp://x.org/a", "gopher://x", "http://user:pw@example.com/"):
        with pytest.raises(ssrf.SSRFError):
            asyncio.run(ssrf.check_url(bad))


def test_internal_suffixes_rejected():
    for host in ("nas.lab", "router.local", "x.internal", "localhost"):
        with pytest.raises(ssrf.SSRFError):
            asyncio.run(ssrf.check_url(f"http://{host}/"))


# ------------------------------------------------------------------ redact
def test_redacts_signed_params_and_userinfo():
    out = redact("https://u:p@cdn.example.com/f.mp4?X-Amz-Signature=abc123&token=zzz&ok=1")
    assert "abc123" not in out and "zzz" not in out and "p@" not in out and "ok=1" in out


def test_redacts_bot_token_and_bearer():
    assert "AAH" not in redact("bot 123456789:AAHxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx ok")
    assert "secretvalue123" not in redact("Authorization: Bearer secretvalue123")


def test_display_url_has_no_query():
    d = redact_url("https://example.com/watch?v=1&sig=SECRET")
    assert "SECRET" not in d and d.startswith("https://example.com/watch")


# ------------------------------------------------------------------ state machine / db
def test_state_machine_happy_path_and_illegal(db):
    j = db.create_job(url="https://a.com/x", display="a.com/x", adapter="aria2")
    db.set_state(j.id, "downloading")
    db.set_state(j.id, "scanning")
    db.set_state(j.id, "clean")
    with pytest.raises(IllegalTransition):
        db.set_state(j.id, "downloading")
    j2 = db.create_job(url="https://a.com/y", display="a.com/y", adapter="aria2")
    with pytest.raises(IllegalTransition):
        db.set_state(j2.id, "clean")  # queued -> clean is not allowed


def test_failed_can_requeue_and_cancelled_too(db):
    j = db.create_job(url="https://a.com/x", display="d", adapter="aria2")
    db.set_state(j.id, "downloading")
    db.set_state(j.id, "failed", error="boom")
    assert db.set_state(j.id, "queued").state == "queued"


def test_url_stored_encrypted_and_duplicates_found(db):
    url = "https://cdn.example.com/f.bin?token=SECRETTOKEN&utm_source=x"
    j = db.create_job(url=url, display="cdn.example.com/f.bin", adapter="aria2")
    raw = db.c.execute("SELECT url_enc FROM jobs WHERE id=?", (j.id,)).fetchone()[0]
    assert b"SECRETTOKEN" not in raw
    assert db.get_url(j.id) == url
    assert db.find_duplicate("https://CDN.example.com/f.bin?utm_source=zzz&token=SECRETTOKEN").id == j.id


def test_magnet_normalisation_is_stable():
    a = normalize_url("magnet:?xt=urn:btih:ABCDEF0123456789ABCDEF0123456789ABCDEF01&dn=x&tr=udp://t")
    b = normalize_url("magnet:?dn=y&xt=urn:btih:abcdef0123456789abcdef0123456789abcdef01")
    assert a == b


def test_youtube_host_and_form_variants_dedupe(db):
    j = db.create_job(url="https://www.youtube.com/watch?v=c5TSRxrDEK8", display="yt", adapter="ytdlp")
    assert db.find_duplicate("https://youtube.com/watch?v=c5TSRxrDEK8").id == j.id
    assert db.find_duplicate("https://youtu.be/c5TSRxrDEK8?si=abc").id == j.id
    assert normalize_url("https://www.example.com/f.bin") == normalize_url("http://example.com/f.bin")


# ------------------------------------------------------------------ config
def test_parse_rate():
    assert parse_rate("2M") == 2 * 1024**2 and parse_rate("off") == 0 and parse_rate("") == 0
    with pytest.raises(ValueError):
        parse_rate("fast")


# ------------------------------------------------------------------ classifier (network stubbed)
def _stub_net(monkeypatch, head=None):
    async def ok(url):
        return ["93.184.216.34"]
    monkeypatch.setattr(ssrf, "check_url", ok)
    async def fake_head(url, proxy=None, **k):
        return head or ssrf.HeadResult(url, 200, "text/html", None, "", 0)
    monkeypatch.setattr(ssrf, "safe_head", fake_head)
    monkeypatch.setattr(C, "ytdlp_matches", lambda u: "youtube.com" in u)
    monkeypatch.setattr(C, "gallerydl_matches", lambda u: "imgur.com" in u)


def test_classifier_order(monkeypatch, cfg):
    _stub_net(monkeypatch)
    run = lambda u: asyncio.run(C.classify(u, cfg))
    assert run("magnet:?xt=urn:btih:" + "a" * 40).adapter == "torrent"
    assert run("https://x.org/a.torrent").adapter == "torrent"
    assert run("https://example.org/anything").adapter == "aria2"      # domain rule wins over extractors
    assert run("https://www.youtube.com/watch?v=1").adapter == "ytdlp"
    assert run("https://imgur.com/a/xyz").adapter == "gallerydl"
    assert run("https://unknown.net/page").adapter == "ask"            # HTML page -> ask


def test_classifier_head_file(monkeypatch, cfg):
    _stub_net(monkeypatch, ssrf.HeadResult("u", 200, "application/zip", 1234, "", 0))
    d = asyncio.run(C.classify("https://files.net/a.zip", cfg))
    assert d.adapter == "aria2" and d.size_hint == 1234


def test_classifier_rejects_bad_scheme(cfg):
    with pytest.raises(ssrf.SSRFError):
        asyncio.run(C.classify("file:///etc/passwd", cfg))


# ------------------------------------------------------------------ adapters: argv only, no shell
def test_ytdlp_argv_is_safe(cfg):
    a = YtDlp(cfg)
    hostile = "https://example.com/v; rm -rf / --exec 'id'"
    argv = a.build_argv(job(preset="audio"), hostile, Path("/srv/downloads/1-x"))
    assert argv[0] == "yt-dlp" and "--ignore-config" in argv and "--no-exec" in argv
    assert "--exec" not in argv and argv[-2:] == ["--", hostile]       # URL is one element after "--"
    assert argv[argv.index("--proxy") + 1] == ""                       # downloads never inherit a proxy
    assert "--no-playlist" in argv
    assert "--write-description" not in argv                           # audio extraction has no video to embed into

    video = a.build_argv(job(preset="best"), "https://example.com/v", Path("/srv/downloads/1-x"))
    for flag in ("--write-description", "--write-thumbnail", "--write-subs", "--write-auto-subs",
                 "--embed-subs", "--embed-thumbnail", "--no-write-playlist-metafiles"):
        assert flag in video
    assert video[video.index("--sub-langs") + 1] == "en"
    assert video[video.index("--sub-format") + 1] == "vtt/srt"
    assert video[video.index("--merge-output-format") + 1] == "mkv"
    assert video[video.index("--remux-video") + 1] == "mkv"


def test_ytdlp_unknown_preset_rejected(cfg):
    with pytest.raises(AdapterError):
        YtDlp(cfg).build_argv(job(preset="nope"), "https://a.com", Path("/x"))


def test_gallerydl_argv(cfg):
    argv = GalleryDl(cfg).build_argv(job(), "https://imgur.com/a/x", Path("/d"))
    assert "--config-ignore" in argv and argv[-2:] == ["--", "https://imgur.com/a/x"]


def test_aria2_options_whitelisted(cfg):
    for torrent in (False, True):
        a = Aria2Adapter(cfg, rpc=None, torrent=torrent)
        assert set(a.options(job(), Path("/d"))) <= ALLOWED_OPTS
    assert "pause-metadata" in Aria2Adapter(cfg, None, torrent=True).options(job(), Path("/d"))


def test_cookie_jar_profile_and_runtime_cookie_override(cfg):
    cfg.profiles["jar"] = {"cookie_jar_site": "example.com", "cookie_jar_profile": "Default"}
    cfg.profiles["short"] = {"cookie_jar": "example.org/Main"}
    assert cfg.profile_cookie_jar("jar") == ("example.com", "Default")
    assert cfg.profile_cookie_jar("short") == ("example.org", "Main")
    assert cfg.profile_cookie_jar("missing") is None
    y = YtDlp(cfg).build_argv(job(profile="jar"), "https://example.com/v", Path("/d"), cookies="/run/cookies.txt")
    assert y[y.index("--cookies") + 1] == "/run/cookies.txt"
    g = GalleryDl(cfg).build_argv(job(profile="jar"), "https://example.com/a", Path("/d"), cookies="/run/cookies.txt")
    assert g[g.index("--cookies") + 1] == "/run/cookies.txt"
    a = Aria2Adapter(cfg, rpc=None).options(job(profile="jar"), Path("/d"), cookies="/run/cookies.txt")
    assert a["load-cookies"] == "/run/cookies.txt"


def test_clean_env_has_no_proxy_or_secrets(cfg, monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://p:1"); monkeypatch.setenv("DLBOT_TOKEN", "123:abc")
    env = clean_env(cfg)
    assert not any("proxy" in k.lower() for k in env) and "DLBOT_TOKEN" not in env


def test_script_must_be_registered_root_owned(cfg, tmp_path):
    s = ScriptAdapter(cfg)
    with pytest.raises(AdapterError):
        s.resolve("evil.py")                                           # not registered
    p = Path(cfg.path("scripts")) / "ok.py"; p.write_text("print(1)")
    cfg.scripts["ok.py"] = {"path": str(p)}
    with pytest.raises(AdapterError):                                  # owned by the test user, not root
        s.resolve("ok.py")
    cfg.scripts["../x"] = {"path": "/etc/passwd"}
    with pytest.raises(AdapterError):
        s.resolve("../x")                                              # outside scripts dir


def test_script_command_uses_domain_rule_profile(cfg, db, monkeypatch):
    cfg.scripts = {"sub.py": {"path": "/opt/dlbot/scripts/sub.py", "needs_url": True}}
    cfg.rules = [{"domain": "youtube.com", "adapter": "ytdlp", "profile": "youtube"}]
    bot = Bot(cfg, db, object(), None, {}, object())  # type: ignore[arg-type]
    seen = {}

    async def fake_enqueue(cid, url, adapter, preset, profile, options):
        seen.update(url=url, adapter=adapter, profile=profile, options=options)

    async def ok_url(url):
        return None

    monkeypatch.setattr(bot, "_enqueue", fake_enqueue)
    monkeypatch.setattr("dlbot.bot.ssrf.check_url", ok_url)
    asyncio.run(bot.c_script(123, "sub.py https://www.youtube.com/watch?v=x"))
    assert seen == {"url": "https://www.youtube.com/watch?v=x", "adapter": "script",
                    "profile": "youtube", "options": {"script": "sub.py", "cookie_source": "rule"}}


def test_script_command_passes_user_args_only_when_enabled(cfg, db, monkeypatch):
    cfg.scripts = {"sub.py": {"path": "/opt/dlbot/scripts/sub.py", "needs_url": True, "user_args": True}}
    bot = Bot(cfg, db, object(), None, {}, object())  # type: ignore[arg-type]
    seen = {}

    async def fake_enqueue(cid, url, adapter, preset, profile, options):
        seen.update(url=url, adapter=adapter, profile=profile, options=options)

    async def ok_url(url):
        return None

    monkeypatch.setattr(bot, "_enqueue", fake_enqueue)
    monkeypatch.setattr("dlbot.bot.ssrf.check_url", ok_url)
    asyncio.run(bot.c_script(123, "sub.py https://www.youtube.com/watch?v=x bn"))
    assert seen["options"] == {"script": "sub.py", "script_args": ["bn"], "cookie_source": "none"}

    s = ScriptAdapter(cfg)
    monkeypatch.setattr(s, "resolve", lambda name: (Path("/opt/dlbot/scripts/sub.py"),
                                                    {"needs_url": True, "args": [], "user_args": True}))
    argv = s.build_argv(job(options={"script": "sub.py", "script_args": ["bn"]}),
                        "https://www.youtube.com/watch?v=x", "sub.py")
    assert argv[-3:] == ["--", "https://www.youtube.com/watch?v=x", "bn"]


def test_script_command_refuses_extra_args_without_user_args(cfg, db, monkeypatch):
    cfg.scripts = {"drive.py": {"path": "/opt/dlbot/scripts/drive.py", "needs_url": True}}

    class TG:
        def __init__(self):
            self.msgs = []

        async def send(self, cid, text):
            self.msgs.append(text)

    tg = TG()
    bot = Bot(cfg, db, tg, None, {}, object())  # type: ignore[arg-type]

    async def ok_url(url):
        return None

    monkeypatch.setattr("dlbot.bot.ssrf.check_url", ok_url)
    asyncio.run(bot.c_script(123, "drive.py https://drive.google.com/file/d/x extra"))
    assert tg.msgs == ["/script drive.py does not accept extra arguments."]


def test_bot_send_files_only_sends_configured_transcripts(cfg, db, tmp_path):
    cfg.scripts["sub.py"] = {"send_files": ["transcripts/*.txt"]}
    jobdir = Path(cfg.path("downloads")) / "job1"
    (jobdir / "transcripts").mkdir(parents=True)
    (jobdir / "transcripts" / "talk.txt").write_text("hello")
    (jobdir / "secret.txt").write_text("no")

    class TG:
        def __init__(self):
            self.docs = []
            self.msgs = []

        async def send_document(self, cid, path, caption=""):
            self.docs.append((cid, Path(path).name, caption))

        async def send(self, cid, text):
            self.msgs.append(text)

    tg = TG()
    bot = Bot(cfg, db, tg, sched=None, adapters={}, hub=None)  # type: ignore[arg-type]
    j = SimpleNamespace(id=7, adapter="script", options={"script": "sub.py"}, dirname="job1", chat_id=123)
    asyncio.run(bot.send_files(j))  # type: ignore[arg-type]
    assert tg.docs == [(123, "talk.txt", "📄 #7 transcript")]
    assert tg.msgs == []


def test_bot_send_files_sends_batch_zip(cfg, db, tmp_path):
    cfg.scripts["sub.py"] = {"send_files": ["transcripts/*.txt", "transcripts.zip"]}
    jobdir = Path(cfg.path("downloads")) / "job2"
    (jobdir / "transcripts").mkdir(parents=True)
    (jobdir / "transcripts" / "batch-index.txt").write_text("index")
    (jobdir / "transcripts.zip").write_bytes(b"PK-fake")

    class TG:
        def __init__(self):
            self.docs = []

        async def send_document(self, cid, path, caption=""):
            self.docs.append((cid, Path(path).name, caption))

        async def send(self, cid, text):
            pass

    tg = TG()
    bot = Bot(cfg, db, tg, sched=None, adapters={}, hub=None)  # type: ignore[arg-type]
    j = SimpleNamespace(id=8, adapter="script", options={"script": "sub.py"}, dirname="job2", chat_id=123)
    asyncio.run(bot.send_files(j))  # type: ignore[arg-type]
    assert tg.docs == [(123, "batch-index.txt", "📄 #8 transcript"),
                       (123, "transcripts.zip", "📦 #8 transcripts")]


# ------------------------------------------------------------------ scanner
def _mk(tmp, name, data=b"hello"):
    d = tmp / "job"; d.mkdir(exist_ok=True)
    (d / name).write_bytes(data)
    return d


def test_scan_clean_media(tmp_path, cfg):
    d = _mk(tmp_path, "pic.png", b"\x89PNG\r\n\x1a\n" + b"0" * 20)
    assert scan_job(d, cfg).verdict == "clean"


def test_scan_flags_executable_extension_magic_and_bit(tmp_path, cfg):
    assert scan_job(_mk(tmp_path, "setup.exe"), cfg).verdict == "quarantined"
    d = tmp_path / "job2"; d.mkdir()
    (d / "movie.mp4").write_bytes(b"MZ\x90\x00" + b"0" * 20)           # Windows PE disguised as video
    assert scan_job(d, cfg).verdict == "quarantined"
    d3 = tmp_path / "job3"; d3.mkdir()
    f = d3 / "data.bin"; f.write_bytes(b"x"); f.chmod(0o755)
    assert scan_job(d3, cfg).verdict == "quarantined"


def test_scan_zip_traversal_and_fake_zip(tmp_path, cfg):
    d = tmp_path / "z"; d.mkdir()
    with zipfile.ZipFile(d / "a.zip", "w") as z:
        z.writestr("../../evil", "x")
    assert scan_job(d, cfg).verdict == "quarantined"
    d2 = tmp_path / "z2"; d2.mkdir()
    (d2 / "b.zip").write_bytes(b"PKnotazip")
    assert scan_job(d2, cfg).verdict == "quarantined"


def test_scan_symlink_escape_and_bidi_rename(tmp_path, cfg):
    d = tmp_path / "s"; d.mkdir()
    os.symlink("/etc/passwd", d / "link")
    assert scan_job(d, cfg).verdict == "quarantined"
    d2 = tmp_path / "s2"; d2.mkdir()
    (d2 / "photo\u202egpj.exe").write_bytes(b"x")
    res = scan_job(d2, cfg)
    assert res.renamed == 1 and not any("\u202e" in p.name for p in d2.iterdir())


# ------------------------------------------------------------------ inline button UX (Batch 1+2)
class BtnTG:
    def __init__(self):
        self.sent = []    # (cid, text, buttons)
        self.edits = []   # (cid, mid, text, buttons)
        self.answers = []  # (cb_id, text)

    async def send(self, cid, text, buttons=None):
        self.sent.append((cid, text, buttons))
        return {"message_id": len(self.sent)}

    async def edit(self, cid, mid, text, buttons=None):
        self.edits.append((cid, mid, text, buttons))

    async def answer(self, cb_id, text=""):
        self.answers.append((cb_id, text))

    async def delete(self, cid, mid):
        pass


class FakeSched:
    def __init__(self):
        self._cap = 0
        self._jobs = 2
        self.wake = SimpleNamespace(set=lambda: None)

    def speed_cap(self):
        return self._cap

    def max_jobs(self):
        return self._jobs

    async def apply_speed(self):
        pass

    async def cancel(self, jid):
        return f"cancelled {jid}"

    async def pause(self, jid):
        return f"paused {jid}"

    def resume(self, jid):
        return f"resumed {jid}"

    def retry(self, jid):
        return f"retried {jid}"


def _cb(bot, data, mid=1):
    return asyncio.run(bot.on_callback({"id": "cb1", "data": data,
                                        "message": {"chat": {"id": 123}, "message_id": mid}}))


def test_queue_buttons_open_job_detail_and_cancel_all_confirm(cfg, db):
    j1 = db.create_job(url="https://a.com/x", display="a.com/x", adapter="aria2")
    db.create_job(url="https://a.com/y", display="a.com/y", adapter="aria2")
    tg = BtnTG()
    bot = Bot(cfg, db, tg, FakeSched(), {}, object())  # type: ignore[arg-type]
    asyncio.run(bot.c_queue(123, ""))
    flat = [b for row in tg.sent[0][2] for b in row]
    assert (f"#{j1.id}", f"v:{j1.id}") in flat
    assert ("🛑 Cancel all", "q:cancelall") in flat
    _cb(bot, f"v:{j1.id}")
    assert f"#{j1.id}" in tg.edits[0][2]
    _cb(bot, "q:cancelall")
    assert tg.edits[1][2] == "Cancel all active jobs?"
    assert ("Yes, cancel all", "q:cancelall:yes") in tg.edits[1][3][0]
    _cb(bot, "q:cancelall:no")
    assert f"#{j1.id}" in tg.edits[2][2]


def test_limit_buttons_set_speed_and_jobs(cfg, db):
    tg = BtnTG()
    bot = Bot(cfg, db, tg, FakeSched(), {}, object())  # type: ignore[arg-type]
    asyncio.run(bot.c_limit(123, ""))
    flat = [b for row in tg.sent[0][2] for b in row]
    assert ("2M", "l:speed:2M") in flat and ("Jobs 3", "l:jobs:3") in flat
    _cb(bot, "l:speed:2M")
    assert db.meta_get("limit.speed") == "2M"
    assert len(tg.edits) == 1
    _cb(bot, "l:jobs:3")
    assert db.meta_get("limit.jobs") == "3"


def test_cookie_unpin_button(cfg, db):
    tg = BtnTG()
    bot = Bot(cfg, db, tg, FakeSched(), {}, object())  # type: ignore[arg-type]
    bot._save_cookie_pins({"ytdlp:youtube.com": {"selector": "www.youtube.com/Default",
                                                 "host": "youtube.com", "saved_at": "2026-12-07"}})
    asyncio.run(bot.c_cookie(123, "pins"))
    flat = [b for row in tg.sent[0][2] for b in row]
    assert ("Unpin yt-dlp · youtube.com", "u:youtube.com") in flat
    _cb(bot, "u:youtube.com")
    assert bot._cookie_pins() == {}
    assert "none" in tg.edits[0][2]


def test_server_panel_and_update_confirm(cfg, db):
    tg = BtnTG()
    bot = Bot(cfg, db, tg, FakeSched(), {}, object())  # type: ignore[arg-type]
    asyncio.run(bot.c_server(123, ""))
    flat = [b for row in tg.sent[0][2] for b in row]
    assert ("❤️ Health", "s:health") in flat and ("🔄 Update", "s:update") in flat
    _cb(bot, "s:update")
    assert tg.edits[0][2] == "Run the pinned yt-dlp updater?"
    _cb(bot, "s:panel")
    assert tg.edits[1][2].startswith("🛠️ Server")
    _cb(bot, "s:logs")
    assert tg.sent[-1][1] == "Log is empty."


def test_script_picker_flow_consumes_next_url(cfg, db, monkeypatch):
    cfg.scripts = {"sub.py": {"path": "/opt/dlbot/scripts/sub.py", "needs_url": True, "user_args": True},
                   "drive.py": {"path": "/opt/dlbot/scripts/drive.py", "needs_url": True}}
    db.meta_set("owner_id", "42")
    tg = BtnTG()
    bot = Bot(cfg, db, tg, FakeSched(), {}, object())  # type: ignore[arg-type]
    asyncio.run(bot.c_script(123, ""))
    flat = [b for row in tg.sent[0][2] for b in row]
    assert ("sub.py", "p:sub.py") in flat and ("drive.py", "p:drive.py") in flat
    _cb(bot, "p:sub.py")
    assert tg.edits[0][2].startswith("sub.py — pick an option")
    assert ("Last 100 videos", "p:sub.py:last100") in [b for row in tg.edits[0][3] for b in row]
    _cb(bot, "p:sub.py:last100")
    assert "last100" in tg.edits[1][2]
    seen = []

    async def fake_c_script(cid, args):
        seen.append(args)

    bot.c_script = fake_c_script  # type: ignore[method-assign]
    asyncio.run(bot.handle({"message": {"from": {"id": 42}, "chat": {"id": 123, "type": "private"},
                                     "text": "https://www.youtube.com/watch?v=x", "message_id": 1}}))
    assert seen == ["sub.py https://www.youtube.com/watch?v=x last100"]
    assert db.meta_get("script_pick") is None


def test_browse_button_opens_job_files(cfg, db, tmp_path):
    j = db.create_job(url="https://a.com/x", display="a.com/x", adapter="aria2")
    tg = BtnTG()
    bot = Bot(cfg, db, tg, FakeSched(), {}, object())  # type: ignore[arg-type]
    # create the job folder the browser expects: "<id>-<name>"
    (Path(cfg.path("downloads")) / f"{j.id}-foo").mkdir(exist_ok=True)
    _cb(bot, f"b:{j.id}")
    assert tg.sent and "📂" in tg.sent[0][1]
