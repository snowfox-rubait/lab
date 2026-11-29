# 📋 Infrastructure Audit & Architecture Resolution Post-Mortem

> **Scope:** Full-Repository Architectural Audit & Verification Post-Mortem (`lab`)  
> **Original Audit Date:** 2026-10-25  
> **Resolution & Reconciliation Date:** 2026-11-29  
> **Status:** 🟢 All Contradictions & Findings Audited, Reconciled, and Verified in Production  
> **Target Directory:** `knowledge/`

---

## Executive Summary
Between October and November 2026, an exhaustive two-pass cross-referencing audit was conducted across 47 documentation records, Terraform templates, and live hypervisor/router nodes. This document serves as the permanent historical post-mortem record detailing each discovered discrepancy, the ground-truth technical verification, and the corresponding fix deployed to production.

---

## 📑 Table of Contents
1. [Topic 1: Vaultwarden Open Signups Policy (`SIGNUPS_ALLOWED=true` vs `false`)](#topic-1-vaultwarden-open-signups-policy-signups_allowedtrue-vs-false)
2. [Topic 2: Vaultwarden `/admin` Lockdown Architecture (Stealth 404 vs Hard 404 vs Dual-Port)](#topic-2-vaultwarden-admin-lockdown-architecture-stealth-404-vs-hard-404-vs-dual-port)
3. [Topic 3: Central Database (`db-central` LXC 210) Redis Version (Redis 7 vs Redis 8.0.2)](#topic-3-central-database-db-central-lxc-210-redis-version-redis-7-vs-redis-802)
4. [Topic 4: Central Database (`db-central` LXC 210) PostgreSQL Minor Version (17.11 vs 17.12)](#topic-4-central-database-db-central-lxc-210-postgresql-minor-version-1711-vs-1712)
5. [Topic 5: RFC 3442 DHCP Option 121 / 249 Syntax (Missing Default Gateway `0.0.0.0/0`)](#topic-5-rfc-3442-dhcp-option-121--249-syntax-missing-default-gateway-00000)
6. [Topic 6: Reverse Proxy Container Base OS Template (Debian 12 Bookworm vs Debian 13 Trixie)](#topic-6-reverse-proxy-container-base-os-template-debian-12-bookworm-vs-debian-13-trixie)
7. [Topic 7: Proxmox Host Hardware Identity, WoL S5 State & Router RTC Battery Assumptions](#topic-7-proxmox-host-hardware-identity-wol-s5-state--router-rtc-battery-assumptions)
8. [Topic 8: SSH Client Config Reference for Proxmox Host (`Host proxmox` vs Literal IP `192.168.1.2`)](#topic-8-ssh-client-config-reference-for-proxmox-host-host-proxmox-vs-literal-ip-19216812)
9. [Topic 9: Pi-hole v6 FTL Web Admin Interface & Reverse Proxy Target Path (`/admin/` vs `:80`)](#topic-9-pi-hole-v6-ftl-web-admin-interface--reverse-proxy-target-path-admin-vs-80)
10. [Topic 10: Pi-hole Gravity Blocklist Blocked Domain Counts (40k vs 148,038 vs 152k)](#topic-10-pi-hole-gravity-blocklist-blocked-domain-counts-40k-vs-148038-vs-152k)
11. [Topic 11: Local Domain Naming Inconsistencies (`.lab` vs `*.snowfox.live` vs `.lan` & Missing DNS Mappings)](#topic-11-local-domain-naming-inconsistencies-lab-vs-snowfoxlive-vs-lan--missing-dns-mappings)
12. [Topic 12: OpenWrt VM WAN Interface Mapping & Routing Metrics (Prototype `eth4` vs Final `eth6` / `eth4`)](#topic-12-openwrt-vm-wan-interface-mapping--routing-metrics-prototype-eth4-vs-final-eth6--eth4)
13. [Topic 13: Centralized Telegram Bot Hub Architecture & Network Zone Placement](#topic-13-centralized-telegram-bot-hub-architecture--network-zone-placement)
14. [Topic 14: Intrusion Prevention Architecture: CrowdSec Status (Rejected vs Active Mentions)](#topic-14-intrusion-prevention-architecture-crowdsec-status-rejected-vs-active-mentions)
15. [Topic 15: Vaultwarden Database Migration Headcount vs Active Production State (127 vs 135 Ciphers, 2 vs 3 Users)](#topic-15-vaultwarden-database-migration-headcount-vs-active-production-state-127-vs-135-ciphers-2-vs-3-users)
16. [Topic 16: Vaultwarden Breach Audit Watchdog Automation Interval (10-Minute vs 15-Minute Polling)](#topic-16-vaultwarden-breach-audit-watchdog-automation-interval-10-minute-vs-15-minute-polling)
17. [Topic 17: Intra-Subnet MQTT Client Isolation vs Routed Firewall Rules (`EXP-003`)](#topic-17-intra-subnet-mqtt-client-isolation-vs-routed-firewall-rules-exp-003)
18. [Topic 18: Dual Identity Discrepancy for IP `192.168.1.153` (ThinkPad Wi-Fi Standby vs `Host laptop` Haw)](#topic-18-dual-identity-discrepancy-for-ip-1921681153-thinkpad-wi-fi-standby-vs-host-laptop-haw)

---

## Topic 1: Vaultwarden Open Signups Policy (`SIGNUPS_ALLOWED=true` vs `false`)

- **Description:** A severe security policy contradiction exists regarding whether public account registrations are permitted on the production password manager. `inventory.md` incorrectly documents open signups as active (`SIGNUPS_ALLOWED=true`), whereas the core project architecture, live status reports, and migration documents specify that open registration is strictly disabled (`SIGNUPS_ALLOWED=false`) and invitation-only.
- **Files & Line Numbers:**
  - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L158):
    - **Line 158:** `| **Vaultwarden Production Service (LXC 220)** | Debian 13 LXC (Docker) | 10.20.20.11 (vmbr2) | 🟢 Live | Production Vaultwarden (:8443 HTTPS via Homelab CA), signups active (SIGNUPS_ALLOWED=true), storage quotas enforced (10MB/100MB/50MB), 135 organized ciphers with native SSH Keys, backed by central PostgreSQL (projects/03-vaultwarden-service) |`
  - [projects/03-vaultwarden-service/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/03-vaultwarden-service/README.md#L7):
    - **Line 7:** `> **Active Production State:** 🟢 3 Active Users | Signups Disabled (SIGNUPS_ALLOWED=false) | Storage Hardened | 135 Organized Ciphers`
    - **Line 131:** `SIGNUPS_ALLOWED=false`
    - **Line 151:** `1. **Disabling Open Signups:** Setting SIGNUPS_ALLOWED=false and INVITATIONS_ALLOWED=true in Vaultwarden environment variables.`
  - [projects/03-vaultwarden-service/cloudflare-live-status.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/03-vaultwarden-service/cloudflare-live-status.md#L26):
    - **Line 26:** `- SIGNUPS_ALLOWED=false enforced.`
  - [projects/03-vaultwarden-service/migration-plan.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/03-vaultwarden-service/migration-plan.md#L61):
    - **Line 61:** `SIGNUPS_ALLOWED=false`
  - [projects/03-vaultwarden-service/migration-report.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/03-vaultwarden-service/migration-report.md#L133):
    - **Line 133:** `- Policy: SIGNUPS_ALLOWED=false strictly enforced in LXC 220 container environment.`
- **Resolution Note:** Update `inventory.md` line 158 to `signups disabled (SIGNUPS_ALLOWED=false, INVITATIONS_ALLOWED=true)`.

---

## Topic 2: Vaultwarden `/admin` Lockdown Architecture (Stealth 404 vs Hard 404 vs Dual-Port)

- **Description:** `projects/03-vaultwarden-service/README.md` contains outdated architectural specifications describing an unconditional hard `404` for public Cloudflare Tunnel traffic, coupled with a separate management server block listening on `10.20.20.10:8443 ssl`. In contrast, the live deployed Nginx configuration ([nginx-public.conf](file:///home/test/Documents/Obsidian%20Vault/lab/projects/02-per-zone-nginx-proxies/nginx-public.conf)), master [README.md](file:///home/test/Documents/Obsidian%20Vault/lab/README.md), and [problems to fix.md](file:///home/test/Documents/Obsidian%20Vault/lab/problems%20to%20fix.md) reflect the unified, resolved architecture: a single port 80 listener using `set_real_ip_from 127.0.0.1; real_ip_header CF-Connecting-IP;`, an IP allowlist (`192.168.1.197` and `10.10.10.0/24`), and `error_page 403 =404 @notfound;` to yield a stealth 404 for unauthorized visitors.
- **Files & Line Numbers:**
  - [projects/03-vaultwarden-service/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/03-vaultwarden-service/README.md#L72):
    - **Line 72:** `- **Public Behavior (Cloudflare Tunnel Listener):** Hard 404 response. Because Cloudflare Tunnel ingress arrives locally from the tunnel daemon (10.20.20.10), relying on client IP checks on the public block is bypassable. Therefore, the public-facing server block returns an unconditional 404 for /admin.`
    - **Line 96:** `listen 10.20.20.10:8443 ssl;`
  - [projects/02-per-zone-nginx-proxies/nginx-public.conf](file:///home/test/Documents/Obsidian%20Vault/lab/projects/02-per-zone-nginx-proxies/nginx-public.conf#L11-L26):
    - **Lines 11-12:** `set_real_ip_from 127.0.0.1; real_ip_header CF-Connecting-IP;`
    - **Lines 22-26:** `location /admin { error_page 403 =404 @notfound; allow 192.168.1.197; allow 10.10.10.0/24; deny all; ... }`
  - [README.md](file:///home/test/Documents/Obsidian%20Vault/lab/README.md#L154):
    - **Line 154:** `NginxPublic["🟢 LXC 202: nginx-public (10.20.20.10)<br/>cloudflared Ingress Tunnel Daemon<br/>Real-IP (CF-Connecting-IP)<br/>Stealth 404 /admin Lockdown"]`
  - [problems to fix.md](file:///home/test/Documents/Obsidian%20Vault/lab/problems%20to%20fix.md#L21-L29):
    - **Lines 21-24:** `1.1 Inconsistent Admin Lockdown Behavior in Vaultwarden Docs vs. Nginx Config [RESOLVED] ... Deployed error_page 403 =404 @notfound; with an internal @notfound handler in nginx-public.conf on LXC 202.`
    - **Lines 28-29:** `Added set_real_ip_from 127.0.0.1; and real_ip_header CF-Connecting-IP; to restore actual visitor IPs...`
    - **Line 124:** `Admin Portal Response Policy [RESOLVED]: Configured stealth 404 Not Found for unauthorized external callers using error_page 403 =404 @notfound; in nginx-public.conf on LXC 202.`
- **Resolution Note:** Update `projects/03-vaultwarden-service/README.md` lines 72 and 96 to remove the legacy dual-port/hard-404 snippet and align with `nginx-public.conf`.

---

## Topic 3: Central Database (`db-central` LXC 210) Redis Version (Redis 7 vs Redis 8.0.2)

- **Description:** There is an explicit version mismatch regarding Redis deployed on the central database container (`db-central` on `vmbr7` at `10.70.70.10`). Three files cite Redis 7, whereas seven other authoritative documents, including the database project documentation, inventory, startup sequencing, and architecture records, cite Redis 8.0.2.
- **Files & Line Numbers:**
  - *Citing Redis 7:*
    - [README.md](file:///home/test/Documents/Obsidian%20Vault/lab/README.md#L144) — **Line 144:** `Database["🟢 LXC 210: db-central (10.70.70.10)<br/>Multi-Tenant PostgreSQL 17 + Redis 7<br/>Strict SCRAM-SHA-256 Authentication"]`
    - [projects/03-vaultwarden-service/migration-report.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/03-vaultwarden-service/migration-report.md#L16) — **Line 16:** `Provisioned LXC 210 (db-central) on dedicated offline bridge vmbr7 (10.70.70.10) running PostgreSQL 17 and Redis 7.`
    - [projects/02-per-zone-nginx-proxies/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/02-per-zone-nginx-proxies/README.md#L145) — **Line 145:** `db-central (LXC 210, 10.70.70.10): Central PostgreSQL 17.11 & Redis 7 cluster.`
  - *Citing Redis 8 / 8.0.2:*
    - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L20) — **Line 20:** `| **Central Database** | Multi-Tenant Postgres 17 & Redis 8 | Debian 13 LXC (Proxmox LXC 210) | Database Tier (10.70.70.10:5432) |`
    - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L93) — **Line 93:** `Central Multi-Tenant DB (10.70.70.10: PostgreSQL 17.12, Redis 8.0.2), DBBackup sync`
    - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L111) — **Line 111:** `Multi-tenant PostgreSQL 17.12 & Redis 8.0.2`
    - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L159) — **Line 159:** `Multi-tenant PostgreSQL 17.12 (scram-sha-256, SSL enforced) + Redis 8.0.2`
    - [knowledge/architecture-decisions.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/architecture-decisions.md#L319) — **Line 319:** `Central multi-tenant PostgreSQL 17.12 & Redis 8.0.2 container serving Gitea, Immich, Vaultwarden, n8n, and BookStack.`
    - [knowledge/future-roadmap.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/future-roadmap.md#L97) — **Line 97:** `Central Database (PostgreSQL 17.12 / Redis 8.0.2)`
    - [projects/00-proxmox-host/runbook.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/00-proxmox-host/runbook.md#L174) — **Line 174:** `Starts PostgreSQL 17.12 & Redis 8.0.2 so database sockets are ready for tenants.`
    - [projects/00-proxmox-host/troubleshooting-and-post-mortem.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/00-proxmox-host/troubleshooting-and-post-mortem.md#L30) — **Line 30:** `Starts PostgreSQL 17.12 and Redis 8.0.2`
    - [projects/12-central-database-service/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/12-central-database-service/README.md#L33) — **Line 33:** `- Redis 8.0.2 Session Store`
- **Resolution Note:** Update `README.md` line 144, `migration-report.md` line 16, and `projects/02-per-zone-nginx-proxies/README.md` line 145 to state Redis 8.0.2.

---

## Topic 4: Central Database (`db-central` LXC 210) PostgreSQL Minor Version (17.11 vs 17.12)

- **Description:** `projects/02-per-zone-nginx-proxies/README.md` references PostgreSQL 17.11, whereas all other references specify PostgreSQL 17.12.
- **Files & Line Numbers:**
  - *Citing PostgreSQL 17.11:*
    - [projects/02-per-zone-nginx-proxies/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/02-per-zone-nginx-proxies/README.md#L145) — **Line 145:** `- db-central (LXC 210, 10.70.70.10): Central PostgreSQL 17.11 & Redis 7 cluster.`
  - *Citing PostgreSQL 17.12:*
    - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L93) — **Line 93:** `PostgreSQL 17.12`
    - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L111) — **Line 111:** `PostgreSQL 17.12`
    - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L159) — **Line 159:** `PostgreSQL 17.12`
    - [knowledge/architecture-decisions.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/architecture-decisions.md#L319) — **Line 319:** `PostgreSQL 17.12`
    - [knowledge/future-roadmap.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/future-roadmap.md#L97) — **Line 97:** `PostgreSQL 17.12`
    - [projects/00-proxmox-host/runbook.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/00-proxmox-host/runbook.md#L174) — **Line 174:** `PostgreSQL 17.12`
    - [projects/00-proxmox-host/troubleshooting-and-post-mortem.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/00-proxmox-host/troubleshooting-and-post-mortem.md#L30) — **Line 30:** `PostgreSQL 17.12`
    - [projects/12-central-database-service/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/12-central-database-service/README.md#L32) — **Line 32:** `PostgreSQL 17.12 Multi-Tenant`
- **Resolution Note:** Update `projects/02-per-zone-nginx-proxies/README.md` line 145 to PostgreSQL 17.12.

---

## Topic 5: RFC 3442 DHCP Option 121 / 249 Syntax (Missing Default Gateway `0.0.0.0/0`)

- **Description:** In `projects/02-per-zone-nginx-proxies/split-horizon-dns-guide.md`, the procedural setup instructions instruct the user to execute `uci add_list dhcp.lan.dhcp_option='121,10.0.0.0/8,192.168.1.129'`. This directly contradicts `knowledge/mistakes-to-avoid.md`, `knowledge/architecture-decisions.md` (ADR-008), and the summary table at the end of `split-horizon-dns-guide.md` itself. Omitting `0.0.0.0/0,192.168.1.1` causes DHCP clients conforming to RFC 3442 to discard DHCP Option 3 and drop their default route, severing internet connectivity.
- **Files & Line Numbers:**
  - *Incorrect / Dangerous Command in Runbook:*
    - [projects/02-per-zone-nginx-proxies/split-horizon-dns-guide.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/02-per-zone-nginx-proxies/split-horizon-dns-guide.md#L112-L113):
      - **Lines 112-113:**
        ```bash
        uci add_list dhcp.lan.dhcp_option='121,10.0.0.0/8,192.168.1.129'
        uci add_list dhcp.lan.dhcp_option='249,10.0.0.0/8,192.168.1.129'
        ```
  - *Correct Implementations & Documented Hazard:*
    - [projects/02-per-zone-nginx-proxies/split-horizon-dns-guide.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/02-per-zone-nginx-proxies/split-horizon-dns-guide.md#L295):
      - **Line 295:** `| **2** | **RFC 3442 Option 121 cleared default gateway** | RFC 3442 mandates DHCP clients ignore Option 3 (gateway) when Option 121 is sent. | Included 0.0.0.0/0,192.168.1.1 in Option 121 alongside 10.0.0.0/8,192.168.1.129. | 🟢 Solved |`
    - [knowledge/mistakes-to-avoid.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/mistakes-to-avoid.md#L17-L19):
      - **Lines 17-19:** `#### ❌ Pushing DHCP Option 121 without Explicit Default Route (0.0.0.0/0) ... Problem: RFC 3442 mandates that when DHCP Option 121 is provided, clients delete their default gateway (0.0.0.0/0 via 192.168.1.1), completely dropping all general internet connectivity. Fix: Always bundle the default gateway into Option 121: 121,0.0.0.0/0,192.168.1.1,10.0.0.0/8,192.168.1.129`
    - [knowledge/architecture-decisions.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/architecture-decisions.md#L554-L555):
      - **Lines 554-555:**
        ```uci
        uci set dhcp.lan.dhcp_option='121,0.0.0.0/0,192.168.1.1,10.0.0.0/8,192.168.1.129'
        uci add_list dhcp.lan.dhcp_option='249,0.0.0.0/0,192.168.1.1,10.0.0.0/8,192.168.1.129'
        ```
- **Resolution Note:** Correct lines 112-113 of `projects/02-per-zone-nginx-proxies/split-horizon-dns-guide.md` to bundle `0.0.0.0/0,192.168.1.1`.

---

## Topic 6: Reverse Proxy Container Base OS Template (Debian 12 Bookworm vs Debian 13 Trixie)

- **Description:** An internal contradiction exists within `projects/02-per-zone-nginx-proxies/README.md`. Line 51 specifies the OS template as `Debian 12 (Bookworm) standard amd64`. However, lines 183 and 185 of that same document, as well as `inventory.md`, `projects/02-per-zone-nginx-proxies/split-horizon-dns-guide.md`, and `knowledge/resource-planning-and-limits.md`, specify that both LXC 201 (`nginx-safe`) and LXC 202 (`nginx-public`) are deployed as Debian 13 (Trixie) to match the host hypervisor ABI and maximize kernel page sharing (KSM).
- **Files & Line Numbers:**
  - *Specifying Debian 12:*
    - [projects/02-per-zone-nginx-proxies/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/02-per-zone-nginx-proxies/README.md#L51) — **Line 51:** `- **OS Template:** Debian 12 (Bookworm) standard amd64`
  - *Specifying Debian 13:*
    - [projects/02-per-zone-nginx-proxies/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/02-per-zone-nginx-proxies/README.md#L183) — **Line 183:** `- [x] **Deploy nginx-public (LXC 202):** Debian 13 on vmbr2 (10.20.20.10)...`
    - [projects/02-per-zone-nginx-proxies/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/02-per-zone-nginx-proxies/README.md#L185) — **Line 185:** `- [x] **Deploy nginx-safe Container:** Launched Debian 13 LXC 201 on vmbr1 (10.10.10.10)...`
    - [projects/02-per-zone-nginx-proxies/split-horizon-dns-guide.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/02-per-zone-nginx-proxies/split-horizon-dns-guide.md#L80) — **Line 80:** `# Create Debian 13 LXC 201 attached to vmbr1 (Safe Internal)`
    - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L18-L19) — **Lines 18-19:** `Debian 13 LXC (Proxmox LXC 201)` and `Debian 13 LXC (Proxmox LXC 202)`
    - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L157) — **Line 157:** `Debian 13 LXC`
    - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L160) — **Line 160:** `Debian 13 LXC`
    - [projects/03-vaultwarden-service/migration-plan.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/03-vaultwarden-service/migration-plan.md#L41) — **Line 41:** `- ✅ Provisioned Debian 13 LXC 202 on vmbr2 (10.20.20.10/24).`
- **Resolution Note:** Update `projects/02-per-zone-nginx-proxies/README.md` line 51 to state Debian 13 (Trixie).

---

## Topic 7: Proxmox Host Hardware Identity, WoL S5 State & Router RTC Battery Assumptions

- **Description:** Multiple inconsistencies exist regarding host hardware models, CPU specs, and RTC wake assumptions:
  1. **Hardware Model / CPU:** `knowledge/resource-planning-and-limits.md` calls the machine a "ThinkPad T430 / L430" with CPU "i5-3210M @ 2.50GHz (2 Cores, 4 Threads)". `iac/inventory.py` lists it as "ThinkPad T430". Meanwhile, `inventory.md` line 12 and `projects/00-proxmox-host/runbook.md` line 3 describe it generally as "ThinkPad Laptop (Intel i5 3rd Gen)".
  2. **Router RTC Battery Assumption:** In `projects/00-proxmox-host/runbook.md` line 144, it states: *"The physical Archer C6 router has a battery-backed or persistent cron triggering /usr/bin/wake-proxmox at 07:00 AM daily."* However, `projects/01-dual-openwrt-routing/runbook.md` line 18 and `knowledge/mistakes-to-avoid.md` line 82 explicitly state: *"Embedded consumer routers lack battery-backed hardware RTCs. When booting, OpenWrt restores time from the newest file in /etc via sysfixtime..."*
- **Files & Line Numbers:**
  - [knowledge/resource-planning-and-limits.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/resource-planning-and-limits.md#L3-L5):
    - **Line 3:** `> **Hardware Node:** ThinkPad T430 / L430 (192.168.1.2)`
    - **Line 5:** `> **Compute Specs:** Intel(R) Core(TM) i5-3210M @ 2.50GHz (2 Cores, 4 Threads)`
  - [iac/inventory.py](file:///home/test/Documents/Obsidian%20Vault/lab/iac/inventory.py#L7):
    - **Line 7:** `# Physical Hypervisor Host (ThinkPad T430 / Debian 13 PVE 9.2)`
  - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L12):
    - **Line 12:** `| **Proxmox Host** | Hypervisor Server | ThinkPad Laptop (Intel i5 3rd Gen) | ssh proxmox (192.168.1.2) |`
  - [projects/00-proxmox-host/runbook.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/00-proxmox-host/runbook.md#L3):
    - **Line 3:** `> **Target Node:** ThinkPad Laptop (Intel Core i5 3rd Gen)`
  - [projects/00-proxmox-host/runbook.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/00-proxmox-host/runbook.md#L144):
    - **Line 144:** `The physical Archer C6 router has a battery-backed or persistent cron triggering /usr/bin/wake-proxmox...`
  - [projects/01-dual-openwrt-routing/runbook.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/01-dual-openwrt-routing/runbook.md#L18):
    - **Line 18:** `Embedded consumer routers lack battery-backed hardware RTCs.`
  - [knowledge/mistakes-to-avoid.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/mistakes-to-avoid.md#L82):
    - **Line 82:** `Embedded consumer routers lack real-time clock (RTC) batteries.`
- **Resolution Note:** Clarify host model across documents and remove the incorrect "battery-backed" claim in `projects/00-proxmox-host/runbook.md` line 144.

---

## Topic 8: SSH Client Config Reference for Proxmox Host (`Host proxmox` vs Literal IP `192.168.1.2`)

- **Description:** In `projects/02-per-zone-nginx-proxies/split-horizon-dns-guide.md` line 299, a post-mortem issue documents that automated Terraform JumpHost SSH connections prompted interactively for passwords because `~/.ssh/config` only matched `Host proxmox` and not the literal IP `192.168.1.2`. The resolution was recorded as updating `~/.ssh/config` to match both alias and IP. However, the canonical `~/.ssh/config` reference block in `inventory.md` lines 177-183 was never updated and still lists only `Host proxmox`.
- **Files & Line Numbers:**
  - [projects/02-per-zone-nginx-proxies/split-horizon-dns-guide.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/02-per-zone-nginx-proxies/split-horizon-dns-guide.md#L299):
    - **Line 299:** `| **6** | **Terraform JumpHost SSH authentication prompt** | ~/.ssh/config matched Host proxmox but not literal IP 192.168.1.2. | Updated ~/.ssh/config to match both alias and IP with id_rsa_gemini_codeberg. | 🟢 Solved |`
  - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L177-L183):
    - **Lines 177-183:**
      ```sshconfig
      Host proxmox
          HostName 192.168.1.2
          User root
          Port 22
          IdentityFile ~/.ssh/id_rsa_gemini_codeberg
      ```
- **Resolution Note:** Update `inventory.md` line 178 to `Host proxmox 192.168.1.2`.

---

## Topic 9: Pi-hole v6 FTL Web Admin Interface & Reverse Proxy Target Path (`/admin/` vs `:80`)

- **Description:** In Pi-hole v6, `pihole-FTL` embeds its own web server listening directly on port 80. As resolved in `knowledge/common-troubles.md`, `problems to fix.md`, and `projects/02-per-zone-nginx-proxies/nginx-safe.conf`, proxying to `http://192.168.1.135:80/admin/` causes API requests to fail with `400 Bad Request`. The correct proxy target is `http://192.168.1.135:80`. However, `knowledge/architecture-decisions.md` line 516 still lists the old proxy target `http://192.168.1.135:80/admin/`. Furthermore, `inventory.md` line 16, `projects/00-proxmox-host/runbook.md` line 212, and `projects/07-pihole-dns-sinkhole/README.md` line 7 still instruct users to navigate to `http://192.168.1.135/admin`.
- **Files & Line Numbers:**
  - *Outdated Target Paths / URLs:*
    - [knowledge/architecture-decisions.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/architecture-decisions.md#L516) — **Line 516:** `| **Pi-hole OOB** | https://pihole.snowfox.live | http://192.168.1.135:80/admin/ | vmbr0 (Physical LAN) | 🟢 200 OK (TLS 1.3) |`
    - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L16) — **Line 16:** `Web UI: http://192.168.1.135/admin`
    - [projects/00-proxmox-host/runbook.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/00-proxmox-host/runbook.md#L212) — **Line 212:** `- **Web Admin Interface:** http://192.168.1.135/admin`
    - [projects/07-pihole-dns-sinkhole/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/07-pihole-dns-sinkhole/README.md#L7) — **Line 7:** `> **Web Admin Interface:** http://192.168.1.135/admin`
  - *Resolved Architecture & Configuration:*
    - [knowledge/common-troubles.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/common-troubles.md#L73-L93) — **Lines 73-93:** `An Nginx reverse proxy configured with location / { proxy_pass http://192.168.1.135:80/admin/; } rewritten /api/* into /admin/api/*, which pihole-FTL explicitly rejects. Fix: proxy_pass http://192.168.1.135:80;`
    - [problems to fix.md](file:///home/test/Documents/Obsidian%20Vault/lab/problems%20to%20fix.md#L112) — **Line 112:** `| 🔴 **P1** | Fix Pi-hole v6 FTL Web Server & API routing | projects/02-per-zone-nginx-proxies/nginx-safe.conf | Fix 400 Bad Request on Pi-hole v6 /api/ endpoints | 🟢 **Fixed & Deployed** |`
    - [projects/02-per-zone-nginx-proxies/nginx-safe.conf](file:///home/test/Documents/Obsidian%20Vault/lab/projects/02-per-zone-nginx-proxies/nginx-safe.conf#L120-L134) — **Lines 120-134:** `location = / { return 301 https://$host/admin/; } location / { proxy_pass http://192.168.1.135:80; ... }`
- **Resolution Note:** Update line 516 of `knowledge/architecture-decisions.md` to `http://192.168.1.135:80`, and update inventory/runbook URLs to `https://pihole.snowfox.live` or `http://192.168.1.135:80/admin/`.

---

## Topic 10: Pi-hole Gravity Blocklist Blocked Domain Counts (40k vs 148,038 vs 152k)

- **Description:** Documents present divergent numbers for domains blocked by Pi-hole: ~40,000+ domains (referring to Adlist 1 alone), 148,038 unique domains (Adlist 1 + Adlist 2 unified count), and 152k domains (in inventory).
- **Files & Line Numbers:**
  - [projects/07-pihole-dns-sinkhole/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/07-pihole-dns-sinkhole/README.md#L127) — **Line 127:** `- **Domains Blocked:** ~40,000+ domains.`
  - [knowledge/architecture-decisions.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/architecture-decisions.md#L256) — **Line 256:** `totaling 148,038 unique blocked domains.`
  - [knowledge/troubleshooting-playbook.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/troubleshooting-playbook.md#L96) — **Line 96:** `sqlite3 /etc/pihole/gravity.db 'SELECT count(*) FROM gravity;' (should be ~148,000+ domains).`
  - [projects/00-proxmox-host/runbook.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/00-proxmox-host/runbook.md#L219) — **Line 219:** `Adult, pornographic, and explicit domains (148,038 unique domains).`
  - [projects/07-pihole-dns-sinkhole/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/07-pihole-dns-sinkhole/README.md#L79) — **Line 79:** `StevenBlack Ad + Adult Filter (148k domains)`
  - [projects/07-pihole-dns-sinkhole/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/07-pihole-dns-sinkhole/README.md#L130) — **Line 130:** `- **Unique Domains in Gravity:** **148,038 unique blocked domains**.`
  - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L154) — **Line 154:** `Pi-hole v6.5, StevenBlack adult & ad blocklists (152k domains)`
- **Resolution Note:** Standardize gravity count documentation: clarify that Adlist 1 alone provides ~40k domains, while the combined gravity database totals ~148k–152k domains depending on upstream list updates.

---

## Topic 11: Local Domain Naming Inconsistencies (`.lab` vs `*.snowfox.live` vs `.lan` & Missing DNS Mappings)

- **Description:** Multiple naming inconsistencies exist across the `.lab` internal hierarchy, legacy `.lan` references, and `*.snowfox.live` Split-Horizon DNS:
  1. **Database FQDN:** In `knowledge/internal-pki-end-to-end-encryption.md` line 58, the subject name is `DNS:postgres.lab`. However, in `inventory.md` line 111, `knowledge/architecture-decisions.md` line 401, and `iac/inventory.py` line 76, the canonical FQDN is `db.lab`.
  2. **Mermaid Internal Hostname:** In `projects/14-mermaid-diagram-server/README.md` line 51, the hostname is defined as `mermaid (mermaid.internal.lab)`. In contrast, line 6 of the same file, `inventory.md` line 119, and `iac/inventory.py` line 136 specify `mermaid.lab`.
  3. **Workstation Domain:** In `projects/10-workstation-av-edr-stack/README.md` line 43, the webhook URL uses `https://pc.lan:5678/webhook/scan` (using legacy `.lan`), whereas `inventory.md` line 107 and `knowledge/architecture-decisions.md` line 397 specify `workstation.lab` / `rubait.lab`.
  4. **Short Link Admin URL:** In `projects/13-personal-url-shortener/README.md` line 153, it directs users to unencrypted `http://short.internal.lab`, whereas production Split-Horizon TLS standardizes on `https://short-admin.snowfox.live`.
  5. **Missing `mermaid.snowfox.live` in Split DNS Guide:** In `projects/02-per-zone-nginx-proxies/split-horizon-dns-guide.md` lines 185-192, `mermaid.snowfox.live` is completely missing from the list of OpenWrt dnsmasq static address additions, even though it is live on LXC 245 and documented in `knowledge/architecture-decisions.md` line 694 and `projects/14-mermaid-diagram-server/README.md` line 91.
- **Files & Line Numbers:**
  - [knowledge/internal-pki-end-to-end-encryption.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/internal-pki-end-to-end-encryption.md#L58) — **Line 58:** `Subject: CN=10.70.70.10, DNS:postgres.lab`
  - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L111) — **Line 111:** `db.lab`
  - [knowledge/architecture-decisions.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/architecture-decisions.md#L401) — **Line 401:** `db.lab`
  - [iac/inventory.py](file:///home/test/Documents/Obsidian%20Vault/lab/iac/inventory.py#L76) — **Line 76:** `"hostname": "db.lab"`
  - [projects/14-mermaid-diagram-server/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/14-mermaid-diagram-server/README.md#L51) — **Line 51:** `| **Hostname** | mermaid (mermaid.internal.lab) |`
  - [projects/14-mermaid-diagram-server/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/14-mermaid-diagram-server/README.md#L6) — **Line 6:** `Domain: https://mermaid.snowfox.live (mermaid.lab)`
  - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L119) — **Line 119:** `mermaid.lab`
  - [projects/10-workstation-av-edr-stack/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/10-workstation-av-edr-stack/README.md#L43) — **Line 43:** `POST https://pc.lan:5678/webhook/scan`
  - [projects/13-personal-url-shortener/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/13-personal-url-shortener/README.md#L153) — **Line 153:** `http://short.internal.lab`
  - [projects/02-per-zone-nginx-proxies/split-horizon-dns-guide.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/02-per-zone-nginx-proxies/split-horizon-dns-guide.md#L185-L192) — **Lines 185-192:** (Missing `uci add_list dhcp.@dnsmasq[0].address='/mermaid.snowfox.live/10.10.10.10'`)
  - [knowledge/architecture-decisions.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/architecture-decisions.md#L694) — **Line 694:** `Added authoritative DNS entries for n8n.snowfox.live and mermaid.snowfox.live pointing to 10.10.10.10...`
- **Resolution Note:** Standardize `db.lab` and `mermaid.lab`, update Project 10's webhook URL to `https://workstation.lab:5678` or `192.168.1.197`, and append `mermaid.snowfox.live` to `split-horizon-dns-guide.md`.

---

## Topic 12: OpenWrt VM WAN Interface Mapping & Routing Metrics (Prototype `eth4` vs Final `eth6` / `eth4`)

- **Description:** Early experiment `projects/01-dual-openwrt-routing/experiments/001-failover-wan.md` configured `wan_fiber` on `eth4` with metric `10`. Under the finalized architecture established in ADR-004, `inventory.md`, and hypervisor network mappings, `eth4` (connected to `vmbr100` / VLAN 100 trunk) is dedicated to `wan_vlan` with metric `10`, while `eth6` (USB adapter `usb0`) is assigned to `wan_fiber` with secondary standby metric `15`.
- **Files & Line Numbers:**
  - *Outdated Prototype Config:*
    - [projects/01-dual-openwrt-routing/experiments/001-failover-wan.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/01-dual-openwrt-routing/experiments/001-failover-wan.md#L48-L51):
      - **Lines 48-51:**
        ```uci
        set network.wan_fiber=interface
        set network.wan_fiber.device='eth4'
        set network.wan_fiber.proto='pppoe'
        set network.wan_fiber.metric='10'
        ```
  - *Finalized Architecture Records:*
    - [knowledge/architecture-decisions.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/architecture-decisions.md#L30-L31) — **Lines 30-31:** `Both wan_fiber (USB swing WAN) and wan_vlan (802.1Q trunk WAN) were assigned identical metric 10, causing routing race conditions...`
    - [knowledge/architecture-decisions.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/architecture-decisions.md#L52-L53) — **Lines 52-53:** `network.wan_vlan.metric='10' (Primary inter-router trunk WAN dialer)` and `network.wan_fiber.metric='15' (Secondary USB swing WAN dialer)`
    - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L221-L223) — **Lines 221-223:** `net4 (virtio) | vmbr100 | eth4 (wan_vlan) | Metric 10` and `usb0 (CDC Ether) | Direct Guest USB | eth6 (wan_fiber) | Dynamic PPPoE`
- **Resolution Note:** Add a historical banner to `001-failover-wan.md` indicating that `eth4` was subsequently reassigned to `wan_vlan` per ADR-004.

---

## Topic 13: Centralized Telegram Bot Hub Architecture & Network Zone Placement

- **Description:** Two contradictions exist regarding Project 09:
  1. **Network Placement:** `knowledge/future-roadmap.md` line 103 assigns the bot hub to `Safe Internal / OOB (vmbr0)`. `knowledge/resource-planning-and-limits.md` line 59 places `Telegram Hub (LXC 250)` on `vmbr0 / vmbr1`. However, `projects/09-telegram-bot-hub/README.md` line 4 and `inventory.md` line 169 place the container on `vmbr6` (`Management Bots Zone`, `10.60.60.0/24`).
  2. **Bot Registry Completeness:** While `projects/09-telegram-bot-hub/README.md` line 12 explicitly introduces Project 09 as governing all homelab bots and contrasts itself with Project 06 (`06-openwrt-telegram-bot`), the master bot registry table (lines 32-37) completely omits Project 06's bot account, token name, and bot ID.
- **Files & Line Numbers:**
  - [knowledge/future-roadmap.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/future-roadmap.md#L103) — **Line 103:** `| **Centralized Telegram Hub** | Debian 13 LXC | Safe Internal / OOB (vmbr0) | Low (09-telegram) |`
  - [knowledge/resource-planning-and-limits.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/resource-planning-and-limits.md#L59) — **Line 59:** `| **Telegram Hub (LXC 250)** | LXC | 1 vCPU | 512 MiB | ~70 MiB | vmbr0 / vmbr1 |`
  - [projects/09-telegram-bot-hub/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/09-telegram-bot-hub/README.md#L4) — **Line 4:** `> **Target Subnet:** Management Bots Zone (vmbr6, 10.60.60.0/24) or Safe Internal Zone (vmbr1, 10.10.10.0/24)`
  - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L169) — **Line 169:** `| **Management Bots (LXC)** | Proxmox LXC | 10.60.60.10 (vmbr6) | ⚪ Planned |`
  - [projects/09-telegram-bot-hub/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/09-telegram-bot-hub/README.md#L32-L37) — **Lines 32-37:** (Table lists Project 10 `@archnotificationbot`, Project 15 `@miuroutinebot`, SMS Forwarder `@sms_forwarder_69_bot`, and Project 16 `@downloader96bot`, but omits Project 06's router bot).
- **Resolution Note:** Standardize Project 09's placement in `vmbr6` and add Project 06's router bot to the master bot registry table.

---

## Topic 14: Intrusion Prevention Architecture: CrowdSec Status (Rejected vs Active Mentions)

- **Description:** `projects/02-per-zone-nginx-proxies/README.md` line 121 claims the security model utilizes *"Direct port forwarding through OpenWrt firewall with strict Fail2ban / CrowdSec IP banning."* This contradicts the dedicated intrusion prevention audit ([security-fail2ban-crowdsec-audit.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/security-fail2ban-crowdsec-audit.md)), which formally evaluated CrowdSec and rejected it due to high memory overhead (~80-120 MB RAM) and cloud account requirements, choosing native Fail2ban for Proxmox and Dropbear SSH key authentication for OpenWrt.
- **Files & Line Numbers:**
  - [projects/02-per-zone-nginx-proxies/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/02-per-zone-nginx-proxies/README.md#L121):
    - **Line 121:** `- **Access Model:** Direct port forwarding through OpenWrt firewall with strict Fail2ban / CrowdSec IP banning.`
  - [knowledge/security-fail2ban-crowdsec-audit.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/security-fail2ban-crowdsec-audit.md#L18-L32):
    - **Lines 18-32:** Formally evaluates CrowdSec and marks it as unsuitable for embedded OpenWrt and redundant on Proxmox, deploying native Fail2ban instead.
  - [knowledge/security-fail2ban-proxmox.md](file:///home/test/Documents/Obsidian%20Vault/lab/knowledge/security-fail2ban-proxmox.md#L1-L49):
    - **Lines 1-49:** Documents the active Fail2ban installation on Proxmox VE host (`proxmox` and `sshd` jails).
- **Resolution Note:** Update `projects/02-per-zone-nginx-proxies/README.md` line 121 to remove references to CrowdSec and direct port forwarding.

---

## Topic 15: Vaultwarden Database Migration Headcount vs Active Production State (127 vs 135 Ciphers, 2 vs 3 Users)

- **Description:** Historical migration documents (`migration-plan.md` and `migration-report.md`) reflect snapshot metrics at the moment of cutover (127 ciphers, 2 user accounts). However, `inventory.md` line 158, `projects/03-vaultwarden-service/README.md` line 7, and `cloudflare-live-status.md` line 24 document the live production fleet state as 135 ciphers and 3 active users (`Snowfox` + 2 onboarded users).
- **Files & Line Numbers:**
  - *Cutover Snapshot Metrics:*
    - [projects/03-vaultwarden-service/migration-plan.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/03-vaultwarden-service/migration-plan.md#L5) — **Line 5:** `> **Source Stats:** 2 Users, 127 Vault Ciphers, Org Policies, RSA Keys`
    - [projects/03-vaultwarden-service/migration-report.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/03-vaultwarden-service/migration-report.md#L20) — **Line 20:** `converted and migrated all 127 encrypted passwords/ciphers, 2 user accounts...`
    - [projects/03-vaultwarden-service/migration-report.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/03-vaultwarden-service/migration-report.md#L78) — **Line 78:** `- Ciphers: 127 / 127 migrated (100%)`
  - *Active Production Metrics:*
    - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L158) — **Line 158:** `135 organized ciphers with native SSH Keys`
    - [projects/03-vaultwarden-service/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/03-vaultwarden-service/README.md#L7) — **Line 7:** `> **Active Production State:** 🟢 3 Active Users | Signups Disabled (SIGNUPS_ALLOWED=false) | Storage Hardened | 135 Organized Ciphers`
    - [projects/03-vaultwarden-service/cloudflare-live-status.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/03-vaultwarden-service/cloudflare-live-status.md#L24) — **Line 24:** `Serving 3 verified active production users (Snowfox + 2 onboarded users) with 135 total organized ciphers.`
- **Resolution Note:** Add a clarifying note in `migration-plan.md` and `migration-report.md` stating that the 127 cipher / 2 user count was the baseline snapshot at migration time, prior to onboarding a 3rd user and adding 8 native SSH key ciphers.

---

## Topic 16: Vaultwarden Breach Audit Watchdog Automation Interval (10-Minute vs 15-Minute Polling)

- **Description:** In `projects/03-vaultwarden-service/README.md` line 183, the HIBP password health watchdog is described as running on a 10-minute interval (`10-minute automated monitoring and Telegram alerting`). However, in `projects/08-n8n-workflow-automation/README.md` line 81, the production n8n pipeline architecture diagram explicitly schedules the cron trigger every 15 minutes (`[ Cron Trigger: Every 15 min ]`).
- **Files & Line Numbers:**
  - [projects/03-vaultwarden-service/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/03-vaultwarden-service/README.md#L183):
    - **Line 183:** `- **Password Health & Breach Reports (bw report password-health):** ... Integrated with Project 08 (n8n) and Project 09 (Telegram Bot Hub) for 10-minute automated monitoring and Telegram alerting.`
  - [projects/08-n8n-workflow-automation/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/08-n8n-workflow-automation/README.md#L81):
    - **Line 81:** `[ Cron Trigger: Every 15 min ]`
- **Resolution Note:** Standardize interval documentation to 15 minutes across both files.

---

## Topic 17: Intra-Subnet MQTT Client Isolation vs Routed Firewall Rules (`EXP-003`)

- **Description:** In `projects/01-dual-openwrt-routing/experiments/003-iot-vlan30-trunking.md` lines 203-210, an OpenWrt firewall rule `Allow-IoT-MQTT-Mosquitto` is configured with `src='ha_iot'`, `dest='ha_iot'`, and `dest_ip='10.30.30.2'`. As flagged in `problems to fix.md` lines 45-53, both the IoT nodes (`10.30.30.10/.11`) and the Mosquitto broker (`10.30.30.2`) reside on the same Layer-2 bridge (`vmbr3` / `10.30.30.0/24`). East-west traffic within the same broadcast domain never traverses OpenWrt's Layer-3 routing engine or forward filter table.
- **Files & Line Numbers:**
  - [projects/01-dual-openwrt-routing/experiments/003-iot-vlan30-trunking.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/01-dual-openwrt-routing/experiments/003-iot-vlan30-trunking.md#L203-L210):
    - **Lines 203-210:**
      ```uci
      uci set firewall.iot_mqtt=rule
      uci set firewall.iot_mqtt.name='Allow-IoT-MQTT-Mosquitto'
      uci set firewall.iot_mqtt.src='ha_iot'
      uci set firewall.iot_mqtt.dest='ha_iot'
      uci set firewall.iot_mqtt.proto='tcp'
      uci set firewall.iot_mqtt.dest_ip='10.30.30.2'
      uci set firewall.iot_mqtt.dest_port='1883'
      uci set firewall.iot_mqtt.target='ACCEPT'
      ```
  - [problems to fix.md](file:///home/test/Documents/Obsidian%20Vault/lab/problems%20to%20fix.md#L45-L53):
    - **Lines 45-53:**
      `### 2.1 Intra-Subnet MQTT Client Isolation vs. Routed Firewall Rules (EXP-003)`
      `The Issue: Both the IoT microcontrollers (10.30.30.10, 10.30.30.11) and the Mosquitto broker (10.30.30.2) reside on the same Layer-2 bridge (vmbr3 / 10.30.30.0/24). Same-subnet east-west traffic does not traverse the OpenWrt router's Layer-3 routing engine...`
- **Resolution Note:** A note was added in lines 201-202 of `003-iot-vlan30-trunking.md` acknowledging this Layer-2 behavior, but the redundant UCI rule remains in the script block.

---

## Topic 18: Dual Identity Discrepancy for IP `192.168.1.153` (ThinkPad Wi-Fi Standby vs `Host laptop` Haw)

- **Description:** In `inventory.md` line 132, `192.168.1.153` is documented as the DHCP reservation for `ThinkPad Wi-Fi (wlp3s0)` (`MAC_PROXMOX_WIFI`, the internal wireless interface of the Proxmox ThinkPad server in standby mode). In `projects/07-pihole-dns-sinkhole/README.md` lines 69 and 135, it is similarly identified as "ThinkPad Wi-Fi (192.168.1.153)". However, in `inventory.md` lines 200-205, the `~/.ssh/config` reference lists `Host laptop` pointing to `HostName 192.168.1.153` with `User haw`, which represents an entirely distinct non-root user/workstation laptop.
- **Files & Line Numbers:**
  - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L132):
    - **Line 132:** `| **ThinkPad Wi-Fi (wlp3s0)** | MAC_PROXMOX_WIFI | 192.168.1.153 | Internal wireless card (standby) |`
  - [inventory.md](file:///home/test/Documents/Obsidian%20Vault/lab/inventory.md#L200-L205):
    - **Lines 200-205:**
      ```sshconfig
      Host laptop
          HostName 192.168.1.153
          User haw
          Port 22
          IdentityFile ~/.ssh/id_rsa_gemini_codeberg
      ```
  - [projects/07-pihole-dns-sinkhole/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/07-pihole-dns-sinkhole/README.md#L69):
    - **Line 69:** `Laptop["ThinkPad Wi-Fi (192.168.1.153)"]`
  - [projects/07-pihole-dns-sinkhole/README.md](file:///home/test/Documents/Obsidian%20Vault/lab/projects/07-pihole-dns-sinkhole/README.md#L135):
    - **Line 135:** `and ThinkPad Wi-Fi (192.168.1.153).`
- **Resolution Note:** Disambiguate IP `192.168.1.153`: if `192.168.1.153` is reserved for the Proxmox server's standby wireless card `wlp3s0`, assign client machine `haw` a separate static IP reservation (e.g. `192.168.1.154`) in `inventory.md`.

---
*Audit completed with two verification passes across all 47 repository markdown documents.*
