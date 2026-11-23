# 📥 Project 16: Telegram Media & Content Downloader Bot

> **Project ID:** `16-telegram-downloader-bot`  
> **Associated Bot:** `@downloader96bot` (ID: `8894570093`)  
> **Target Subnet:** Management Bots Zone (`vmbr6`, `10.60.60.0/24`) / Unsafe Downloads Tier (`vmbr4`)  
> **Execution Mode:** Outbound HTTPS Long-Polling (`getUpdates`)  
> **Status:** 🟡 Under Active Development / Architecture Blueprint  

---

## 🎯 1. Overview & Objectives

**Telegram Downloader Bot** (`@downloader96bot`) provides authenticated, remote-controlled media and file downloading directly from Telegram into the homelab storage environment.

### Core Objectives:
1. **Remote Job Dispatch:** Submit download links (video streams, direct archives, audio, torrent magnets) remotely via chat without opening web consoles or SSH sessions.
2. **Decoupled Download Processing:** Download engines (e.g., `yt-dlp`, `aria2`, `qBittorrent`) execute tasks locally on dedicated compute storage, reporting progress and completion notifications back to the user via Telegram.
3. **Storage Tier Integration:** Downloaded media lands on designated storage pools (e.g., `/mnt/storage/downloads` or local staging) with appropriate permission isolation.

---

## 🏗️ 2. Architectural Placement & Network Isolation

Following [ADR-001](../../knowledge/architecture-decisions.md#adr-001-master-topology-refinement-and-ingress-egress-realignment) and the lab's network zoning model:

```
[ Telegram Cloud ]
       │
       ▼ (Outbound HTTPS Long-Polling: getUpdates)
┌────────────────────────────────────────────────────────┐
│  Proxmox LXC / Host Daemon: Downloader Bot             │
│  - Network Zone: vmbr6 (Management Bots, 10.60.60.0/24)│
│  - No Inbound Ports Exposed (Outbound HTTPS only)      │
└──────────────────────────┬─────────────────────────────┘
                           │
                           ▼ (Local Mount / Staging)
┌────────────────────────────────────────────────────────┐
│  Dedicated Storage Tier: /mnt/storage/downloads        │
│  - Isolated from internal trusted zones                │
│  - Accessible to indexers / media pipeline             │
└────────────────────────────────────────────────────────┘
```

### Key Architectural Guidelines:
* **Zero Ingress Overhead:** The bot operates via continuous long-polling against `api.telegram.org`. No reverse proxies, public ports, or Cloudflare tunnels are required.
* **Storage Quarantine:** Downloads must stay confined to designated download staging directories to prevent untrusted downloaded binaries from interfering with sensitive system partitions.
* **Resource Guardrails:** Hard caps on concurrent downloads and memory allocations to preserve hypervisor stability.

---

## 🔐 3. Security, Access & Bot Hygiene

* **Strict Numeric ID Allowlist:** Only authorized Telegram user IDs (`TELEGRAM_ADMIN_CHAT_ID`) are permitted to enqueue downloads or interact with the bot. Unauthorized users receive an automatic drop or refusal.
* **Secret Hygiene:** API tokens (`TELEGRAM_BOT_TOKEN_DOWNLOADER`) reside strictly within gitignored `.env` variables and runtime credentials vaults.
* **Command Validation:** Strict URI schema verification to prevent command injection, arbitrary local path traversal, or unvetted URL fetching.

---

## 📋 4. Roadmap & Integration

- [x] Bot account provisioned via `@BotFather`: `@downloader96bot` (ID: `8894570093`).
- [ ] Integration spec & command format definition.
- [ ] Deployment target finalization (LXC in `vmbr6` vs. workstation background worker).
- [ ] Central Alerting Hub integration with [Project 09: Centralized Telegram Bot Hub](../09-telegram-bot-hub/README.md).
