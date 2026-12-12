# 🛠️ Project 16 Runbook: Telegram Downloader Bot (`dlbot`)

Architecture and safety design: [README.md](README.md). This file is the operational reference.

## 1. Quick Facts

| Item | Value |
| :--- | :--- |
| Container | LXC **255** `downloader-bot`, Debian 13, **unprivileged**, `10.60.60.10` on `vmbr6` |
| Access | `ssh -i ~/.ssh/id_rsa_gemini_codeberg root@10.60.60.10` (admin pinhole: only Proxmox `192.168.1.2` and the workstation `192.168.1.197`) or `ssh proxmox` → `pct enter 255` |
| Services | `dlbot` (bot + scheduler), `aria2-direct` (RPC `127.0.0.1:6800`), `dlbot-update.path` + `dlbot-update.timer` |
| Code / venv | `/opt/dlbot/venv` (root-owned; the service user cannot modify it) |
| Config / secrets | `/etc/dlbot/` (`config.toml`, `rules.toml`, `scripts.toml`, `profiles/`, `secrets.env` `0600`, `gluetun.env` `0600`, `aria2.conf`) |
| State / logs / backups | `/var/lib/dlbot` (`jobs.db`) · `/var/log/dlbot` · `/var/backups/dlbot` |
| Downloads | `/srv/downloads/<jobid>-<slug>/` (own 16 GB volume, `backup=false`); quarantine in `.quarantine/` |
| Boot order | `startup: order=7,up=0` (after router, DB, DNS), declared in `iac/terraform/proxmox/lxc-downloader-bot.tf` (equivalent to `pct set 255 --startup order=7,up=0`) |

## 2. First-Time Ownership Claim

The bot answers **nobody** until an owner is claimed (messages are only counted in the log).

```bash
ssh -i ~/.ssh/id_rsa_gemini_codeberg root@10.60.60.10 dlbot-claim      # prints a single-use code, valid 15 minutes
```

Then send `/claim <code>` to `@downloader96bot` in a **private chat**. Five wrong attempts lock the window; run `dlbot-claim` again for a new code.
To hand the bot to a different Telegram account, clear the owner (the bot reads it from the DB on every message, no restart needed) and claim again:
`sqlite3 /var/lib/dlbot/jobs.db "delete from meta where k='owner_id'"` then `dlbot-claim`.

## 3. Everyday Operations

```bash
systemctl status dlbot aria2-direct          # health
journalctl -u dlbot -f --output=cat          # live log (already redacted)
journalctl -u dlbot -p warning --since today
sqlite3 /var/lib/dlbot/jobs.db "select id,adapter,state,title from jobs order by id desc limit 15"
systemctl restart dlbot                      # safe: running jobs are re-attached or re-queued on startup
```

From Telegram: `/queue`, `/status <id>`, `/health`, `/disk`, `/logs`, `/limit 2M`, `/limit off`, `/update`, `/server` (tappable panel). `/queue`/`/status` list jobs with tappable #id buttons, `/limit` and `/cookie pins` have tappable buttons, and `/script` lets you tap a script (and a `sub.py` option) and then send its URL.
Intake paths: several links per message or method command; photos, videos, GIFs, documents and audio up to 20 MB; `.txt`/`.urls`/`.list` bulk link files; Cookie Master Bot encrypted bundle `.json` documents (owner private chat only; bundle metadata supplies site/profile and is imported into `cookie-jar`; `/cookie list` shows entries and pins; `cookie=site/profile` selects and pins that cookie for the same tool/script + normalized host); private-chat reply `@save <method>`; guest-mode reply `@downloader96bot` in another non-secret chat (bare mention sends a Video/Audio/Subtitles/720p/gallery-dl/Direct picker to the private chat; add `<method>` to queue directly). Inline mode is paused (code kept, queries not requested). The command menu and guest mode are set at startup, so they appear after a `dlbot` restart. Message wording is configurable under `[messages]` in `/etc/dlbot/config.toml` (new keys fall back to code defaults; `install.sh` never overwrites the live config).
yt-dlp video jobs always include `.description` and thumbnail sidecars, embed English subtitles/thumbnail into MKV, and write parsed `transcripts/*.txt` (raw `.srt`/`.vtt` deleted only after a non-empty transcript is written). Finished files stay in `/srv/downloads/<job>/`; move them out with `/movetopc` (below) or yourself (SFTP as user `dl`, uid/gid 1000, same ownership inside and outside containers). Exceptions: `/script sub.py <url>` saves its transcript under `/srv/downloads/<job>/transcripts/` and sends that `.txt` back to the chat, and `/files [job-id]` opens a paged inline browser over `/srv/downloads` (owner private chat only, jailed to that root) where tapping a file shows a confirm card and **Download** sends it back if it is at most `files.max_send_bytes` (default 49,000,000). Still-downloading partials and symlink escapes are refused; menu sessions expire after `files.session_ttl_seconds` idle. The script was adapted for the bot by removing browser-profile cookie reads and playlist mode; it uses `DLBOT_COOKIE_FILE` when a job profile/cookie selector supplies one. `/script sub.py <url>` defaults to English, `/script sub.py <url> list` sends back the available manual/auto subtitle language codes, and `/script sub.py <url> <lang>` (for example `bn`) downloads that one language; `all`, comma lists, and regex selectors are refused. For a channel or playlist, `/script sub.py <url> last<n>` (n = 1..500, optional language token such as `last250 bn`) enumerates the latest n videos, downloads that language's subtitles sequentially with per-video failure isolation, keeps transcripts under `batch-transcripts/`, and sends back `transcripts/batch-index.txt` plus `transcripts.zip`; YouTube channel handles are normalized to their `/videos` page. Live testing found the original `en,en.*` selector also fetched translated variants and could fail on a 429 after English captions downloaded; the bot script requests the selected language only and parses VTT/SRT directly. Two more registered scripts cover hosts the adapters handle poorly: `/script drive.py <url>` (Google Drive file/folder via gdown; public/shared links, or private ones when the job's cookie profile supplies Google cookies) and `/script mega.py <url>` (public MEGA link via megatools `megadl`; password-protected links unsupported). Both re-validate their host allowlist and refuse output outside the job directory.

### /movetopc (move clean downloads to the PC)

`/movetopc` (or `/script movetopc.py`) moves only `clean` job folders to `~/Downloads/downloaderBot/<job-folder>/` on the workstation, verifies sha256 manifests, then parks the server copies in `/srv/downloads/trash/`. `/delete` empties only `trash/` after a confirm card. `/movetopc dry` is preflight only (PC alive + free space + selected folders/files/bytes); `/movetopc only:<job-folder>` moves one clean folder. Collisions (PC folder exists with different content), symlinks, insufficient PC space, and an unreachable PC all keep the source. Clean DB rows whose folder is already gone count as already moved; rerunning with nothing left succeeds without contacting the PC. The report is sent back as `movetopc-report.txt`. Job messages are migration-specific (no cookie line, no download speed/ETA); the script never materializes cookies.

Wiring (set up 2026-12-12): direct `bots → 192.168.1.197:22` does not work — the `bots` zone rejects private nets, the LAN zone masquerades, and Wi-Fi AP isolation blocks new wired→wireless inbound to the PC (PC UFW already allowed SSH; a temporary narrow UFW rule was added during diagnosis and removed again). Instead the PC runs a user service `movetopc-tunnel.service` (`deploy/movetopc-tunnel.service`) that SSHes to `dl@10.60.60.10` over the existing admin pinhole and reverse-forwards PC sshd to `127.0.0.1:2222` in LXC 255. The tunnel key (`~/.ssh/movetopc_tunnel_ed25519` on the PC) is restricted in `/home/dl/.ssh/authorized_keys` to `restrict,port-forwarding,permitlisten="127.0.0.1:2222"`. The bot key (`/etc/dlbot/movetopc_ed25519`, `dl:dl 0600`; pinned host key in `/etc/dlbot/movetopc_known_hosts`) is bound in the PC `~/.ssh/authorized_keys` to `~/.local/bin/movetopc-receiver` (`deploy/movetopc-receiver.sh`) with `from="127.0.0.1",restrict,command=...`: free-space, manifest, and `rrsync -wo` into `~/Downloads/downloaderBot` only, no shell. Live `[movetopc]` config is in `/etc/dlbot/config.toml` (`host=127.0.0.1`, `port=2222`, `margin_gb=1.0`); `install.sh` registers `movetopc.py` in `scripts.toml` if missing.

Checks: on the PC, `systemctl --user status movetopc-tunnel`; in LXC 255, `ss -tlnp | grep 2222` and, as `dl`, `ssh -i /etc/dlbot/movetopc_ed25519 -o UserKnownHostsFile=/etc/dlbot/movetopc_known_hosts -p 2222 test@127.0.0.1 movetopc-df` (prints free bytes; any other command is refused). PC off/asleep = tunnel down = `/movetopc` fails safely before copying. After a PC power outage the LXC sshd can hold a stale `127.0.0.1:2222` listener (tunnel logs `remote port forwarding failed`); `/etc/ssh/sshd_config.d/60-movetopc-tunnel.conf` sets `ClientAliveInterval 30`/`ClientAliveCountMax 3` so it clears itself within ~90s. Note `rrsync` disables rsync `-s/--protect-args`; do not re-add it.

## 4. Deploying a Code Change

From the workstation, in `projects/16-telegram-downloader-bot/`:

```bash
(cd bot && python -m venv /tmp/dlbot-venv && /tmp/dlbot-venv/bin/pip install -q "httpx[socks]" cryptography pytest pytest-asyncio \
  && PYTHONPATH=. /tmp/dlbot-venv/bin/python -m pytest -q)           # unit tests first
SSHC="ssh -i ~/.ssh/id_rsa_gemini_codeberg root@10.60.60.10"
tar czf - --exclude='__pycache__' --exclude='*.egg-info' --exclude='.pytest_cache' --exclude='.venv' --exclude='build' bot deploy config \
  | $SSHC 'rm -rf /root/dlbot-src && mkdir -p /root/dlbot-src && tar xzf - -C /root/dlbot-src'
$SSHC 'bash /root/dlbot-src/deploy/install.sh'                       # idempotent; keeps /etc/dlbot and the DB
```

Server-side smoke test (real aria2 + yt-dlp, throw-away DB, never touches the live queue):

```bash
$SSHC 'install -m 644 /root/dlbot-src/bot/tests/smoke_server.py /tmp/smoke_server.py && set -a && . /etc/dlbot/secrets.env && set +a \
  && cd /tmp && runuser -u dl --preserve-environment -- /opt/dlbot/venv/bin/python /tmp/smoke_server.py; rm -f /tmp/smoke_server.py'
```

**First install on a fresh container:** `pct` features and TUN are not Terraform-managed (`keyctl` is root@pam-only). After `terraform apply`:
`pct set 255 --features nesting=1,keyctl=1 && pct set 255 --dev0 /dev/net/tun,mode=0666` (the boot order comes from the Terraform `startup` block), then `provision.sh`, then `DLBOT_TOKEN=... install.sh`.

## 5. Secrets

| Secret | Where | Rotate |
| :--- | :--- | :--- |
| Bot token | `secrets.env` `DLBOT_TOKEN` (source of truth: lab `.env` `TELEGRAM_BOT_TOKEN_DOWNLOADER`) | BotFather → `/revoke` → update lab `.env` → `DLBOT_TOKEN=<new> bash install.sh` (only replaces the token) |
| DB key (`DLBOT_DB_KEY`) | `secrets.env` | **Back it up in Vaultwarden.** It encrypts stored URLs for `/retry`. Lose it and old retries fail; new jobs are unaffected. Do not rotate casually. |
| aria2 RPC secrets | `secrets.env` + rendered `aria2.conf` | Edit `secrets.env`, run `install.sh` (re-renders `aria2.conf`), `systemctl restart aria2-direct dlbot` |
| Hub HMAC (`DLBOT_HUB_HMAC`) | `secrets.env` **and** the Crypto node of the n8n workflow `dlbotNotify00001` (plaintext in `n8n_db`) | Rotated 2026-12-02; `dlbot` restarted and using it. Rotate both sides together; see Project 09 README for the safe procedure. |
| Cookies / credentials | `/etc/dlbot/profiles/` (`0600`), cookie jar `/var/lib/dlbot/cookie-jar`, identity `/etc/dlbot/cookie-jar/identity.txt` (`0600`, `dl`); jar public key `age1td8t8nmtxrvn8wvv0r8c00fzmxs5hdmu5z057gs67f0twgkzmvcs4sn7lq` | Referenced by profile name in `rules.toml`; encrypted bundles only in chat; runtime cookie files under `/var/lib/dlbot/cookie-runtime` are deleted after each job. Karigori uses `www.karigoripathsala.com / Default` in the jar; its old plaintext cookie file was removed after the 2026-12-04 migration |

Secrets are never in git (`.gitignore` covers `secrets.env`, `gluetun.env`), never in backups, and never in logs (global redaction filter).

## 6. Tool Updates

`dlbot-update.timer` runs the pinned updater weekly (Sun ~04:30). `/update` only drops `/var/lib/dlbot/update.request`; the root `dlbot-update.path` unit then runs the same fixed `/usr/local/sbin/dlbot-update` (pip upgrade of `yt-dlp[default,curl-cffi,deno]`, `gallery-dl`, and `requests[socks]` inside the venv). Log: `/var/log/dlbot-update.log`.

## 7. Enabling Torrents (needs a VPN account)

Torrents stay **disabled** (`torrent.enabled = false`; magnets are held with a clear note) until the tunnel exists.

1. Fill `/etc/dlbot/gluetun.env` (`0600`): provider, `VPN_TYPE`, credentials (see `config/gluetun.env.example`).
2. `cd /opt/dlbot/torrent && docker compose --env-file /etc/dlbot/secrets.env up -d --build`
3. Verify the tunnel and the **kill switch**: `docker exec gluetun wget -qO- https://ifconfig.me` shows the VPN IP; `docker stop gluetun` must make `docker exec aria2-torrent wget -T3 -qO- https://ifconfig.me` fail.
4. Check which health URL your gluetun version serves (`/v1/vpn/status` or `/v1/openvpn/status`), set `torrent.vpn_status_url`, then set `torrent.enabled = true` in `config.toml` and `systemctl restart dlbot`. `/health` should show the VPN as running.
5. If the control server asks for auth, add a gluetun auth config or publish only the status route; the scheduler needs a plain `{"status":"running"}` response.

## 8. Backups and Restore

- The bot writes a daily SQLite `.backup` plus rules/profile **config** (no secrets, no cookies) to `/var/backups/dlbot` (14 kept).
- Proxmox `vzdump` of LXC 255 covers the root disk; the downloads volume is excluded on purpose.
- Restore the queue: stop `dlbot`, copy `jobs.db` from a backup dir to `/var/lib/dlbot/` (owner `dl`), start `dlbot`. Startup recovery reconciles interrupted jobs.

## 9. Troubleshooting

| Symptom | Check / fix |
| :--- | :--- |
| Bot never answers | No owner yet (`dlbot-claim`), or you are writing from a non-owner account / a group. Log shows `ignored message from non-owner`. |
| `connected as @...` never appears | Telegram unreachable: test `curl -sI https://api.telegram.org`; if filtered set `[telegram] proxy`. DNS returns AAAA records but the zone has no IPv6; `provision.sh` disables IPv6 and prefers IPv4. |
| `RPC unreachable` for aria2 | `systemctl status aria2-direct`; secret mismatch after editing `secrets.env` (re-run `install.sh`). Torrent RPC is expected to be unreachable until section 7 is done. |
| Job stuck `downloading` | Watchdog fails jobs after `no_progress_minutes`/`max_runtime_hours`. `/cancel <id>` then `/retry <id>`. |
| Job `waiting for disk space` | `/disk`; free space or lower `downloads.min_free_gb`. The hard floor stops running jobs. |
| Link refused as unsafe | SSRF guard blocked a private/loopback/link-local target (also enforced by the router `bots` zone). Working as intended. |
| Telegram media refused as too large | Bot API `getFile` ceiling: media over `limits.telegram_max_mb` (default 20 MB) cannot be downloaded by a bot. Send a link instead. |
| `/files` says menu expired | File-menu sessions live in the DB `pending` table with a sliding TTL (`files.session_ttl_seconds`, default 3600). Run `/files` again; old buttons are inert. |
| `/files` refuses a file | Files over `files.max_send_bytes` (default 49,000,000; Bot API send ceiling is 50 MB), still-downloading partials (`.aria2` sibling or `.part`/`.ytdl`/`.tmp`), and symlink targets outside `/srv/downloads` are refused by design. Fetch oversize files over SFTP instead. |
| `/files` upload fails or times out | Uploads use a size-scaled timeout (up to 1800 s) and one `retry_after` retry; check the journal (`file upload failed`) and uplink speed. Only one upload runs at a time; the Cancel button aborts it. |
| Inline picker appears | Inline mode is paused at startup (`supports_inline_queries=false`); restart `dlbot` and reopen the chat if a client cached the old bot settings. |
| Guest reply does nothing | Guest mode is invoked by mentioning `@downloader96bot`, not `@save`; the chat must be non-secret, the caller must be the owner, and `dlbot` must have restarted so guest mode and `guest_message` polling are active. |
| Bulk file queues fewer links than expected | The summary counts skipped duplicates, ambiguous links and large playlists; per-link prompts are suppressed in bulk mode. Caps: `limits.bulk_max_urls`, `limits.bulk_file_max_kb`. |
| Cookie bundle rejected / cookie-jar job fails | Check the bundle was encrypted for the LXC jar public key and sent in the owner private chat. On the server: `runuser -u dl -- env COOKIE_JAR_HOME=/var/lib/dlbot/cookie-jar COOKIE_JAR_IDENTITY_FILE=/etc/dlbot/cookie-jar/identity.txt cookie-jar list`; a cookie-jar profile fails closed if its site/profile has not been imported. A cookie selection must resolve to exactly one jar entry and materialize without all cookies expired; ambiguous or expired selectors are rejected before queueing. Scoped pins are stored in bot DB meta `cookie_pins`; `/cookie pins` lists them and `/cookie unpin <host|all>` clears them. Queued job messages and `/status <id>` detail report the cookie used and its selection source. |
| Same video queued twice | Duplicate keys are canonicalized (`www`/bare hosts and YouTube `watch`/`shorts`/`youtu.be` forms of one video share a key) and stored hashes are refreshed at startup; if two jobs still appear, check whether they are different videos/playlists or one was explicitly re-queued with **Download again**. |
| yt-dlp says outdated / 403 | `/update`, then retry; sites change often. |
| Docker fails to start in the LXC | Host needs `features: nesting=1,keyctl=1` and `/dev/net/tun` passthrough (section 4). |
| Lost router access to `vmbr6` | Rollback material: `~/backups/openwrt-vm100-pre-vmbr6-20261202.tar.gz` (router) and `/root/vm100-pre-vmbr6-20261202.conf` (Proxmox host). |

## 10. Known Follow-Ups

- Hub is **enabled** (2026-12-02). Optional hardening: restrict the nginx vhost so `10.60.60.10` can only reach `/webhook/notify`. Test any time with a signed event; confirm delivery in n8n's execution record, not the HTTP status.
- Replace the 16 GB downloads volume with the future HDD bind mount (Terraform `mount_point` + same `/srv/downloads` path).
- Add a `.lab` DNS record for the container if you want a name instead of the IP.
- **`terraform apply` in `iac/terraform/proxmox/`:** the `startup` drift is fixed in code and `terraform plan` shows no resource changes (EXP-004 Issue 17). Still re-run `terraform plan` first and apply only on purpose.
- **Keep** the router forwarding `fwd_bots_lan` (decision 2026-12-02: two removal attempts broke the container's internet). Redesign egress before trying again; see README §3 warning.
- The `bots` zone is in the router IaC (`iac/firewall_bots.py`). Read-only drift check: `iac/bots-fw-check.sh` (exit 0 = converged, 3 = firewall drift). Apply: `pyinfra iac/inventory.py iac/tasks/router_vm_openwrt.py --limit openwrt_vm` (dry run with `--dry`). Tests: `python -m pytest -q iac/tests`. Rollback tarball from the original wiring: `~/backups/openwrt-vm100-pre-vmbr6-20261202.tar.gz`.
- Re-run the isolation probe after any router firewall change: from the container, a TCP connect to `192.168.1.2:22`, `192.168.1.135:80`, `10.10.10.10:443` and `10.70.70.10:5432` must all fail; only `192.168.1.135:53` may succeed.
