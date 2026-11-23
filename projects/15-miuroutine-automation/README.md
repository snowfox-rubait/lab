# 📅 Project 15: MIU Routine Monitor & Edge Assistant

> **Project ID:** `15-miuroutine-automation`  
> **Source Repository:** [snowfox-rubait/MIUroutine](https://github.com/snowfox-rubait/MIUroutine) *(GitHub Remote)*  
> **Target Subdomain:** `routine.snowfox.live`  
> **Architecture Model:** Hybrid Serverless Edge (GitHub Actions + Cloudflare Worker + Telegram Bot)  
> **Associated Bot:** `@miuroutinebot` (ID: `9131553264`)  
> **Status:** 🟢 Live & Production Verified  

---

## 🎯 1. Overview & Purpose

**MIU Routine Monitor** is an automated university class routine change detector, announcement broadcaster, and interactive Telegram assistant designed for Manarat International University (MIU) CSE Batch 71.

It continuously monitors the official university Google Sheets timetable, parses merged-cell schedules, detects room or time changes via content-based SHA-256 diffing, broadcasts formatted announcements to student groups, and provides sub-50ms ephemeral interactive schedule queries via Telegram.

---

## 🏗️ 2. Hybrid Edge Architecture

Rather than requiring a 24/7 dedicated local server or consuming hypervisor resources, this project operates entirely on a zero-overhead serverless model:

```
┌────────────────────────────────┐         ┌────────────────────────────────┐
│  Google Sheets University Grid │         │  Telegram Group & Private DMs  │
└───────────────┬────────────────┘         └───────────────▲────────────────┘
                │ (every 3h cron)                          │
                ▼                                          │ (broadcast updates)
┌────────────────────────────────┐                         │
│ GitHub Actions (Python Runner) ├─────────────────────────┤
│  • openpyxl .xlsx parsing      │                         │ (24h admin status)
│  • Content SHA-256 diffing     │                         │
│  • Commits state/batch71.json  │                         ▼
└───────────────┬────────────────┘              ┌──────────────────────┐
                │                               │ Admin Personal Chat  │
                ▼ (raw JSON)                    └──────────────────────┘
┌────────────────────────────────┐                         ▲
│ Cloudflare Worker (Edge API)   ├─────────────────────────┘
│  • Sub-50ms Telegram Webhook   │  (Private popup alerts & DMs)
│  • Inline button modals        │
│  • Zero-clutter group commands │
└────────────────────────────────┘
```

### Architectural Roles:
1. **GitHub Actions (Scheduled Backend Runner):**
   - Scheduled on a 3-hour cron.
   - Downloads and parses heavy `.xlsx` spreadsheets using `openpyxl`.
   - Resolves teacher legends, merged periods, and dynamic room assignments.
   - Performs smart content SHA-256 hashing to ignore irrelevant metadata timestamp changes.
   - Broadcasts change notifications to registered Telegram chats and commits updated state (`state/batch71.json`) back to the repository.
2. **Cloudflare Worker (24/7 Interactive Edge Webhook):**
   - Handles incoming Telegram webhooks at `https://routine.snowfox.live/webhook`.
   - Serves sub-50ms interactive button responses (`[Today's Classes]`, `[Tomorrow's Classes]`, `[Full Week]`).
   - Uses Telegram's `show_alert: true` callback queries to display ephemeral modal popups to individual users without cluttering group chat histories.
3. **Cloudflare & DNS Layer:**
   - Managed declaratively via Terraform in [~/.cloudflare-terraform/miuroutine.tf](file:///home/test/.cloudflare-terraform/miuroutine.tf).

---

## 🔐 3. Security, Access & Credentials

- **Bot Account:** `@miuroutinebot` (ID: `9131553264`)
- **Webhook Endpoint:** `https://routine.snowfox.live/webhook`
- **Secrets Management:**
  - Token and admin chat IDs are stored in repository secrets and environment variables (`TELEGRAM_BOT_TOKEN_MIUROUTINE`, `TELEGRAM_ADMIN_CHAT_ID`).
  - No secret values are hardcoded in source files.
- **Group Privacy:** Privacy mode enabled; bot responds only to commands and callback queries.

---

## 🔗 4. Inter-Service & Lab Relations

- **Central Bot Registry:** Tracked in [Project 09: Centralized Telegram Bot Hub](../09-telegram-bot-hub/README.md).
- **Edge Routing & IaC:** Cloudflare routing defined in [~/.cloudflare-terraform/miuroutine.tf](file:///home/test/.cloudflare-terraform/miuroutine.tf).
- **Upstream Codebase:** Full source code, tests, and configuration maintained at [snowfox-rubait/MIUroutine](https://github.com/snowfox-rubait/MIUroutine).
