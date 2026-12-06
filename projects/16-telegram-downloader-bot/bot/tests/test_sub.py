from __future__ import annotations

import importlib.util
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from dlbot.subtitles import write_transcripts

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "sub.py"
spec = importlib.util.spec_from_file_location("sub_script", SCRIPT)
sub = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(sub)


def test_clean_srt_text_strips_timing_tags_and_repeats():
    raw = """1
00:00:00,000 --> 00:00:01,000
<i>Hello</i>   world

2
00:00:01,000 --> 00:00:02,000
Hello world

3
00:00:02,000 --> 00:00:03,000
Next &amp; line
"""
    assert sub.clean_srt_text(raw) == "Hello world\nNext & line\n"


def test_build_command_is_single_video_and_uses_cookie_file(tmp_path):
    cookie = tmp_path / "cookies.txt"
    cookie.write_text("# Netscape HTTP Cookie File\n")
    cmd = sub.build_command("https://example.com/watch?v=1", tmp_path, str(cookie))
    assert "--no-playlist" in cmd
    assert "--yes-playlist" not in cmd
    assert cmd[cmd.index("--sub-langs") + 1] == "en"
    assert cmd[cmd.index("--sub-format") + 1] == "vtt/srt/best"
    assert cmd[cmd.index("--retries") + 1] == "3"
    assert cmd[cmd.index("--cookies") + 1] == str(cookie)
    assert cmd[-2:] == ["--", "https://example.com/watch?v=1"]
    bn = sub.build_command("https://example.com/watch?v=1", tmp_path, None, lang="bn")
    assert bn[bn.index("--sub-langs") + 1] == "bn"


def test_normalize_selections_defaults_and_validates():
    assert sub.normalize_selections([]) == ("download", "en", None)
    assert sub.normalize_selections(["list"]) == ("list", None, None)
    assert sub.normalize_selections(["LIST"]) == ("list", None, None)
    assert sub.normalize_selections(["bn"]) == ("download", "bn", None)
    assert sub.normalize_selections(["pt-BR"]) == ("download", "pt-BR", None)
    assert sub.normalize_selections(["last25"]) == ("batch", "en", 25)
    assert sub.normalize_selections(["last250", "bn"]) == ("batch", "bn", 250)
    assert sub.normalize_selections(["bn", "last25"]) == ("batch", "bn", 25)
    for bad in (["all"], ["en,bn"], ["en.*"], ["--cookies"], ["en/us"], ["last0"], ["last501"],
                ["list", "bn"], ["bn", "en"], ["last10", "last20"]):
        with pytest.raises(ValueError):
            sub.normalize_selections(bad)


def test_format_language_list_omits_subtitle_urls():
    info = {
        "title": "Talk",
        "id": "abc",
        "subtitles": {"bn": [{"ext": "vtt", "url": "https://secret.example/bn", "name": "Bengali"}]},
        "automatic_captions": {"en": [{"ext": "srt", "url": "https://secret.example/en"}]},
    }
    text = sub.format_language_list(info)
    assert "Subtitle languages for Talk [abc]" in text
    assert "- bn — Bengali (vtt)" in text
    assert "- en (srt)" in text
    assert "secret.example" not in text


def test_main_list_mode_writes_language_file(tmp_path, monkeypatch):
    info = {"title": "Talk", "id": "abc",
            "subtitles": {"bn": [{"ext": "vtt", "name": "Bengali"}]},
            "automatic_captions": {"en": [{"ext": "srt"}]}}
    monkeypatch.setattr(sub.shutil, "which", lambda name: "/usr/bin/yt-dlp")
    monkeypatch.setattr(sub.subprocess, "run",
                        lambda cmd, **kw: SimpleNamespace(returncode=0, stdout=json.dumps(info), stderr=""))
    assert sub.main(["--output-dir", str(tmp_path), "https://example.com/watch?v=1", "list"]) == 0
    text = (tmp_path / "transcripts" / "subtitle-languages.txt").read_text(encoding="utf-8")
    assert "- bn — Bengali (vtt)" in text


def test_main_downloads_selected_language(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(sub.shutil, "which", lambda name: "/usr/bin/yt-dlp")

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        outdir = Path(cmd[cmd.index("-o") + 1]).parent
        (outdir / "Talk [abc].bn.vtt").write_text(
            "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nহ্যালো\n", encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="")

    monkeypatch.setattr(sub.subprocess, "run", fake_run)
    assert sub.main(["--output-dir", str(tmp_path), "https://example.com/watch?v=1", "bn"]) == 0
    assert seen["cmd"][seen["cmd"].index("--sub-langs") + 1] == "bn"
    assert (tmp_path / "transcripts" / "Talk [abc].txt").read_text(encoding="utf-8") == "হ্যালো\n"


def test_normalize_batch_url_uses_videos_tab():
    assert sub.normalize_batch_url("https://m.youtube.com/@full-swing/") == "https://www.youtube.com/@full-swing/videos"
    assert sub.normalize_batch_url("https://www.youtube.com/channel/UC123") == "https://www.youtube.com/channel/UC123/videos"
    assert sub.normalize_batch_url("https://www.youtube.com/@full-swing/videos") == "https://www.youtube.com/@full-swing/videos"
    assert sub.normalize_batch_url("https://example.com/playlist") == "https://example.com/playlist"


def test_main_batch_lastn_writes_index_and_zip(tmp_path, monkeypatch):
    info = {"title": "Channel", "entries": [
        {"id": "v1", "title": "One", "url": "https://www.youtube.com/watch?v=v1"},
        {"id": "v2", "title": "Two", "url": "https://www.youtube.com/watch?v=v2"},
        {"id": "v3", "title": "Three", "url": "https://www.youtube.com/watch?v=v3"},
    ]}
    monkeypatch.setattr(sub.shutil, "which", lambda name: "/usr/bin/yt-dlp")

    def fake_run(cmd, **kw):
        if "--flat-playlist" in cmd:
            assert cmd[cmd.index("--playlist-items") + 1] == "1:3"
            return SimpleNamespace(returncode=0, stdout=json.dumps(info), stderr="")
        url = cmd[-1]
        vid = url.rsplit("=", 1)[-1]
        if vid == "v3":
            return SimpleNamespace(returncode=0, stdout="")
        outdir = Path(cmd[cmd.index("-o") + 1]).parent
        (outdir / f"Title [{vid}].en.vtt").write_text(
            f"WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nhello {vid}\n", encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="")

    monkeypatch.setattr(sub.subprocess, "run", fake_run)
    assert sub.main(["--output-dir", str(tmp_path), "https://m.youtube.com/@full-swing/", "last3"]) == 0
    index = (tmp_path / "transcripts" / "batch-index.txt").read_text(encoding="utf-8")
    assert "Downloaded: 2" in index
    assert "No subtitles: 1" in index
    assert "Partial: no" in index
    with zipfile.ZipFile(tmp_path / "transcripts.zip") as zf:
        assert sorted(zf.namelist()) == ["index.txt", "transcripts/Title [v1].txt", "transcripts/Title [v2].txt"]


def test_main_batch_enumeration_failure_returns_nonzero(tmp_path, monkeypatch):
    monkeypatch.setattr(sub.shutil, "which", lambda name: "/usr/bin/yt-dlp")
    monkeypatch.setattr(sub.subprocess, "run",
                        lambda cmd, **kw: SimpleNamespace(returncode=1, stdout="", stderr="ERROR: unavailable"))
    assert sub.main(["--output-dir", str(tmp_path), "https://www.youtube.com/@x/videos", "last2"]) == 1
    assert not (tmp_path / "transcripts.zip").exists()


def test_write_transcripts_deletes_raw_subtitles_after_parse(tmp_path):
    raw = tmp_path / "Video [abc].en.vtt"
    raw.write_text("WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nHello world\n", encoding="utf-8")
    assert write_transcripts(tmp_path) == 1
    assert not raw.exists()
    assert (tmp_path / "transcripts" / "Video [abc].txt").read_text(encoding="utf-8") == "Hello world\n"


def test_write_transcripts_keeps_raw_subtitle_when_parse_is_empty(tmp_path):
    raw = tmp_path / "Video [abc].en.srt"
    raw.write_text("1\n00:00:00,000 --> 00:00:01,000\n\n", encoding="utf-8")
    assert write_transcripts(tmp_path) == 0
    assert raw.exists()
