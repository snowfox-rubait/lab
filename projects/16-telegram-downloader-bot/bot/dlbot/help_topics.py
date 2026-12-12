"""Topic-based help for the downloader bot.

``/help`` sends only the index plus inline topic buttons. ``/help <topic>``
sends one topic. Keeping each topic in this module (instead of one long
``HELP`` string in ``bot.py``) keeps new features from turning the index
into an unmaintainable wall of text. Every command in ``COMMAND_MENU``
must be named in exactly one topic; the index names every topic.
"""
from __future__ import annotations

HELP_TOPICS: dict[str, dict[str, str]] = {
    "download": {
        "title": "Download",
        "summary": "Links, media, methods and presets",
        "body": """⬇️ Download
• Links: paste one or several links. Duplicate links are skipped.
• Media: send a photo, video, GIF, document or audio file up to 20 MB. Voice, video notes and stickers are refused.
• Bulk: send a .txt, .urls or .list file with one link per line (up to 50 links).
• Reply: in this chat, reply to a link or media with @save ytdlp, @save aria2c, @save gdl or @save auto.
• Guest: in another chat, reply to a link or media with @downloader96bot. With nothing after it, you get a picker in your private chat (Video / Audio / Subtitles / 720p / gallery-dl / Direct); add ytdlp, aria2c, gdl or auto to queue it directly. Exact @save cannot summon a guest bot.

🎛️ Methods
/ytdlp <url>... [preset] [p=profile] [cookie=<redacted>]
/aria2c <url>... [p=profile] [cookie=<redacted>]
/gdl <url>... [p=profile] [cookie=<redacted>]
Presets: best, audio, 1080p, 720p, 480p, subs.
Playlists with more than 2 items ask: All or First only.
yt-dlp video jobs also save description + thumbnail, embed English subtitles/thumbnail into MKV, and write transcripts/*.txt.""",
    },
    "scripts": {
        "title": "Scripts",
        "summary": "sub.py, drive.py, mega.py and movetopc.py",
        "body": """🧩 Scripts
/script — tap a script, then send its URL
/script sub.py <url> [list|<lang>|last<n> [lang]] — transcript(s) (default en), language list, or batch zip
/script drive.py <url> [p=profile] [cookie=<redacted>] — Google Drive file or folder
/script mega.py <url> — public MEGA file or folder link
/script movetopc.py [dry] — same as /movetopc (see /help files)

sub.py details:
• Tap sub.py in /script, then pick English, List languages, Last 10 or Last 100 — or type the selection yourself. No selection means English. /script sub.py <url> list sends back the manual/auto subtitle language codes.
• One language code selects that language, e.g. bn or pt-BR.
• last<n> downloads subtitles for the latest n videos of a channel or playlist (n = 1..500). Channel handles are normalized to their /videos page.
• A batch sends back transcripts/batch-index.txt plus transcripts.zip. Script send-back is limited to 20 MB, so a very large batch zip stays on the server.
• /script sub.py <url> [p=profile] [cookie=<redacted>] also works when a cookie profile is needed.
• drive.py can use a Google cookie profile for private Drive links. mega.py does not support password-protected links.""",
    },
    "cookies": {
        "title": "Cookies",
        "summary": "Cookie bundles, pins and selectors",
        "body": """🍪 Cookies
Send a Cookie Master Bot encrypted .json bundle here to import it.
/cookie list — show cookie-jar entries and pins
/cookie pins — show scoped cookie pins
/cookie unpin <host|all> — clear cookie pins (or tap Unpin next to a pin)
cookie=<redacted>
Every queued download says which cookie it used and how it was selected.""",
    },
    "torrents": {
        "title": "Torrents",
        "summary": "Magnets and .torrent files",
        "body": """🧲 Torrents
Magnets and .torrent links are accepted, but torrent jobs stay held until the VPN torrent stack is enabled.""",
    },
    "jobs": {
        "title": "Jobs",
        "summary": "Queue, status, pause, retry and cancel",
        "body": """📋 Jobs
/queue · /status [id] · /cancel <id|all>
/pause <id> · /resume <id> · /retry <id>
/queue and /status list jobs with tappable #id buttons that open the job detail. Job messages include Pause, Resume, Cancel and Retry buttons where they apply, plus Browse files when the job has a folder. /queue also has a Cancel all button with a confirm step. You get a message when a job finishes, fails, is quarantined or is cancelled.""",
    },
    "files": {
        "title": "Files",
        "summary": "Browse downloads, send files back, move to PC",
        "body": """📂 Files
/files [job-id] — browse the downloads folder and send a file back here (up to 49 MB). Tap a file to see its details, then Download to confirm.
This browser is owner-private only. Still-downloading files are refused. Job details and the disk listing also have Browse files buttons that open that job's folder.
/movetopc — move clean (finished) job folders to the PC (~/Downloads/downloaderBot) by restricted rsync, verify checksums, then park the server copies in trash/. /movetopc dry only reports PC free space and what would move. Active, paused, scanning and quarantined jobs are never moved.
/delete — permanently empty trash/ (only folders /movetopc already moved land there), after a confirm card.""",
    },
    "server": {
        "title": "Server",
        "summary": "Logs, disk, health and limits",
        "body": """🛠️ Server
/server — panel with Logs, Disk, Health, Info, Rules and Update buttons (Update asks first)
/logs [id] · /disk · /health · /info
/limit [2M|off|jobs N] · /rules · /update
/limit with no arguments shows tappable speed and concurrency buttons.""",
    },
}

HELP_ALIASES = {
    "download": "download",
    "downloads": "download",
    "method": "download",
    "methods": "download",
    "script": "scripts",
    "scripts": "scripts",
    "cookie": "cookies",
    "cookies": "cookies",
    "torrent": "torrents",
    "torrents": "torrents",
    "job": "jobs",
    "jobs": "jobs",
    "file": "files",
    "files": "files",
    "server": "server",
}


def help_topic_key(arg: str | None) -> str | None:
    """Normalize a /help argument (or callback topic) to a topic key."""
    if not arg:
        return None
    return HELP_ALIASES.get(arg.strip().lower().split()[0])


def help_index_text() -> str:
    lines = [
        "📥 Downloader bot",
        "Send links or media here; the home server downloads them. Files stay at home, except transcripts/batch zips from sub.py and files you pick with /files.",
        "",
        "Pick a topic below, or use /help <topic>:",
        "",
    ]
    for key, topic in HELP_TOPICS.items():
        lines.append(f"• /help {key} — {topic['summary']}")
    return "\n".join(lines)


def help_topic_text(key: str) -> str:
    return HELP_TOPICS[key]["body"]


def help_keyboard() -> list[list[tuple[str, str]]]:
    """Inline topic buttons for the /help index (two per row)."""
    keys = list(HELP_TOPICS)
    rows: list[list[tuple[str, str]]] = []
    for i in range(0, len(keys), 2):
        rows.append([(HELP_TOPICS[k]["title"], f"h:{k}") for k in keys[i:i + 2]])
    return rows


def help_back_keyboard() -> list[list[tuple[str, str]]]:
    return [[("← All topics", "h:index")]]


# Backwards-compatible name: the index is what /start and /help now send.
HELP = help_index_text()
HELP_INDEX = HELP
