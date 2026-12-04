from __future__ import annotations

import importlib.util
from pathlib import Path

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
