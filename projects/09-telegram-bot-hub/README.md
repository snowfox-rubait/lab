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
| **downloader** | [@downloader96bot](https://t.me/downloader96bot) | `8894570093` | Proxmox Host / LXC Container | `vmbr6` (`10.60.60.0/24`) or Workstation | Outbound HTTPS Long-Polling (`getUpdates`) | Remote media/file download dispatch into local storage pipeline ([Project 16](../16-telegram-downloader-bot/README.md)). |
| **OpenWrt Remote Bot** | *Provisioned per spec* | *TBD* | TP-Link Archer C6 v3 / n8n Bridge | `vmbr0` / Local LAN | Outbound HTTPS Long-Polling (`getUpdates`) | Out-of-home router network management, Wi-Fi allowlist join requests ([Project 06](../06-openwrt-telegram-bot/README.md)). |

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
- [ ] **Phase 2: Alert Dispatch Webhook:** Create standardized HTTP REST webhook (`POST /api/notify`) in n8n for lightweight curl notifications from any homelab script.
- [ ] **Phase 3: Interactive Command Callbacks:** Implement Telegram interactive callback handlers for homelab state queries (`/pve status`, `/pihole stats`, `/breach status`).
- [ ] **Phase 4: Multi-Channel Escalation:** Add fallback alerting channels (e.g., Pushover or Gotify) in case Telegram API is unreachable or rate-limited.
