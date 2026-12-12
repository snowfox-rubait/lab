# 🤖 Project 09: Centralized Telegram Bot & Alerting Hub

> **Project ID:** `09-telegram-bot-hub`  
> **Target Subnet:** Management Bots Zone (`vmbr6`, `10.60.60.0/24`) or Safe Internal Zone (`vmbr1`, `10.10.10.0/24`)  
> **Status:** 🟡 Active Blueprint & Central Bot Registry  
> **Core Purpose:** The central interactive notification, operations, and alerting clearinghouse for all homelab services, hypervisors, network appliances, and automation pipelines.

---

## 🎯 1. Overview & Objectives

While **Project 06** (`06-openwrt-telegram-bot`) is dedicated specifically to out-of-home router controls (Wi-Fi, port toggling, guest networks, wan-mode), **Project 09** acts as the umbrella **Homelab Bot Hub & Dispatcher** for all homelab bots and notification channels:

1. **Centralized Bot Registry:** Maintain complete visibility and governance over all homelab Telegram bots, their tokens, execution zones, and security perimeters.
2. **Centralized Incident Dispatch:** Authoritative dispatching of high-priority homelab alerts (server outages, disk failures, security breaches).
3. **Interactive Remediations:** Rich inline buttons (e.g. `[Acknowledge]`, `[Open Password Reset]`, `[Restart Container]`, `[Extend Guest Wi-Fi]`).
4. **Multi-Service Alert Aggregation:**
   - **n8n Automation (Project 08):** Vaultwarden breach alerts, automated report summaries.
   - **Proxmox VE (Project 00):** Backup completion, smartd disk degradation, snapshot alerts.
   - **Pi-hole (Project 07):** Sudden DNS query spikes, high adblock rate anomalies.
   - **Gitea / CI:** Commit webhooks, backup job logs.
   - **Workstation Security (Project 10):** EDR alerts and system state notifications.
5. **Security Isolation:** Strict sender authorization using Telegram `ChatID` whitelisting to prevent unauthorized access.

---

## 📋 2. Master Telegram Bot Roster & Network Zoning Matrix

All active bots across the homelab infrastructure and their execution environments are tracked below:

| Bot Name | Username | Bot ID | Host / Execution Environment | Network Zone | Connection Mode | Core Responsibility / Linked Project |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **archNotificationBot** | [@archnotificationbot](https://t.me/archnotificationbot) | `8961407885` | Workstation (`rubait` / HP EliteDesk) | `vmbr0` (Home LAN / Workstation) | Outbound HTTPS REST | Workstation OS events, pacman updates, backup & EDR alert dispatch ([Project 10](../10-workstation-av-edr-stack/README.md)). |
| **miuroutinebot** | [@miuroutinebot](https://t.me/miuroutinebot) | `9131553264` | Cloudflare Edge Worker + GitHub Actions | Serverless Edge (`routine.snowfox.live`) | Webhook (`https://routine.snowfox.live/webhook`) | MIU class routine monitor, timetable diffing & ephemeral schedule lookups ([Project 15](../15-miuroutine-automation/README.md)). |
| **SMS Forwarder** | [@sms_forwarder_69_bot](https://t.me/sms_forwarder_69_bot) | `8947700347` | Mobile Node (Realme P1 5G) | Cellular / Mobile Client | Outbound HTTPS REST | MacroDroid regex-filtered SMS/2FA dispatch from mobile device to private admin chat. |
| **downloader** | [@downloader96bot](https://t.me/downloader96bot) | `8894570093` | Debian 13 unprivileged LXC 255 (`downloader-bot`) | `vmbr6` (`10.60.60.0/24`, `10.60.60.10`) | Outbound HTTPS Long-Polling (`getUpdates`) | 🟢 Deployed. Remote media/file download dispatch into local storage pipeline ([Project 16](../16-telegram-downloader-bot/README.md)). |
| **OpenWrt Remote Bot** | *Provisioned per spec* | *TBD* | TP-Link Archer C6 v3 / n8n Bridge | `vmbr0` / Local LAN | Outbound HTTPS Long-Polling (`getUpdates`) | Out-of-home router network management, Wi-Fi allowlist join requests ([Project 06](../06-openwrt-telegram-bot/README.md)). |

### 📡 Downloader Bot Alert Contract

The downloader bot ([Project 16](../16-telegram-downloader-bot/README.md)) already implements the **sender** half of the hub. When `[hub] webhook_url` is set in its config it POSTs one JSON event per incident. **This is the contract the Phase 2 receiver must accept:**

```
POST <webhook_url>
Content-Type: application/json
X-Signature: sha256=<hex HMAC-SHA256 of the raw request body, key = DLBOT_HUB_HMAC>

{"source":"downloader-bot","kind":"failed|quarantined|disk-low|vpn-down","text":"<redacted, <=500 chars>","ts":1764678000,
 "job":{"id":12,"adapter":"aria2","target":"host/path (secrets stripped)","state":"failed"}}     // "job" only when relevant
```

| `kind` | Sent when |
| :--- | :--- |
| `failed` | a job ends `failed` (retries exhausted, stalled, disk floor, timeout) |
| `quarantined` | the post-download scan moved a job to `/srv/downloads/.quarantine/` |
| `disk-low` | a job is held for lack of space or stopped at the hard floor |
| `vpn-down` | the gluetun tunnel went down (torrents are held, nothing can leak) |

**Network prerequisite:** the downloader lives in the default-deny `bots` zone (`vmbr6`). Delivery needs a dedicated router pinhole `bots → 10.10.10.10:443` (`nginx-safe`). **Created and verified 2026-12-02** as `Allow-Bots-To-Nginx-Safe-HTTPS` (see ADR-010 addendum). See [Project 16 §10](../16-telegram-downloader-bot/README.md#-10-bot-hub-integration).

**Receiver requirements (Phase 2):** verify `X-Signature` against the raw body with a constant-time compare and reject mismatches, drop events older than ~5 minutes (`ts`) to limit replay, and forward `text` to the admin chat with an inline *Open /status* style button. Never log the secret. The secret is generated per bot by `install.sh` and lives only in the bot's `/etc/dlbot/secrets.env` and the receiver's credential store.

### 🛠️ Phase 2 Receiver Workflow (Downloader Alerts)

- **File:** [`workflows/downloader-notify.workflow.json`](workflows/downloader-notify.workflow.json). In n8n: "Hub: Downloader Bot Alerts (signed webhook)", fixed ID `dlbotNotify00001` (re-importing overwrites it).
- **Endpoint:** `POST https://n8n.snowfox.live/webhook/notify` (production URL; the workflow must be **active**).
- **Flow:** Webhook (`rawBody` on, responds via node) → *Extract Raw Body* → Crypto **HMAC-SHA256** → *Verify Signature & Event* (constant-time compare, ≤ 8 KiB, `source = downloader-bot`, `kind` allowlist, `ts` within ±300 s) → IF verified → *Format Message* (control characters stripped, plain text) → Telegram `sendMessage` with an "Open downloader bot" URL button → `200 {"ok":true}`. Any failed check → `401 {"ok":false}` with no detail and nothing sent.
- **Placeholders in the repo file (never commit real values):** `__HUB_HMAC__` (HMAC secret) and `__ADMIN_CHAT_ID__` (numeric admin chat ID). The Telegram credential ("Hub Alert Bot") is created in the n8n UI; credentials are not part of the export.
- **Known deviation:** the HMAC secret lives in the Crypto node's parameter, i.e. **plaintext in the workflow row in `n8n_db`**, because the Crypto node cannot read credentials and Code nodes cannot use `crypto`/`$env` in n8n 2.x (details in [common-troubles](../../knowledge/common-troubles.md)). It is never in Git.
- **Install / re-import procedure** (secret injected on the host, never printed, then shredded):
  1. Copy the template to `/dev/shm` on the Proxmox host (`umask 077`) and substitute `__HUB_HMAC__` with the value of `DLBOT_HUB_HMAC` read from LXC 255's `/etc/dlbot/secrets.env`.
  2. `pct push 240 <file> /tmp/notify.json --perms 0600`, then `pct exec 240 -- chown n8n:n8n /tmp/notify.json`.
  3. Import as in `common-troubles.md` (user `n8n`, `n8n.env` loaded, heap cap, `timeout 150`).
  4. In the editor: set the Telegram credential and `chatId` on *Send to Admin Chat*, then **activate**. `shred -u` all temporary copies.
- **Verifying it:** send a correctly signed event (HMAC-SHA256 of the exact body, header `X-Signature: sha256=<hex>`) and a forged one; expect 200 and 401. Because the Telegram node continues on error, **confirm delivery from the execution record** (`message_id`), not from the HTTP status.
- **Never** add a Telegram Trigger node or call `setWebhook`/`getUpdates` with the downloader bot's token; `dlbot` long-polls it.
- **Rotating the secret:** change `DLBOT_HUB_HMAC` in `secrets.env` **and** the Crypto node, then restart `dlbot`.

### 📡 Homelab Alert Receiver & Dispatchers (Phase 6, 2026-12-12)

- **Receiver:** [`workflows/homelab-notify.workflow.json`](workflows/homelab-notify.workflow.json), "Hub: Homelab Alerts (signed webhook)", ID `homelabNotify001`, `POST https://n8n.snowfox.live/webhook/homelab-notify`. Same contract shape as the downloader receiver: `X-Signature: sha256=<HMAC-SHA256 of raw body>`, body `{"source":"proxmox|wan|pihole|hibp","kind":"<allowlisted>","text":"...","ts":<epoch>}`, ±300 s freshness, 401 with no detail on any failed check, plain-text Telegram delivery via the "Hub Alert Bot" credential, which holds @archnotificationbot's token since 2026-12-12 (before that it incorrectly reused @downloader96bot's token, so alerts landed in the Downloader chat; verified by getMe bot ID 8961407885 and a labelled TEST alert after the swap). Placeholders in repo: `__HOMELAB_HMAC__`, `__ADMIN_CHAT_ID__`, `__TELEGRAM_CRED_ID__` (injected on-host at import, never committed; same plaintext-in-workflow-row deviation as Phase 2).
- **Secret:** generated on the Proxmox host, lives only in `/etc/homelab-alert.env` (0600 root) and the workflow Crypto nodes. Rotate by changing both and restarting n8n.
- **Dispatchers:** Proxmox host cron `homelab-alert-check.sh` (Project 00 scripts, every 15 min, deduped state in `/var/lib/homelab-alert/`, delivery recorded only on HTTP 200); n8n [`workflows/wan-pihole-dispatcher.workflow.json`](workflows/wan-pihole-dispatcher.workflow.json) (ID `wanPiholeDisp001`, every 5 min, WAN status + Pi-hole DNS check + Pi-hole statistics via `/usr/local/bin/pihole-stats` sidecar, alert on transition to bad, recovery notice, 6 h reminder while bad; receiver kinds `pihole-stats-error` and `pihole-blocking-off` added 2026-12-12, forged events re-verified 401 and labelled TEST stats alert delivered; stats API auth currently 401 pending the correct Pi-hole app password in `/etc/n8n/pihole.env`); Project 08 HIBP watchdog (`breach-found`).
- **Verified 2026-12-12:** existing workflows exported to `/root/workflows-backup-20261212.json` on the host before changes; forged events → 401 on both receivers; labelled TEST alerts delivered (execution records `success`); dispatcher scheduled executions succeed with no alert while healthy. A natural alert is still unobserved — do not fake one.
- **False guest-down incident, fixed 2026-12-13:** the Proxmox dispatcher reported all critical guests down (Telegram 03:30, 6 h dedupe cycle from setup) while every guest was running. Root cause: neither the script nor `/etc/cron.d/homelab-alert-check` set `PATH`, cron's default `PATH=/usr/bin:/bin` excludes `/usr/sbin`, so `qm`/`pct` (and `pvesm`/`smartctl`, silently disabling the storage/SMART checks) were "command not found", stderr was suppressed, and any non-"running" result was reported as guest-down. Fix deployed on host and in Project 00 script: explicit `PATH` at the top of the script, guest check distinguishes confirmed not-running (`status: stopped/paused/...`) from check failure (reported separately as "Guest status CHECK FAILED", same `guest-down` kind for the receiver allowlist, separate dedupe key), dedupe state cleared. Verified: stub tests (running/stopped/error/missing-command), full script run under a cron-like environment (`env -i PATH=/usr/bin:/bin`) exits 0 and sends no alert with all guests running; old script kept on host as `homelab-alert-check.sh.bak-20261213`. Lesson: test cron scripts under cron's environment, not an interactive shell's.

### 🌐 Network Zoning Principles for Bots:
* **Server-Hosted Bots (`vmbr6` - `10.60.60.0/24`):** Local daemons running on Proxmox (like the downloader bot or central dispatcher) reside in the isolated **Management Bots Zone**. Default firewall policy drops all traffic toward internal safe zones, allowing only outbound HTTPS NAT egress and audited firewall pinholes.
* **Workstation-Originated Alerts (`vmbr0`):** The Arch notification bot runs directly on the user's primary workstation OS (`rubait`). It triggers outbound curl/API calls upon specific desktop or package events; it does not require a separate Proxmox container.
* **Mobile Client Bots:** MacroDroid operates as the brain directly on Android, using custom regex rules to forward specific SMS messages out to Telegram without touching the homelab network.
* **Serverless Edge Bots:** Bots hosted on Cloudflare Workers operate completely off-premise at the Cloudflare Edge with zero local footprint or hypervisor overhead.

---

## 🏗️ 3. Architectural Relationship with Other Projects

```
                      ┌──────────────────────────────────────┐
                      │            Telegram Cloud            │
                      └──────────────────┬───────────────────┘
                                         │
                                         ▼ (Encrypted Bot API)
                      ┌──────────────────────────────────────┐
                      │ Project 09: Telegram Bot Hub         │
                      │ Dispatcher, Router & Auth Layer      │
                      └──────────────────▲───────────────────┘
                                         │
        ┌───────────────────┬─────────────┴───────┬───────────────────┬───────────────────┐
        │                   │                     │                   │                   │
 ┌──────┴──────────┐ ┌──────┴──────────┐   ┌──────┴──────────┐ ┌──────┴──────────┐ ┌──────┴──────────┐
 │ Project 08: n8n │ │ Project 00: PVE │   │ Project 07:     │ │ Project 03:     │ │ Project 10:     │
 │ Breach Watchdog │ │ Hypervisor Host │   │ Pi-hole DNS     │ │ Vaultwarden     │ │ Arch Workstation│
 │ & Automations   │ │ Backups / SMART │   │ Spikes / Drops  │ │ Security Audit  │ │ EDR / Updates   │
 └─────────────────┘ └─────────────────┘   └─────────────────┘ └─────────────────┘ └─────────────────┘
```

---

## 🔔 4. Breach Alert Message Specification (n8n & Vaultwarden Integration)

When a breach is detected by Project 08, Project 09 formats and dispatches the incident notification card:

```markdown
🚨 *SECURITY ALERT: Compromised Credential Detected!*

*Affected Service:* GitHub
*Username / Email:* test@snowfox.live
*Breach Source:* Known Data Breach (Have I Been Pwned)
*Times Seen in Breaches:* 4 times
*Action Taken:* 
- ✅ Generated new high-entropy passphrase in Vaultwarden.
- 🔒 Prior password saved to historical revisions.

⚠️ *Immediate Action Required:*
1. Log in to the service using your old password (stored in history).
2. Update the service to use the newly generated password.
3. Review and cycle any active Passkeys, WebAuthn keys, or 2FA TOTP seeds.

[🔗 Open Change Password Page](https://github.com/.well-known/change-password)
[🛡️ View Item in Vaultwarden](https://vault.snowfox.live/#/vault?itemId=...)
```

---

## 📋 5. Roadmap & Future Capabilities

- [x] **Phase 1: Bot Token & Chat Registry:** Bot accounts inventoried, tokens isolated into gitignored `.env`, and network execution zones categorized.
- [x] **Phase 2: Alert Dispatch Webhook:** Create standardized HTTP REST webhook (`POST /api/notify`) in n8n for lightweight curl notifications from any homelab script. *(The downloader bot's HMAC-signed sender is already live; see [Downloader Bot Alert Contract](#-downloader-bot-alert-contract). Only the n8n receiver is missing.)* **Receiver built and verified 2026-12-02** (see [Phase 2 Receiver Workflow](#-phase-2-receiver-workflow-downloader-alerts)); the downloader bot's `webhook_url` was enabled the same day and a real-sender test event was delivered.
- [ ] **Phase 3: Interactive Command Callbacks:** Implement Telegram interactive callback handlers for homelab state queries (`/pve status`, `/pihole stats`, `/breach status`).
- [ ] **Phase 4: Multi-Channel Escalation:** Add fallback alerting channels (e.g., Pushover or Gotify) in case Telegram API is unreachable or rate-limited.



