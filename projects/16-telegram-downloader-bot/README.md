# 📥 Project 16: Telegram Media & Content Downloader Bot

> **Project ID:** `16-telegram-downloader-bot`  
> **Associated Bot:** `@downloader96bot` (ID: `8894570093`)  
> **Host:** Proxmox LXC 255 `downloader-bot` (Debian 13, **unprivileged**) at `10.60.60.10` on `vmbr6` (Management Bots Zone)  
> **Execution Mode:** Outbound HTTPS long-polling (`getUpdates`), optional proxy for the Telegram connection only  
> **Status:** 🟢 Deployed 2026-12-02; intake features deployed 2026-12-03 (`dlbot` + aria2 running in LXC 255; 62 unit tests pass; command menu set at startup). Ownership claimed and hub webhook live (2026-12-02). Pending: VPN credentials (torrent adapter), a natural hub alert to observe  
> **Source of truth:** `projects/16-telegram-downloader-bot/bot/` (deployed to `/opt/dlbot` in the container)  
> **Runbook:** [runbook.md](runbook.md) · **Hub integration:** [Project 09](../09-telegram-bot-hub/README.md)  
> **Build log:** [EXP-004](experiments/004-downloader-bot-deployment.md) · **Decision record:** [ADR-010](../../knowledge/architecture-decisions.md#adr-010-activating-the-management-bots-zone-vmbr6-and-hosting-the-downloader-bot-in-an-unprivileged-lxc-with-nested-docker)

---

## 🎯 1. What It Is

A **single-user Telegram bot that acts as a remote control for the home server.** You send a link from your phone and the server downloads it while you are away. **Files stay at home; the bot never sends them back by default.** Two owner-initiated exceptions exist: `/script sub.py <url> [list|<lang>|last<n> [lang]]` sends its cleaned transcript (English by default), subtitle-language list, or batch index/zip back, and `/files` lets the owner browse the downloads folder and explicitly confirm sending one file (up to 49 MB) back to the private chat.

The design is split in two on purpose:

| Side | Role |
| :--- | :--- |
| **Bot (thin relay)** | Authenticates you, parses what you sent, creates jobs, reports their state. **Does no downloading itself.** |
| **Server (workers)** | Classifies links, runs a persistent SQLite job queue, drives one adapter per tool, scans results, and cleans up. |

---

## 🏗️ 2. Architecture

```
 Phone ──► Telegram Cloud ◄── getUpdates (long poll, optional proxy: telegram only) ──┐
                                                                                      │
┌─────────────────────────── LXC 255 downloader-bot (10.60.60.10, vmbr6) ────────────▼──────┐
│  dlbot.service (user `dl`, systemd-hardened)                                              │
│   ├─ Bot relay ── allowlist (numeric ID) ── command/link parser ── inline-button prompts  │
│   ├─ Classifier ── magnet/.torrent → rules → yt-dlp extractors → gallery-dl → HEAD → ask  │
│   ├─ SQLite queue (WAL) ── state machine ── scheduler (concurrency, disk, timeouts)       │
│   └─ Adapters                                                                             │
│        ├─ yt-dlp        (subprocess, argv only)                                           │
│        ├─ aria2 direct  (JSON-RPC → aria2c on 127.0.0.1:6800)                             │
│        ├─ aria2 torrent (JSON-RPC → container inside gluetun's network namespace)         │
│        ├─ gallery-dl    (subprocess, argv only)                                           │
│        ├─ telegram media (Bot API getFile, ≤ 20 MB)                                     │
│        └─ custom scripts (named in server-side scripts.toml)                              │
│                                   │                                                       │
│                                   ▼                                                       │
│   /srv/downloads/<jobid>-<slug>/   one directory per job; /movetopc moves clean jobs to the PC     │
└───────────────────────────────────────────────────────────────────────────────────────────┘
       │ egress: OpenWrt `bots` zone → WAN only (+ DNS to Pi-hole). No path to any other zone.
       ▼
   Internet            Torrent traffic exits only through the gluetun VPN tunnel.
```

---

## 🌐 3. Network Placement & Router Wiring

Following [ADR-001](../../knowledge/architecture-decisions.md#adr-001-master-topology-refinement-and-ingress-egress-realignment) the container lives in the **Management Bots Zone** (`vmbr6`, `10.60.60.0/24`).

`vmbr6` had no uplink until this project. On **2026-12-02** it was wired into the OpenWrt VM (VM 100) without touching any existing zone:

| Item | Value |
| :--- | :--- |
| Proxmox vNIC | `net6: virtio=BC:24:11:60:60:01,bridge=vmbr6` (hot-plugged, no reboot) |
| OpenWrt device / interface | `eth6` / `network.bots` = `10.60.60.1/24` (static, DHCP disabled) |
| Firewall zone `bots` | `input REJECT`, `output ACCEPT`, `forward REJECT` (default-deny) |
| Rollback material | `~/backups/openwrt-vm100-pre-vmbr6-20261202.tar.gz` (router), `/root/vm100-pre-vmbr6-20261202.conf` (Proxmox host) |

**Firewall pinholes (everything else is dropped):**

| Rule | Direction | Purpose |
| :--- | :--- | :--- |
| `fwd_bots_wan` | `bots → wan` | Internet egress (Telegram, downloads, VPN) |
| `Allow-Bots-DNS-To-Pihole` | `bots → lan` `192.168.1.135:53` tcp/udp | DNS through the lab's filtered resolver |
| `Allow-Bots-Ping-Gateway` | `bots → router` icmp echo | Diagnostics |
| `Allow-Admin-SSH-To-Bots` | `lan → bots` `:22`, only from `192.168.1.2` (Proxmox) and `192.168.1.197` (workstation) | Administration |
| `Allow-Admin-Ping-To-Bots` | same sources, icmp echo | Diagnostics |
| `Reject-Bots-To-Private-Nets` *(nft comment name)* | `bots → 10/8, 172.16/12, 192.168/16, 100.64/10, 169.254/16` | Rejects every private destination except the Pi-hole DNS pinhole above it. Sits **before** the WAN forwarding. |

> The router zone is the **real** enforcement point for SSRF at the network level: even if a downloader follows a redirect to `192.168.x.x` or another zone, the packet is dropped here.

> [!WARNING]
> **Verified 2026-12-02 (probes from inside the container + `nft list ruleset`):** only `192.168.1.135:53` is reachable; every other private target is refused. However, the live router **also has a zone forwarding `bots → lan` (`fwd_bots_lan`)** that is not part of the intended design. It is neutralised *only* by the `Reject-Bots-To-Private-Nets` rule above it. Reordering or deleting that rule would expose the home LAN. Decision (2026-12-02): **keep `fwd_bots_lan`**; two attempts to remove it broke the container's internet, so egress must be redesigned first (see [EXP-004 Issue 15](experiments/004-downloader-bot-deployment.md)). The reject rule's position is enforced by a test, and the `bots` zone is defined in the router IaC (`iac/firewall_bots.py`).

---

## 🤖 4. Bot Side (Thin Relay)

**yt-dlp video jobs** always write the description and thumbnail as separate files, download English subtitles (manual or auto-generated, `en` only), remux/embed subtitles and thumbnail into MKV, then parse subtitles into `transcripts/*.txt` and delete the raw subtitle file after a successful parse. The audio preset is exempt because it has no video to embed into.

**Input.** The bot accepts **bare links** (auto-detected, several per message), **Telegram media** (photos, videos, GIFs, documents, audio up to 20 MB), **bulk link files** (`.txt`/`.urls`/`.list` documents), **Cookie Master Bot encrypted cookie bundles** (`.json` documents, owner private chat only; `/cookie list` shows jar entries), **replies** that name a method, **guest-mode mentions**, or an **explicit command**:

| Command | Meaning |
| :--- | :--- |
| `/ytdlp <url> [preset]` | Force yt-dlp. `preset` is a server-side name (e.g. `audio`, `720p`), never raw flags. |
| `/aria2c <url>` | Force aria2 direct download. |
| `/script <nameOfTheScript.py> [url]` | Run a script that is **registered by name** in `scripts.toml`. |
| `/gdl <url>` | Force gallery-dl. |

**Management commands:**

| Command | Meaning |
| :--- | :--- |
| `/info` | Versions, uptime, adapters, ffmpeg, VPN state |
| `/queue` | Queued and running jobs, with tappable #id buttons and Cancel all (confirm first) |
| `/status [id]` | Detail for one job (progress, speed, ETA, state history); without an id, lists recent jobs with tappable #id buttons |
| `/cancel <id\|all>` · `/pause <id>` · `/resume <id>` · `/retry <id>` | Job control (also as buttons on job messages) |
| `/logs [id]` | Last redacted log lines for a job (or for the bot) |
| `/disk` | Free space and largest job directories, with Browse files buttons for job folders |
| `/files [job-id]` | Browse downloads (10 per page) and send one file back after a confirm card |
| `/movetopc [dry]` | Move clean job folders to the PC (`~/Downloads/downloaderBot`) by restricted rsync, verify, then park server copies in `trash/` |
| `/delete` | Permanently empty `trash/` (only already-moved folders), after a confirm card |
| `/health` | aria2 RPC, torrent RPC + VPN, disk, DB, ffmpeg, yt-dlp version, last backup age |
| `/server` | Panel with Logs, Disk, Health, Info, Rules and Update buttons (Update asks first) |
| `/limit [speed\|jobs]` | Show or set the global speed cap / concurrency (`/limit 2M`, `/limit off`); with no arguments shows tappable speed/concurrency buttons |
| `/rules` | Read-only view of the domain rules |
| `/update` | Triggers the **pinned updater** only (see §8) |
| `/claim <code>` | One-time ownership claim (§6) |

Method commands accept several URLs; links are deduplicated by canonical URL key (host variants such as `www`/bare and YouTube `watch`/`shorts`/`youtu.be` forms of the same video count as one) and capped by `limits.max_urls_per_message` (default 10). The in-bot help is topic-based: `/help` lists the topics (download, scripts, cookies, torrents, jobs, files, server) as tappable buttons, and `/help <topic>` shows that topic. The download topic lists every active intake path (links, media, bulk files, replies, guest mode) with usage examples, and the command-menu descriptions note the multi-URL form.

**Move to PC.** `/movetopc` enqueues the registered `movetopc.py` script (also `/script movetopc.py [dry] [only:<job-folder>]`). It selects only DB jobs in state `clean`, checks the PC is alive and has enough free space (selected bytes + `movetopc.margin_gb`, default 1 GB), rsyncs each job folder to `~/Downloads/downloaderBot/<job-folder>/` on the PC, verifies the PC sha256 manifest exactly matches the server manifest, and only then parks the server folder in `/srv/downloads/trash/` (marked moved). `/delete` lists trash contents and, after a confirm card, permanently deletes only what is in `trash/` — nothing else can be deleted from Telegram. Active, paused, scanning, quarantined, failed and cancelled jobs are never touched; a PC folder that already exists with different content is a collision and is skipped with the source kept; symlinks/non-regular files refuse that job. `/movetopc dry` reports PC free space and what would move, copying and deleting nothing. The completion report (`movetopc-report.txt`) is sent back to the chat. Its job UI is migration-specific: queued/running/finished messages say Move to PC with no cookie line and no download speed/ETA, and no cookies are materialized for the script. Transport is a PC-initiated reverse SSH tunnel (`deploy/movetopc-tunnel.service`, PC user service) that forwards PC sshd to `127.0.0.1:2222` inside LXC 255 over the existing `lan → bots` admin pinhole, because Wi-Fi AP isolation blocks direct `bots → PC LAN` SSH and the `bots` zone rejects private destinations by design; no new firewall pinhole was added. The bot's dedicated key (`/etc/dlbot/movetopc_ed25519`, `dl:dl 0600`) is bound on the PC to `deploy/movetopc-receiver.sh` (`from="127.0.0.1",restrict,command=...`): it can only ask for free space, ask for a folder manifest, or rsync write-only via `rrsync` into `~/Downloads/downloaderBot`. It has no shell. The PC tunnel key is likewise restricted in the LXC to `permitlisten="127.0.0.1:2222"` port-forwarding only. If the PC is off, the tunnel is down and `/movetopc` fails before copying or deleting anything.

**File browser.** `/files` opens an inline-keyboard browser over `/srv/downloads` in the owner private chat only: directories and files are buttons (10 per page, ⬅️/➡️ paging, ⬆️ Up, 🏠 Root), newest job folders first. Tapping a file shows a confirm card (name, size, modified time); **Download** uploads it as a document with a cancel button. The browser is jailed to the downloads root — paths are resolved and symlink escapes, non-regular files, still-downloading partials (`.aria2`/`.part` siblings), and files over `files.max_send_bytes` (default 49,000,000, under the Bot API 50 MB ceiling) are refused. Menu sessions are server-side tokens with a sliding TTL (`files.session_ttl_seconds`); sendability is re-checked at upload time.

**Inline buttons** are used when detection is ambiguous, when a link is a **duplicate**, or when a job is **large** (playlists, big torrents). Job messages also carry action buttons (pause, resume, cancel, retry) plus Browse files when the job has a folder. `/queue` and `/status` list jobs with tappable #id buttons, `/limit` and `/cookie pins` have tappable settings/unpin buttons, `/server` is a tappable panel, and `/script` lets you tap a script (and, for `sub.py`, an option) and then just send the URL. **Inline mode** is paused: the code is kept for re-enable, but inline queries are not requested and `supports_inline_queries` is set false at startup because the inline picker interferes with guest replies. **Replies** in the private chat use `@save <method>` (`ytdlp`, `aria2c`, `gdl`, `auto`) and download the links or media in the replied message, including links hidden behind Telegram text-link entities. **Guest mode** is owner-only: in another non-secret chat, reply to a link with `@downloader96bot`; with nothing after it, the bot sends a picker to the private bot chat (Video / Audio / Subtitles / 720p / gallery-dl / Direct) — add `<method>` to queue it directly instead. The bot queues it and sends job details to the private bot chat. Guest mode is invoked by the bot username, so `@save` alone cannot summon it outside chats the bot can already see.  
**Connectivity:** long polling through a **configurable proxy** (`[telegram] proxy`), so it works behind NAT and in restricted networks. The proxy applies to the Telegram connection **only**.

---

## ⚙️ 5. Server Side

### 5.1 Classifier (first match wins)

1. **Magnet or `.torrent`** → aria2 torrent adapter (VPN only)
2. **Your domain rules** (`rules.toml`: domain → adapter, profile, preset)
3. **yt-dlp extractors** (offline match against yt-dlp's extractor list)
4. **gallery-dl extractors** (offline match; added after the spec's chain so image galleries are not mistaken for plain files)
5. **HEAD request** (SSRF-checked, redirects followed manually and re-checked per hop): a non-HTML body with a length or `Content-Disposition` → aria2 direct
6. **Otherwise ask** with inline buttons

### 5.2 Job state machine (SQLite, survives reboots)

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> downloading
    downloading --> scanning
    scanning --> clean
    scanning --> quarantined
    downloading --> failed
    scanning --> failed
    downloading --> paused
    paused --> queued
    queued --> cancelled
    downloading --> cancelled
    failed --> queued : /retry
```

Illegal transitions are rejected in code. Every transition is recorded with a timestamp in the job's event log.

### 5.3 Adapters (one per tool)

| Adapter | Mechanism | Notes |
| :--- | :--- | :--- |
| **yt-dlp** | subprocess, **argv array**, `--ignore-config`, never `--exec` | Presets map to server-side format selectors. Playlists ask first. ffmpeg is installed in the image. |
| **aria2 (direct)** | JSON-RPC to `aria2c` on `127.0.0.1:6800` with an RPC secret | Per-job `dir`, whitelisted options only, session file survives reboots. |
| **aria2 (torrent)** | JSON-RPC to an aria2 container **inside gluetun's network namespace** | Metadata is fetched first (`pause-metadata`), then big torrents prompt via buttons. |
| **gallery-dl** | subprocess, argv array, server-side config | Cookies referenced by profile name. |
| **telegram media** | Bot API `getFile` + streamed download to a `.part` file, then rename | Photos (largest size), videos, GIFs, documents and audio; capped by `limits.telegram_max_mb` (default 20, the Bot API ceiling). Voice, video notes and stickers are refused. `.torrent` documents are saved as files, not auto-started. |
| **custom scripts** | named entries in `scripts.toml`, run via `prlimit`, clean env, cwd = job dir | `/script` with no argument lists the registered names. `sub.py` downloads subtitles for one URL (English by default; `list` writes the available manual/auto language codes, and a language code such as `bn` selects that language) or a channel/playlist batch with `last<n>` (n = 1..500), writes transcripts under the job directory, and sends back the transcript/language list or the batch index plus `transcripts.zip`. `drive.py` (gdown) downloads a Google Drive file/folder and `mega.py` a public MEGA link (megatools); both validate their host allowlist and keep output inside the job directory. |

### 5.4 Pipeline

Each job gets **its own directory**: `/srv/downloads/<jobid>-<slug>/`. When the download ends the job is **scanned** (extension/magic mismatch, executables, archive sanity by metadata only, optional ClamAV). It then becomes `clean` or `quarantined`. **Nothing is auto-extracted or auto-run.** Quarantined jobs are moved to `/srv/downloads/.quarantine/`. You then move finished files elsewhere manually.

---

## 🔐 6. Safety

### 6.1 Access and secrets

- **Allowlist by numeric Telegram ID.** Anyone else is silently ignored (counted in the log, never answered).
- **One-time setup code** to claim ownership: generated on the server with `dlbot-claim` while no owner exists (5 wrong attempts lock the window), **single-use**, **expires** (15 min), stored only as a hash. Sent as `/claim <code>`.
- **Bot token = full control of the bot.** Stored in `/etc/dlbot/secrets.env` (`0600`, root-owned, loaded via systemd `EnvironmentFile`). **Revoke:** BotFather → `/revoke` for `@downloader96bot`, then update the file and `systemctl restart dlbot`.
- **Credentials and cookies stay server-side.** Profiles in `/etc/dlbot/profiles/` reference either a legacy static cookie file or a `cookie_jar_site`/`cookie_jar_profile` pair. Cookie Master Bot bundles arrive as age-encrypted `.json` documents with site/profile metadata inside the bundle, are imported by the local `cookie-jar`, and are materialized to a short-lived `0600` runtime file per job for yt-dlp, gallery-dl, aria2, or scripts (`DLBOT_COOKIE_FILE`). `/cookie list` shows `site / profile` entries and pins; a download command can select a cookie with `cookie=site/profile` (or a unique jar ID/profile), which pins that selector for the same tool/script + normalized host until changed or unpinned. Every queued download reports the cookie used and how it was selected (explicit override, pin, explicit profile, domain-rule profile, static profile, or none). Plaintext cookies are never typed into chat.
- **Redaction everywhere.** A single redactor strips URL userinfo, signed or token query parameters (`token`, `sig`, `X-Amz-*`, `key`, `auth`, …), bearer tokens, the bot token and RPC secrets. It runs on log records, `/logs`, the job table's display URL and every error message echoed to Telegram. The original URL is stored **encrypted at rest** (Fernet) only so `/retry` works; duplicate detection uses an HMAC of the normalized URL.

### 6.2 Command and input handling

- **No `/exec` or `/sh`.** Methods and scripts are named entries in server-side config.
- **Argument arrays only**, never shell strings. User text never reaches a shell.
- **Filenames sanitized** (`--restrict-filenames`, slugged directory names), **one directory per job**.
- **Nothing is auto-extracted or auto-run.**

### 6.3 Network

- **SSRF protection:** hostnames are resolved and every address checked against loopback, private, link-local, CGNAT, multicast, reserved and ULA ranges, **including at each redirect hop** during classification. External tools follow redirects themselves, so the **router `bots` zone default-deny** (§3) is the backstop.
- **Torrent kill switch:** the aria2-torrent container runs in gluetun's network namespace (`network_mode: service:gluetun`), so if the tunnel drops there is **no route out at all**. It is not "just pointed at a proxy". Torrents are refused while the VPN is not configured or unhealthy.
- **Two separate proxy paths:** `[telegram] proxy` applies to the Telegram client only. `[downloads] proxy` is separate and empty by default; proxy environment variables are scrubbed from every downloader subprocess.

### 6.4 Privileges and isolation

- LXC is **unprivileged** (`unprivileged: 1`, host uid 100000+). Docker runs inside with `nesting` + `keyctl`; `/dev/net/tun` is passed through for gluetun only.
- Downloaders run as unprivileged user `dl`, systemd-hardened (`ProtectSystem=strict`, `ReadWritePaths=/srv/downloads /var/lib/dlbot /var/log/dlbot`, `PrivateTmp`, `NoNewPrivileges`).
- **No Docker socket** is mounted anywhere; the bot talks to aria2 only over RPC.
- **File ownership:** container processes run as uid/gid `1000` (`dl`) so downloaded files stay movable and deletable by the same user over SSH/SFTP.

## 📏 7. Resource Limits

| Limit | Default | Mechanism |
| :--- | :--- | :--- |
| Global speed cap | off (`/limit 2M`) | aria2 `max-overall-download-limit`; yt-dlp `--limit-rate` shared per running job |
| Overall concurrency | 3 | scheduler |
| Per adapter | yt-dlp 2 · aria2 3 · torrent 2 · gallery-dl 1 · scripts 1 · telegram media 2 | scheduler |
| Intake caps | 10 links/message · bulk files 50 links / 512 KB · Telegram media 20 MB | `limits.max_urls_per_message`, `bulk_max_urls`, `bulk_file_max_kb`, `telegram_max_mb` |
| Seeding | ratio 1.0 or 30 min, upload cap | aria2 `seed-ratio`, `seed-time`, `max-overall-upload-limit` |
| Disk, before a job | free ≥ `min_free_gb` + known size | scheduler pre-check |
| Disk, while running | checked every 10 s; below hard floor → stop the job | watchdog (sizes are often unknown up front) |
| Timeouts | per-adapter max runtime; **no progress for N min** → fail | watchdog; aria2 `bt-stop-timeout` for dead torrents |

## 🛠️ 8. Reliability & Maintenance

- **Restart recovery:** on startup the DB is reconciled against aria2's real state. Orphaned `downloading` jobs are re-attached, finished, re-queued (subprocess tools resume partials) or marked `failed`.
- **Cleanup/retention:** partial files of failed or cancelled jobs are removed after 3 days, and only inside job directories the DB knows about. Old job rows are pruned after 180 days.
- **Duplicate detection:** an already queued or downloaded link prompts `[Download again] [Cancel]`.
- **Notifications** on finish or fail, rendered from `[messages]` templates in `config.toml` (queued, finished, failed, quarantined, cancelled; bad placeholders fall back to defaults). Progress message edits are **throttled to ≥ 7 s**. The Telegram **command menu** is set from code at startup (`setMyCommands`).
- **yt-dlp maintenance:** a weekly root timer runs a fixed updater; `/update` only drops a request file that a root `.path` unit consumes to run **that same fixed updater**. The venv installs `yt-dlp[default,curl-cffi,deno]` so impersonation and YouTube JS-challenge support are present; system tools include ffmpeg, AtomicParsley, and rtmpdump.
- **Backups:** daily SQLite `.backup` plus the rules/profile **config** (never secrets or cookies) to `/var/backups/dlbot`, 14 copies. Whole-container `vzdump` is a separate layer.

---

## 🗂️ 9. Layout

```
projects/16-telegram-downloader-bot/
├── README.md · runbook.md
├── experiments/          # 004-downloader-bot-deployment.md (build log, issues, current state)
├── bot/dlbot/            # Python package (relay, classifier, queue, adapters, safety)
├── bot/tests/            # pytest (ssrf, redact, classifier, db, scheduler) + smoke_server.py (real aria2/yt-dlp)
├── config/               # *.example.toml (config, rules, scripts, profile, gluetun.env)
└── deploy/               # provision.sh · install.sh · systemd/ · aria2.conf.tmpl · dlbot-update.sh
                          # dlbot-claim.sh · torrent/ (gluetun + aria2 compose, NOT started by install.sh)
iac/terraform/proxmox/lxc-downloader-bot.tf     # LXC 255
```

**Server config (`/etc/dlbot/`):** `config.toml` · `rules.toml` · `scripts.toml` · `profiles/` (`0600`) · `secrets.env` (`0600`, root) · `gluetun.env` (`0600`, VPN provider credentials) · `aria2.conf` (rendered by `install.sh`, `root:dl 0640`), plus the cookie jar identity under `cookie-jar/` (`0600`, `dl`). Code lives in a root-owned venv at `/opt/dlbot/venv`, so the service user cannot modify what it executes; `cookie-jar` state lives in `/var/lib/dlbot/cookie-jar`.

---

## 🔗 10. Bot Hub Integration

The bot is listed in the [Project 09 roster](../09-telegram-bot-hub/README.md) as a server-hosted bot in `vmbr6`; the exact event contract is documented in that README under *Downloader Bot Alert Contract*.

| Piece | State |
| :--- | :--- |
| **Sender** (`dlbot/maint.py` `Hub.push`) | ✅ Built and tested. Signs each event with HMAC-SHA256 (`DLBOT_HUB_HMAC`, generated by `install.sh`) and POSTs it to `[hub] webhook_url`. An empty URL disables it. |
| **Events** | `failed`, `quarantined`, `disk-low`, `vpn-down`. Text is redacted and capped at 500 chars before it leaves the bot. |
| **Receiver** (n8n `POST /webhook/notify`) | ✅ Built and verified 2026-12-02 ([workflow](../09-telegram-bot-hub/workflows/downloader-notify.workflow.json), Project 09 Phase 2). **Enabled and tested end to end** the same day: a test event from the bot's own `Hub.push` was delivered to Telegram; forged signatures get 401. |

**Enabling it later:**

1. **Router pinhole first. ✅ Done 2026-12-02** (`Allow-Bots-To-Nginx-Safe-HTTPS`, `10.60.60.10 → 10.10.10.10:443`, above `Reject-Bots-To-Private-Nets`; in the router IaC since 2026-12-02: `iac/firewall_bots.py`). Original plan: The `bots` zone is default-deny (§3), so the container cannot reach n8n today. Add one audited rule `bots → lan/safe` allowing only `10.10.10.10:443` (`nginx-safe`, which proxies `https://n8n.snowfox.live`) and nothing else in `vmbr1`. DNS already works through the Pi-hole pinhole, and split-horizon resolves `*.snowfox.live` to `10.10.10.10`. Documented in §3 and in the router IaC.
2. **✅ Done 2026-12-02:** set `[hub] webhook_url` to `https://n8n.snowfox.live/webhook/notify` in `/etc/dlbot/config.toml`.
3. Give n8n the same `DLBOT_HUB_HMAC` value to verify `X-Signature`.
4. `systemctl restart dlbot`.

## 📋 11. Roadmap

- [x] Bot account provisioned via `@BotFather`
- [x] Spec finalized (this document)
- [x] `vmbr6` wired into OpenWrt with default-deny zone and pinholes
- [x] LXC 255 provisioned (Terraform) and tooling installed (unprivileged, `vmbr6`, boot `order=7`)
- [x] Bot implemented, tested (51 unit tests, 15 server-side smoke checks) and deployed
- [x] Ownership claimed from the phone (2026-12-02; `meta.owner_id` set, log shows the claim)
- [x] End-to-end test from Telegram, yt-dlp link (2026-12-02; job 1 reached `clean`)
- [ ] End-to-end test from Telegram, remaining: direct HTTP link (aria2), `/queue` `/status` `/disk` `/health`, `/files` tap-through with a real upload, torrent via VPN (needs the credentials below)
- [ ] VPN provider credentials supplied (torrent adapter stays disabled until then)
- [x] Hub webhook enabled in the bot config and a real `dlbot` sender event delivered (2026-12-02; natural alerts not yet observed)
- [x] Intake features deployed (2026-12-03): multi-URL messages and commands, Telegram media, bulk link files, command menu + job buttons, `[messages]` templates, owner-only inline mode, reply triggers (62 unit tests)
- [x] Cookie-jar runtime deployed (2026-12-04): encrypted bundle import in the owner private chat, per-job runtime cookie materialization, Karigori migrated from plaintext cookies to `www.karigoripathsala.com / Default` (69 unit tests, PR #5)
- [x] Scoped cookie pins deployed (2026-12-04): explicit `cookie=site/profile` pins per adapter/script + host, queued and `/status` cookie reporting, `/cookie pins` and `/cookie unpin` (78 unit tests, PR #13)
- [ ] YouTube cookie default wiring (checked 2026-12-12): the jar holds `www.youtube.com / Default` (ID 2, imported 2026-12-07) alongside Karigori, but `/etc/dlbot/rules.toml` still has only the `karigoripathsala.com` rule and `/etc/dlbot/profiles/` only `karigori.toml`, so plain YouTube links run unauthenticated. Explicit `cookie=www.youtube.com/Default` pins per adapter/script + normalized host (`youtu.be` and `/script sub.py` are separate pin scopes). To make it default: add a `youtube` profile with `cookie_jar_site = "www.youtube.com"` / `cookie_jar_profile = "Default"`, add `youtube.com` and `youtu.be` yt-dlp rules using that profile, restart `dlbot`, then verify one plain YouTube link reports the domain-rule cookie.
- [x] yt-dlp sidecars deployed (2026-12-04): description and thumbnail sidecars, English subtitles embedded into MKV, parsed `transcripts/*.txt` (80 unit tests, PR #14)
- [x] `/files` browser deployed (2026-12-05): jailed downloads browser with confirm card, 49 MB send limit, partials refused (90 unit tests, PR #15)
- [x] `fwd_bots_lan` decision (2026-12-02): **keep it**; redesign egress before another removal attempt (EXP-004 Issue 15)
- [x] Terraform `startup` drift fixed in code (2026-12-02): `terraform plan` shows no resource changes; `apply` still needs approval (EXP-004 Issue 17)
- [x] `bots` zone and rules added to the router IaC with tests (2026-12-02, EXP-004 Issue 18)
- [ ] Test the torrent kill switch end to end once VPN credentials exist (`docker stop gluetun` must cut `aria2-torrent` off)
- [x] Commit the project (commits `89f849e` and `06fc368`, working tree clean on 2026-12-02)
- [x] `DLBOT_DB_KEY` backed up in Vaultwarden (confirmed by the owner, 2026-12-02)
- [ ] Observe one natural hub alert (real `failed` / `quarantined` / `disk-low`)
- [ ] Test a full LXC / host reboot and a `vzdump` backup of LXC 255 (no dump found on 2026-12-02)
