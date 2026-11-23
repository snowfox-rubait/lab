# 🔍 Homelab Documentation Audit: Mismatches, Contradictions & Outdated Information

> **Audit Date:** 2026-11-23  
> **Target Directory:** `~/Documents/Obsidian Vault/lab/` (`/home/test/Documents/Obsidian Vault/lab/`)  
> **Scope:** Full-vault exhaustive cross-examination across 110 files (47 Markdown architecture & runbook documents, IaC playbooks, Terraform configurations, and service scripts).  
> **Methodology:** Two comprehensive passes were performed. Every identified issue is cataloged by topic with affected file paths, exact line numbers, quoted text, nature of the discrepancy, and authoritative resolution.

---

## 📑 Table of Topics

1. [Topic 1: Vaultwarden Public Registration Policy (`SIGNUPS_ALLOWED=true` vs `false`)](#topic-1-vaultwarden-public-registration-policy-signups_allowedtrue-vs-false)
2. [Topic 2: Home Assistant IP Assignment (`10.30.30.5` vs `10.30.30.10`) & Hardware Collision with ESP32](#topic-2-home-assistant-ip-assignment-1030305-vs-10303010--hardware-collision-with-esp32)
3. [Topic 3: Central Database Engine & Redis Versioning (`PostgreSQL 17.11` vs `17.12`, `Redis 7` vs `Redis 8.0.2`)](#topic-3-central-database-engine--redis-versioning-postgresql-1711-vs-1712-redis-7-vs-redis-802)
4. [Topic 4: Vaultwarden Database Firewall Masquerade & `pg_hba.conf` Source Subnet (`10.20.20.11/32` vs `10.70.70.0/24`)](#topic-4-vaultwarden-database-firewall-masquerade--pg_hbaconf-source-subnet-1020201132-vs-107070024)
5. [Topic 5: OpenWrt VM Physical Carrier Interface for USB Ethernet Dongle (`eth4` vs `eth6`)](#topic-5-openwrt-vm-physical-carrier-interface-for-usb-ethernet-dongle-eth4-vs-eth6)
6. [Topic 6: Pi-hole v6 FTL Reload CLI Command Compatibility (`pihole restartdns reload` / `pihole reloaddns` vs `systemctl restart pihole-FTL`)](#topic-6-pi-hole-v6-ftl-reload-cli-command-compatibility-pihole-restartdns-reload--pihole-reloaddns-vs-systemctl-restart-pihole-ftl)
7. [Topic 7: Missing Authoritative Unicast DNS (`.lab`) Mappings in `iac/tasks/pihole_oob.py` & `ADR-007`](#topic-7-missing-authoritative-unicast-dns-lab-mappings-in-iactaskspihole_oobpy--adr-007)
8. [Topic 8: Web Framework Architecture for Internal Management UIs (`Python/Flask` vs Standard Library `http.server`)](#topic-8-web-framework-architecture-for-internal-management-uis-pythonflask-vs-standard-library-httpserver)
9. [Topic 9: Nightly Hypervisor Shutdown Uptime Guard Claim vs Script Implementation](#topic-9-nightly-hypervisor-shutdown-uptime-guard-claim-vs-script-implementation)
10. [Topic 10: Redundant Midnight Execution Rule in `power-manager.cron`](#topic-10-redundant-midnight-execution-rule-in-power-managercron)
11. [Topic 11: Proxmox Host VM & LXC Startup Sequencing Table Omissions](#topic-11-proxmox-host-vm--lxc-startup-sequencing-table-omissions)
12. [Topic 12: Fleet Capacity Planning Matrix Omissions & Outdated Service Inclusion](#topic-12-fleet-capacity-planning-matrix-omissions--outdated-service-inclusion)
13. [Topic 13: Live Public DNS Records Manifest Omissions in `inventory.md`](#topic-13-live-public-dns-records-manifest-omissions-in-inventorymd)
14. [Topic 14: Telegram Bot Architectural Target: Router-Native vs Proxmox/n8n Offloading](#topic-14-telegram-bot-architectural-target-router-native-vs-proxmoxn8n-offloading)
15. [Topic 15: Canonical FQDN Inconsistency for Internal Services (`*.internal.lab` vs `*.lab`)](#topic-15-canonical-fqdn-inconsistency-for-internal-services-internallab-vs-lab)
16. [Topic 16: Missing Virtual Host Blocks in `nginx-safe.conf` for Script-Advertised Domains (`photos` and `internal`)](#topic-16-missing-virtual-host-blocks-in-nginx-safeconf-for-script-advertised-domains-photos-and-internal)
17. [Topic 17: Hardcoded Literal Hardware MAC Addresses vs Environment Variable Standard](#topic-17-hardcoded-literal-hardware-mac-addresses-vs-environment-variable-standard)
18. [Topic 18: Project 05 Web UI Trial Rollback Countdown Discrepancy (60s vs 45s)](#topic-18-project-05-web-ui-trial-rollback-countdown-discrepancy-60s-vs-45s)
19. [Topic 19: Broken and Malformed File Links](#topic-19-broken-and-malformed-file-links)

---

## Topic 1: Vaultwarden Public Registration Policy (`SIGNUPS_ALLOWED=true` vs `false`)

### Description
There is a direct contradiction regarding whether public account signups are allowed on the live production password vault (`vault.snowfox.live`). `inventory.md` indicates that direct user registrations are open, whereas the authoritative service documentation, environment configuration tables, and migration report specify that direct signups are strictly disabled and that new users are onboarded exclusively via admin invitation tokens.

### Affected Files and Line Numbers

1. **`inventory.md`**
   - **Line 155:**
     > `| **Vaultwarden Production Service (LXC 220)** | Debian 13 LXC (Docker) | 10.20.20.11 (vmbr2) | 🟢 Live | Production Vaultwarden (:8443 HTTPS via Homelab CA), signups active (SIGNUPS_ALLOWED=true), storage quotas enforced (10MB/100MB/50MB), 135 organized ciphers with native SSH Keys, backed by central PostgreSQL (projects/03-vaultwarden-service) |`
     *(Contradicts actual production policy by stating `signups active (SIGNUPS_ALLOWED=true)`).*

2. **`projects/03-vaultwarden-service/README.md`**
   - **Line 7:**
     > `> **Active Production State:** 🟢 3 Active Users | Signups Disabled (SIGNUPS_ALLOWED=false) | Storage Hardened | 135 Organized Ciphers`
   - **Line 44:**
     > `| SIGNUPS_ALLOWED | false | Direct registration disabled. New family members onboarded via admin invitation token |`

3. **`projects/03-vaultwarden-service/migration-report.md`**
   - **Lines 132–134:**
     > `2. Public Signup Lockdown:`  
     > `- Policy: SIGNUPS_ALLOWED=false strictly enforced in LXC 220 container environment.`  
     > `- Verification: Live public registration requests return 400 Bad Request ("Registration not allowed"). Account creation requires direct administrator intervention or tokenized invitation.`

### Resolution / Source of Truth
`projects/03-vaultwarden-service/README.md` and `migration-report.md` represent the live, production-enforced state: `SIGNUPS_ALLOWED=false`. Line 155 in `inventory.md` contains outdated or copy-pasted text that must be corrected to `signups disabled (SIGNUPS_ALLOWED=false)`.

---

## Topic 2: Home Assistant IP Assignment (`10.30.30.5` vs `10.30.30.10`) & Hardware Collision with ESP32

### Description
Multiple architecture and reverse proxy documents assign the Home Assistant Core service to `10.30.30.10`. However, throughout the rest of the vault, `10.30.30.5` is established as the canonical static IP for Home Assistant, while `10.30.30.10` is reserved specifically for the physical **ESP32 Dev Board** (`MAC_ESP32`). Deploying Home Assistant on `10.30.30.10` creates an immediate Layer-2 ARP conflict on `vmbr3`—a mistake explicitly cautioned against in `knowledge/mistakes-to-avoid.md`.

### Affected Files and Line Numbers

1. **`knowledge/ingress-service-classification.md`**
   - **Line 21:**
     > `| **Home Assistant Core** | Inbound (Private LAN/Mesh) | NO | NO | Tailscale node in vmbr3 (10.30.30.10) |`
     *(Assigns Home Assistant to `10.30.30.10`).*

2. **`projects/02-per-zone-nginx-proxies/README.md`**
   - **Lines 31–32 (Master Architecture ASCII Diagram):**
     > `[ Home Assistant ]`  
     > ` 10.30.30.10`
     *(Assigns Home Assistant to `10.30.30.10`).*

3. **`README.md`**
   - **Line 163:**
     > `HA["⚪ Home Assistant Core (10.30.30.5)<br/>Native Tailscale Integration (Planned)"]`

4. **`inventory.md`**
   - **Line 114:**
     > `| **Home Assistant** | 10.30.30.5 | ha.lab | vmbr3 (IoT Zone) | Central Home Automation Hub |`
   - **Line 163:**
     > `| **Home Assistant Core** | Proxmox VM / LXC | 10.30.30.5 (vmbr3) | ⚪ Planned | Planned smart home hub with native Tailscale |`
   - **Line 136 (Colliding Static Lease):**
     > `| **ESP32 Dev Board** | MAC_ESP32 | 10.30.30.10 / Dynamic | IoT Sensor / ESPHome Node (VLAN 30) |`

5. **`knowledge/architecture-decisions.md` (ADR-007)**
   - **Line 408:**
     > `| **Home Assistant Core** | 10.30.30.5 | ha.lab | vmbr3 (IoT Zone) |`
   - **Line 118 (Colliding DHCP Lease):**
     > `OpenWrt VM serves DHCP leases in 10.30.30.0/24 with static leases for MAC_ESP32 (10.30.30.10) and MAC_ESP8266 (10.30.30.11).`

6. **`projects/02-per-zone-nginx-proxies/README.md`**
   - **Line 168:**
     > `- ha.snowfox.live -> 10.30.30.5:8123 (Home Assistant Core)`
     *(Contradicts its own ASCII diagram on line 32 of the same file).*

7. **`projects/02-per-zone-nginx-proxies/nginx-safe.conf`**
   - **Lines 209 & 217:**
     > `# Upstream: 10.30.30.5:8123 (HA Core inside vmbr3)`  
     > `proxy_pass http://10.30.30.5:8123;`

8. **`iac/tasks/pihole_oob.py`**
   - **Line 24:**
     > `10.30.30.5 ha.lab`

9. **`projects/01-dual-openwrt-routing/experiments/003-iot-vlan30-trunking.md`**
   - **Lines 164 & 233:**
     > `uci set dhcp.esp32.ip='10.30.30.10'`  
     > `Intra-subnet traffic (e.g. ESP32 at 10.30.30.10 communicating with Mosquitto at 10.30.30.2 on vmbr3)...`

10. **`knowledge/mistakes-to-avoid.md`**
    - **Line 74:**
      > `- Problem: Assigning the same IP (e.g. 10.30.30.10) to both a central server (Mosquitto MQTT broker) and a DHCP client device (ESP32) creates an immediate ARP collision and breaks network routing.`

### Resolution / Source of Truth
The canonical static IP for Home Assistant is `10.30.30.5` (`ha.lab` / `ha.snowfox.live:8123`). The references to `10.30.30.10` in `knowledge/ingress-service-classification.md` (line 21) and `projects/02-per-zone-nginx-proxies/README.md` (line 32) are erroneous and should be updated to `10.30.30.5`.

---

## Topic 3: Central Database Engine & Redis Versioning (`PostgreSQL 17.11` vs `17.12`, `Redis 7` vs `Redis 8.0.2`)

### Description
There is inconsistent version tracking across the hypervisor runbooks, architecture decision records, and database service documentation. Older documents record PostgreSQL as `17.11` and Redis as `Redis 7`, while current inventory and project specifications reflect the deployed `PostgreSQL 17.12` and `Redis 8.0.2`.

### Affected Files and Line Numbers

1. **`projects/00-proxmox-host/runbook.md`**
   - **Line 174:**
     > `| 2 | 210 | db-central | LXC | 10s | Central Database Tier: Starts PostgreSQL 17.11 & Redis 7 so database sockets are ready for tenants. |`

2. **`knowledge/architecture-decisions.md` (ADR-006)**
   - **Line 319:**
     > `- **Database (10.70.70.10):** Central multi-tenant PostgreSQL 17 & Redis 7 container serving Gitea, Immich, Vaultwarden, n8n, and BookStack.`

3. **`inventory.md`**
   - **Line 20:**
     > `| **Central Database** | Multi-Tenant Postgres 17 & Redis 8 | Debian 13 LXC (Proxmox LXC 210) | Database Tier (10.70.70.10:5432) (projects/12-central-database-service) |`
   - **Line 108:**
     > `| **Central Database** | 10.70.70.10 | db.lab | vmbr7 (Database Tier) | Multi-tenant PostgreSQL 17.12 & Redis 8.0.2 |`

4. **`projects/12-central-database-service/README.md`**
   - **Line 27:**
     > `| - PostgreSQL 17.12 Multi-Tenant |`
   - **Line 28:**
     > `| - Redis 8.0.2 Session Store |`

### Resolution / Source of Truth
The current live package versions on Debian 13 (Trixie) are **PostgreSQL 17.12** and **Redis 8.0.2**. `projects/00-proxmox-host/runbook.md` line 174 and `knowledge/architecture-decisions.md` line 319 retain outdated minor and major version numbers from early deployment drafts.

---

## Topic 4: Vaultwarden Database Firewall Masquerade & `pg_hba.conf` Source Subnet (`10.20.20.11/32` vs `10.70.70.0/24`)

### Description
In `projects/00-proxmox-host/troubleshooting-and-post-mortem.md`, an outage incident is documented where Vaultwarden crashed on startup (`502 Bad Gateway`) because the OpenWrt VM gateway applies outbound NAT/masquerade when routing inter-bridge traffic from `vmbr2` to `vmbr7`. PostgreSQL on LXC 210 received connections from source IP `10.70.70.1` and rejected them because `pg_hba.conf` was restricted strictly to `10.20.20.11/32`. The incident was resolved by opening `pg_hba.conf` to `10.70.70.0/24`. However, `projects/03-vaultwarden-service/migration-plan.md` still publishes the pre-incident, broken `10.20.20.11/32` rule as its instruction set.

### Affected Files and Line Numbers

1. **`projects/00-proxmox-host/troubleshooting-and-post-mortem.md`**
   - **Lines 58–65 (Issue D: Production Post-Mortem):**
     > `* Root Cause: When Vaultwarden (10.20.20.11) routes through the OpenWrt VM gateway into vmbr7, the OpenWrt firewall masquerades the traffic with source IP 10.70.70.1. PostgreSQL's pg_hba.conf was locked down to only allow 10.20.20.11/32.`  
     > `* Fix: Update /etc/postgresql/17/main/pg_hba.conf on db-central (LXC 210) to permit the database subnet gateway:`  
     > `hostssl vaultwarden_db vaultwarden_user 10.70.70.0/24 scram-sha-256`

2. **`projects/03-vaultwarden-service/migration-plan.md`**
   - **Line 52:**
     > `hostssl vaultwarden_db vaultwarden_user 10.20.20.11/32 scram-sha-256`  
     *(Outdated instruction that causes database authentication failure).*

3. **`projects/12-central-database-service/README.md`**
   - **Line 51:**
     > `| **Vaultwarden** | vaultwarden_db | vaultwarden_user | 10.20.20.11/32 (routed via 10.70.70.0/24) | TCP: 5432 |`  
     *(Ambiguous phrasing; does not explicitly state that `pg_hba.conf` must authorize `10.70.70.0/24`).*

### Resolution / Source of Truth
The post-mortem fix in `projects/00-proxmox-host/troubleshooting-and-post-mortem.md` is the operational reality: `pg_hba.conf` must authorize `10.70.70.0/24`. `migration-plan.md` line 52 contains outdated instructions that would re-introduce the outage if reapplied.

---

## Topic 5: OpenWrt VM Physical Carrier Interface for USB Ethernet Dongle (`eth4` vs `eth6`)

### Description
`knowledge/troubleshooting-playbook.md` directs operators to run `ip link show eth4` to verify whether the USB Ethernet adapter (`35b5:3500`) has link carrier. However, following the VLAN trunking redesign in EXP-002, `eth4` on VM 100 was permanently allocated to `net4` (`vmbr100` / `wan_vlan` 802.1Q trunk). The hotplugged USB Ethernet adapter (`usb0` / `wan_fiber`) was re-enumerated as `eth6`.

### Affected Files and Line Numbers

1. **`knowledge/troubleshooting-playbook.md`**
   - **Line 45:**
     > `# Check if USB Ethernet adapter has carrier`  
     > `ip link show eth4`
   - **Line 102:**
     > `- On OpenWrt VM: ip link show eth4`  
     *(Directs operator to inspect `eth4` instead of `eth6` for USB carrier).*

2. **`projects/01-dual-openwrt-routing/experiments/001-failover-wan.md`**
   - **Line 49:**
     > `set network.wan_fiber.device='eth4'`  
     *(Historical initial prototype state prior to EXP-002 trunking).*

3. **`inventory.md`**
   - **Line 218:**
     > `| net4 (virtio) | enp12s0.100 (VLAN 100)| vmbr100| eth4 (wan_vlan) | Dynamic PPPoE | Trunked Direct ISP PPPoE Dialer (Mode 2/3) | 🟢 Live (Metric 10) |`
   - **Line 219:**
     > `| usb0 (CDC Ether) | USB 2.0 Bus Passthrough | Direct Guest USB | eth6 (wan_fiber) | Dynamic PPPoE | Direct Fiber Dongle (Emergency Backup WAN) | ⚪ Standby |`

4. **`projects/00-proxmox-host/troubleshooting-and-post-mortem.md`**
   - **Lines 68–75 (Issue E):**
     > `Proxmox assigned net5 (vmbr7) to VM 100, which Linux enumerated as eth5, while UCI network config had previously referenced hotplugged eth6.`

### Resolution / Source of Truth
`inventory.md` lines 218–219 represent the current interface mapping: `eth4` is `wan_vlan` (VLAN 100), and `eth6` is `wan_fiber` (USB adapter). The commands in `knowledge/troubleshooting-playbook.md` lines 45 and 102 must be updated to `ip link show eth6`.

---

## Topic 6: Pi-hole v6 FTL Reload CLI Command Compatibility (`pihole restartdns reload` / `pihole reloaddns` vs `systemctl restart pihole-FTL`)

### Description
In Pi-hole v6, the legacy CLI parameter `reload` was removed from the FTL engine. In `projects/14-mermaid-diagram-server/README.md`, an engineering incident is documented showing that executing `pihole-FTL reload` throws an error (`pihole-FTL: invalid option -- 'reload'`). Despite this recorded lesson, the automated pyinfra orchestration task `iac/tasks/pihole_oob.py` and the Pi-hole operational runbook continue to execute outdated commands (`pihole restartdns reload` and `pihole reloaddns`).

### Affected Files and Line Numbers

1. **`projects/14-mermaid-diagram-server/README.md`**
   - **Lines 105–109:**
     > `#### 1. Failure: Pi-hole v6 FTL Reload Command Removed`  
     > `- Symptoms: Adding the DNS mapping address=/mermaid.snowfox.live/10.10.10.10 to /etc/dnsmasq.d/05-custom-snowfox.conf and executing pihole-FTL reload failed with: pihole-FTL: invalid option -- 'reload'.`  
     > `- Root Cause: Pi-hole v6 removed the reload CLI parameter.`  
     > `- Engineering Solution: Used systemctl restart pihole-FTL inside LXC 205, which atomically reloaded the custom dnsmasq drop-ins.`

2. **`projects/13-personal-url-shortener/README.md`**
   - **Line 316:**
     > `Restarted pihole-FTL.service to flush Pi-hole v6's in-memory query cache (pihole reloaddns only flushes blocklists)...`

3. **`iac/tasks/pihole_oob.py`**
   - **Line 31:**
     > `"pihole restartdns reload",`  
     *(Invalid syntax under Pi-hole v6 FTL engine).*

4. **`projects/07-pihole-dns-sinkhole/runbook.md`**
   - **Line 39:**
     > `ssh proxmox "pct exec 205 -- /usr/local/bin/pihole reloaddns"`
   - **Line 85:**
     > `\" && pct exec 205 -- /usr/local/bin/pihole reloaddns"`

### Resolution / Source of Truth
Under Pi-hole v6, `systemctl restart pihole-FTL` is the reliable method to flush query caches and re-parse `/etc/pihole/custom.list` and `/etc/dnsmasq.d/*.conf`. Line 31 of `iac/tasks/pihole_oob.py` must be replaced with `systemctl restart pihole-FTL`.

---

## Topic 7: Missing Authoritative Unicast DNS (`.lab`) Mappings in `iac/tasks/pihole_oob.py` & `ADR-007`

### Description
`inventory.md` establishes the authoritative `.lab` Unicast DNS registry per ADR-007, including mappings for the Personal Short Link Manager (`short.internal.lab` at `10.10.10.35`) and the Mermaid Diagram Server (`mermaid.lab` at `10.10.10.26`). However, the pyinfra automation task responsible for deploying `/etc/pihole/custom.list` (`iac/tasks/pihole_oob.py`) omits both services, and the ADR-007 document omits `short.internal.lab`.

### Affected Files and Line Numbers

1. **`inventory.md`**
   - **Line 112:**
     > `| **Short Link Manager** | 10.10.10.35 | short.internal.lab | vmbr1 (Safe Internal) | Private 2-Page Shortener Web UI (:8080) |`
   - **Line 113:**
     > `| **Mermaid Diagram Server** | 10.10.10.26 | mermaid.lab | vmbr1 (Safe Internal) | Live Editor & Diagram Renderer (:80) |`

2. **`iac/tasks/pihole_oob.py`**
   - **Lines 9–25 (`CUSTOM_HOSTS`):**
     > ```python
     > CUSTOM_HOSTS = """# Central Homelab .lab Domain Mapping (ADR-007)
     > 192.168.1.1 router.lab
     > 192.168.1.2 proxmox.lab
     > 192.168.1.130 wan.lab wan-controller.lab
     > 192.168.1.135 pihole.lab
     > 192.168.1.197 workstation.lab rubait.lab
     > 192.168.1.129 vm-router.lab
     > 10.20.20.10 ingress.lab
     > 10.20.20.11 vaultwarden.lab
     > 10.70.70.10 db.lab
     > 10.70.70.11 dbbackup.lab
     > 10.10.10.10 internal.lab
     > 10.10.10.15 gitea.lab
     > 10.10.10.25 n8n.lab
     > 10.30.30.2 mqtt.lab
     > 10.30.30.5 ha.lab
     > """
     > ```
     *(Missing `10.10.10.35 short.internal.lab` and `10.10.10.26 mermaid.lab`).*

3. **`knowledge/architecture-decisions.md` (ADR-007)**
   - **Lines 390–410:**
     The DNS mapping table includes `Mermaid Diagram Server` (`10.10.10.26` on line 406), but completely omits `Short Link Manager` (`10.10.10.35` / `short.internal.lab`).

### Resolution / Source of Truth
`inventory.md` lines 112–113 contain the complete, authoritative record set. `iac/tasks/pihole_oob.py` must have `10.10.10.35 short.internal.lab` and `10.10.10.26 mermaid.lab` added to `CUSTOM_HOSTS`, and ADR-007's table must include `10.10.10.35 short.internal.lab`.

---

## Topic 8: Web Framework Architecture for Internal Management UIs (`Python/Flask` vs Standard Library `http.server`)

### Description
In `README.md`, both the Out-of-Band WAN Controller (LXC 200) and the Short Link Manager (LXC 225) are described in the Mermaid architecture diagram as `Python/Flask Web UI`. In reality, both applications were specifically engineered with zero third-party pip dependencies using Python's built-in `http.server` and `socketserver` modules.

### Affected Files and Line Numbers

1. **`README.md`**
   - **Line 89:**
     > `WAN_Controller["🟢 LXC 200: wan-controller<br/>192.168.1.130:80 (Python/Flask Web UI)<br/>Mode 1 / Mode 2 / Mode 3 Switching"]`
   - **Line 123:**
     > `ShortManager["🟢 LXC 225: short-manager<br/>10.10.10.35:8080 (Python/Flask Web UI)<br/>https://short-admin.snowfox.live<br/>(Terraform Managed)"]`

2. **`projects/01-dual-openwrt-routing/wan-controller/app.py`**
   - **Line 1:**
     > `import http.server, socketserver, json, subprocess, urllib.parse, datetime, sys`  
     *(Uses standard library `http.server`, not Flask).*

3. **`projects/13-personal-url-shortener/manager/app.py`**
   - **Lines 4 & 11:**
     > `Zero external pip dependencies: Runs entirely using standard library Python 3.`  
     > `import http.server`  
     > `import socketserver`  
     *(Explicitly documents zero external pip dependencies and uses standard library `http.server`).*

### Resolution / Source of Truth
The actual implementations in `wan-controller/app.py` and `manager/app.py` are pure standard-library HTTP servers. `README.md` lines 89 and 123 should be updated from `(Python/Flask Web UI)` to `(Python 3 Native HTTP Server)`.

---

## Topic 9: Nightly Hypervisor Shutdown Uptime Guard Claim vs Script Implementation

### Description
`knowledge/common-troubles.md` documents an operational troubleshooting scenario regarding a boot loop during the midnight shutdown window (`00:00`–`00:15`). It asserts that `power-manager.sh` contains an uptime guard check preventing shutdown if the system has been booted for less than 15 minutes. However, examining `projects/00-proxmox-host/scripts/power-manager.sh` reveals that no such uptime guard exists in the code.

### Affected Files and Line Numbers

1. **`knowledge/common-troubles.md`**
   - **Lines 165–170:**
     > `2. In power-manager.sh, an uptime guard ensures the machine will not trigger auto-shutdown if it has been booted for less than 15 minutes:`  
     > `logger -t power-manager "Boot grace period active (${UPTIME_MINS}m < 15m); skipping scheduled shutdown."`

2. **`projects/00-proxmox-host/scripts/power-manager.sh`**
   - **Lines 27–41:**
     > ```bash
     > CURRENT_HOUR=$(date +%H)
     > CURRENT_MIN=$(date +%M)
     > 
     > if [ "$CURRENT_HOUR" -eq 0 ] && [ "$CURRENT_MIN" -le 15 ]; then
     >     if [ -f "$SHUTDOWN_FLAG" ]; then
     >         # Already scheduled in this cycle, exit idempotently
     >         exit 0
     >     fi
     >     touch "$SHUTDOWN_FLAG"
     > ```
     *(There is no uptime calculation or logging guard in the script).*

### Resolution / Source of Truth
The script `projects/00-proxmox-host/scripts/power-manager.sh` lacks the documented uptime guard. Either the script should be patched to include the 15-minute boot grace period check, or `knowledge/common-troubles.md` should be corrected to indicate that manual cancellation (`shutdown -c && rm -f /run/nologin`) is required.

---

## Topic 10: Redundant Midnight Execution Rule in `power-manager.cron`

### Description
The cron configuration file `projects/00-proxmox-host/services/power-manager.cron` defines two cron expressions. Because `*/2 * * * *` executes every two minutes starting at minute 0 (0, 2, 4, ...), it already triggers at `00:00:00`. The explicit line `0 0 * * *` causes redundant double-invocation at midnight.

### Affected Files and Line Numbers

1. **`projects/00-proxmox-host/services/power-manager.cron`**
   - **Lines 2 & 4:**
     > ```cron
     > # Check battery every 2 minutes
     > */2 * * * * root /usr/local/bin/power-manager.sh
     > # Trigger midnight shutdown check at 00:00 sharp
     > 0 0 * * * root /usr/local/bin/power-manager.sh
     > ```

2. **`projects/00-proxmox-host/runbook.md`**
   - **Line 67:**
     > `Managed by /usr/local/bin/power-manager.sh and /etc/cron.d/power-manager (tracked in repo under [scripts/power-manager.sh](scripts/power-manager.sh) and [services/power-manager.cron](services/power-manager.cron)).`

### Resolution / Source of Truth
Line 4 of `power-manager.cron` (`0 0 * * * root ...`) is redundant and should be removed.

---

## Topic 11: Proxmox Host VM & LXC Startup Sequencing Table Omissions

### Description
In both `projects/00-proxmox-host/runbook.md` and `projects/00-proxmox-host/troubleshooting-and-post-mortem.md`, the Proxmox startup sequencing priority table (`order=X,up=Y`) only catalogs 6 guest workloads (VM 100, LXC 210, LXC 220, LXC 202, LXC 205, LXC 200). Multiple live production containers are omitted.

### Affected Files and Line Numbers

1. **`projects/00-proxmox-host/runbook.md`**
   - **Lines 172–179:**
     > ```text
     > | Order | Guest ID | Hostname | Type | Delay (up) | Role & Dependency Rationale |
     > | 1 | 100 | openwrt | VM | 15s | Core Virtual Router |
     > | 2 | 210 | db-central | LXC | 10s | Central Database Tier |
     > | 3 | 220 | vaultwarden | LXC | 5s | Core Application |
     > | 4 | 202 | nginx-public | LXC | 5s | Public Ingress |
     > | 5 | 205 | pihole-oob | LXC | 0s | DNS Sinkhole |
     > | 6 | 200 | wan-controller| LXC | 0s | Management Scripts |
     > ```

2. **`projects/00-proxmox-host/troubleshooting-and-post-mortem.md`**
   - **Lines 27–35:**
     Contains the exact same 6-row table, omitting the remaining active fleet.

3. **`inventory.md`**
   - **Lines 18, 22, 23, 24, 157, 159, 160, 161:**
     Establishes that the following are actively deployed in production:
     - `LXC 201`: `nginx-safe` (`10.10.10.10`)
     - `LXC 225`: `short-manager` (`10.10.10.35`)
     - `LXC 240`: `n8n` (`10.10.10.25`)
     - `LXC 245`: `mermaid` (`10.10.10.26`)

### Resolution / Source of Truth
The startup sequencing tables in `00-proxmox-host/runbook.md` and `troubleshooting-and-post-mortem.md` should be updated to include LXC 201 (Order 4 or 5, alongside `nginx-public`), LXC 225, LXC 240, and LXC 245 (Order 4, dependent on `db-central` and `openwrt`).

---

## Topic 12: Fleet Capacity Planning Matrix Omissions & Outdated Service Inclusion

### Description
In `knowledge/resource-planning-and-limits.md`, the capacity budget table for the 8GB RAM ThinkPad host contains discrepancies. It omits three live containers, while continuing to allocate RAM to Headscale (which was decoupled and deferred).

### Affected Files and Line Numbers

1. **`knowledge/resource-planning-and-limits.md`**
   - **Lines 50–65 (Capacity Planning & Budget Matrix):**
     - **Missing Live Containers:**
       - `LXC 201` (`nginx-safe`): 512 MiB assigned / ~35 MiB resident
       - `LXC 202` (`nginx-public`): 512 MiB assigned / ~40 MiB resident
       - `LXC 225` (`short-manager`): 512 MiB assigned / ~25 MiB resident
     - **Line 55 (Outdated Deferred Service):**
       > `| **Headscale (Deferred)** | LXC | 1 vCPU | 512 MiB | ~60 MiB | Undecided / Separated |`

2. **`knowledge/ingress-service-classification.md`**
   - **Lines 51–55:**
     > `## 🔄 Headscale Migration Status (Deferred & Separated)`  
     > `- Separated from Public Bridge (vmbr2): Headscale has been completely decoupled and removed from the active Public Ingress bridge (vmbr2) scope. Vaultwarden is currently the sole active service in the public ingress tier.`

3. **`problems to fix.md`**
   - **Lines 67–74:**
     Correctly inventories the actual memory limits for all containers, including LXC 201, 202, and 225.

### Resolution / Source of Truth
`knowledge/resource-planning-and-limits.md` should be revised to add LXC 201, 202, and 225 to the table and remove the separate line for Headscale.

---

## Topic 13: Live Public DNS Records Manifest Omissions in `inventory.md`

### Description
`inventory.md` lists current live Cloudflare DNS records under its "Accounts, Identity & Web Assets" section, but only mentions `vault.snowfox.live`, claiming that all other services return `NXDOMAIN`. This contradicts Terraform configurations and project documentation showing that `short.snowfox.live` is an active, public, proxied DNS `A` record.

### Affected Files and Line Numbers

1. **`inventory.md`**
   - **Lines 50–52:**
     > `- **Current Live DNS Records:**`  
     > `  - vault.snowfox.live (CNAME -> 6f2301e3-8ebb-4ffc-b8bc-b7dedd3cfe06.cfargotunnel.com, Proxied via Cloudflare Tunnel)`  
     > `  - All private homelab services (pve, router, wan, pihole, short-admin, gitea, etc.) return NXDOMAIN on public Cloudflare DNS per Split-Horizon architecture.`

2. **`iac/terraform/cloudflare/main.tf`**
   - **Lines 47–54:**
     > ```terraform
     > resource "cloudflare_record" "short_domain" {
     >   zone_id = var.cloudflare_zone_id
     >   name    = "short"
     >   type    = "A"
     >   content = "192.0.2.1" # Standard Cloudflare Worker dummy target (RFC 5737)
     >   proxied = true
     >   comment = "Personal URL Shortener Edge Worker (Terraform Managed)"
     > }
     > ```

3. **`projects/13-personal-url-shortener/README.md`**
   - **Lines 6 & 111:**
     > `> Target Public Domain: https://short.snowfox.live/abcdxyz`  
     > `curl -I https://short.snowfox.live/test-link -> HTTP/2 302 Found`

4. **`README.md`**
   - **Line 59:**
     > `CF_Pages["simplearch.snowfox.live<br/>Cloudflare Pages"]`

5. **`projects/15-miuroutine-automation/README.md`**
   - **Line 5:**
     > `> Target Subdomain: routine.snowfox.live`

### Resolution / Source of Truth
`inventory.md` line 50 should list `short.snowfox.live` (proxied Worker `A` record `192.0.2.1`), `simplearch.snowfox.live` (Pages), and `routine.snowfox.live` alongside `vault.snowfox.live`.

---

## Topic 14: Telegram Bot Architectural Target: Router-Native vs Proxmox/n8n Offloading

### Description
In `problems to fix.md`, an architectural decision is documented to prevent router SPI flash exhaustion (only ~5.7MB free on the TP-Link Archer C6 v3) by offloading Telegram bot engines to Proxmox LXCs or n8n workflows (`🟢 Architecture Confirmed`). However, `projects/06-openwrt-telegram-bot/README.md` still designates the TP-Link Archer C6 as the target execution device and defines "Option B: Router-Native Poller" as the target for release.

### Affected Files and Line Numbers

1. **`problems to fix.md`**
   - **Lines 90–95:**
     > `### 3.3 Physical Router SPI Flash Space vs. Project 05 & 06`  
     > `- Current State: The TP-Link Archer C6 v3 has only 16MB SPI flash memory, with ~5.7MB free.`  
     > `- Risk: Building Project 05 (Simple Web UI) with uhttpd-mod-ubus, rpcd-mod-rpcsys, and Project 06 (Telegram bot poller) directly on the physical router could exhaust flash memory...`  
     > `- Mitigation: Prototype and run the Telegram bot backend and complex web UIs on Proxmox LXCs or n8n workflows...`
   - **Line 118:**
     > `| 🟢 **P3** | Offload Bot Hub (Project 06/09) to Proxmox/n8n | projects/06-openwrt-telegram-bot/, projects/09-telegram-bot-hub/ | Conserve 16MB SPI flash on Archer C6 | 🟢 Architecture Confirmed |`

2. **`projects/06-openwrt-telegram-bot/README.md`**
   - **Line 4:**
     > `> **Target Device:** TP-Link Archer C6 v3 (OpenWrt 25.12.6)`
   - **Lines 45–48:**
     > `### Option B: Router-Native Poller (Target for Release)`  
     > `- Pure shell / ucode daemon running directly on OpenWrt using uclient-fetch in a long-polling loop against https://api.telegram.org/bot<token>/getUpdates.`

3. **`projects/09-telegram-bot-hub/README.md`**
   - **Lines 4–6:**
     > `> Target Subnet: Management Bots Zone (vmbr6, 10.60.60.0/24) or Safe Internal Zone (vmbr1, 10.10.10.0/24)`

### Resolution / Source of Truth
The decision in `problems to fix.md` line 118 confirms that bot polling must be offloaded from the physical router to Proxmox/n8n. `projects/06-openwrt-telegram-bot/README.md` contains earlier prototype assumptions that conflict with the flash space constraint.

---

## Topic 15: Canonical FQDN Inconsistency for Internal Services (`*.internal.lab` vs `*.lab`)

### Description
There is a naming convention mismatch between Terraform resource comments and the master DNS inventory for containers on `vmbr1`. Terraform definition files reference `n8n.internal.lab` and `mermaid.internal.lab`, whereas `inventory.md`, `ADR-007`, and `iac/inventory.py` establish their canonical `.lab` FQDNs as `n8n.lab` and `mermaid.lab`.

### Affected Files and Line Numbers

1. **`iac/terraform/proxmox/lxc-n8n.tf`**
   - **Line 4:**
     > `# IP: 10.10.10.25 / FQDN: n8n.internal.lab (n8n.snowfox.live)`

2. **`iac/terraform/proxmox/lxc-mermaid.tf`**
   - **Line 4:**
     > `# IP: 10.10.10.26 / FQDN: mermaid.internal.lab (mermaid.snowfox.live)`

3. **`inventory.md`**
   - **Line 110:**
     > `| **n8n Automation** | 10.10.10.25 | n8n.lab | vmbr1 (Safe Internal) | Event & Incident Automation Engine |`
   - **Line 113:**
     > `| **Mermaid Diagram Server** | 10.10.10.26 | mermaid.lab | vmbr1 (Safe Internal) | Live Editor & Diagram Renderer (:80) |`

4. **`iac/inventory.py`**
   - **Line 154:**
     > `"hostname": "n8n.lab",`
   - **Line 168:**
     > `"hostname": "mermaid.lab",`

5. **`knowledge/architecture-decisions.md` (ADR-007)**
   - **Lines 405 & 406:**
     > `| **n8n Workflow Automation** | 10.10.10.25 | n8n.lab | vmbr1 (Safe Internal) |`  
     > `| **Mermaid Diagram Server** | 10.10.10.26 | mermaid.lab | vmbr1 (Safe Internal) |`

### Resolution / Source of Truth
The master standard established in ADR-007 and `inventory.md` uses `<service>.lab` (`n8n.lab`, `mermaid.lab`). The header comments in `lxc-n8n.tf` and `lxc-mermaid.tf` should be aligned to `<service>.lab`.

---

## Topic 16: Missing Virtual Host Blocks in `nginx-safe.conf` for Script-Advertised Domains (`photos` and `internal`)

### Description
In `projects/02-per-zone-nginx-proxies/scripts/setup-split-dns-openwrt.sh`, the setup script defines a list of internal service subdomains to intercept and redirect to `nginx-safe` (`10.10.10.10`):
`SERVICES="pve router wan pihole gitea n8n mermaid short-admin photos ha internal"`
However, `projects/02-per-zone-nginx-proxies/nginx-safe.conf` contains no `server {}` configuration blocks for `photos.snowfox.live` or `internal.snowfox.live`. Any client resolving either domain and connecting to `10.10.10.10` hits the default catch-all server block (returning generic self-signed or error responses).

### Affected Files and Line Numbers

1. **`projects/02-per-zone-nginx-proxies/scripts/setup-split-dns-openwrt.sh`**
   - **Line 29:**
     > `SERVICES="pve router wan pihole gitea n8n mermaid short-admin photos ha internal"`

2. **`projects/02-per-zone-nginx-proxies/nginx-safe.conf`**
   - **Full file audit (Lines 1–252):**
     Configures explicit virtual hosts for:
     - `pve.snowfox.live` (lines 62–85)
     - `router.snowfox.live` (lines 90–104)
     - `wan.snowfox.live` (lines 109–122)
     - `pihole.snowfox.live` (lines 127–146)
     - `short-admin.snowfox.live` (lines 151–164)
     - `gitea.snowfox.live` (lines 169–183)
     - `n8n.snowfox.live` (lines 189–207)
     - `ha.snowfox.live` (lines 212–230)
     - `mermaid.snowfox.live` (lines 235–252)
     *(Neither `photos.snowfox.live` nor `internal.snowfox.live` exists in the Nginx configuration).*

### Resolution / Source of Truth
If `photos.snowfox.live` (Immich) and `internal.snowfox.live` are planned, their upstream stubs should be defined in `nginx-safe.conf`. Otherwise, they should be removed from the `SERVICES` loop in `setup-split-dns-openwrt.sh` line 29.

---

## Topic 17: Hardcoded Literal Hardware MAC Addresses vs Environment Variable Standard

### Description
In ADR-002 and `inventory.md`, an architectural security standard is mandated: literal MAC addresses must be kept strictly in the gitignored root `.env` file and referenced in documentation and code via environment variable aliases (`$MAC_MAIN_PC`, `$MAC_PHONE`, etc.). However, multiple documents violate this rule by exposing raw hardware MAC addresses directly in markdown files.

### Affected Files and Line Numbers

1. **`knowledge/dns-filtering-bypass-and-firewall-defense.md`**
   - **Line 42:**
     > `The OpenWrt router (192.168.1.1) has an ipset named mac_allowlist containing your PC (94:b8:6d:59:b8:6b), your phone (e2:ff:e0:37:df:5e)...`  
     *(Directly exposes raw MAC addresses `94:b8:6d:59:b8:6b` and `e2:ff:e0:37:df:5e`).*

2. **`projects/00-proxmox-host/runbook.md`**
   - **Lines 122, 131, & 142:**
     > `Interface: enp12s0 (Physical MAC: b8:88:e3:e7:5e:1f)`  
     > `/usr/bin/etherwake -D -i br-lan b8:88:e3:e7:5e:1f`  
     > `0 7 * * * /usr/bin/etherwake -i br-lan b8:88:e3:e7:5e:1f`

3. **`inventory.md`**
   - **Line 129:**
     > `| **Proxmox Host (enp12s0)** | b8:88:e3:e7:5e:1f | 192.168.1.2 | ThinkPad Gigabit Ethernet |`  
     *(While the rest of the table uses variable placeholders like `$MAC_MAIN_PC`, line 129 prints the literal MAC).*

4. **`knowledge/architecture-decisions.md` (ADR-002)**
   - **Lines 168–171:**
     > `Sanitized all literal Cloudflare Zone, Account, and Tunnel UUIDs as well as hardware MAC addresses into a gitignored root .env file, with a documented .env.example template committed to Git.`

5. **`projects/01-dual-openwrt-routing/runbook.md`**
   - **Lines 98–105:**
     Correctly follows the standard by referencing `$MAC_MAIN_PC`, `$MAC_PHONE`, `$MAC_PROXMOX_BUILTIN`.

### Resolution / Source of Truth
In `knowledge/dns-filtering-bypass-and-firewall-defense.md` line 42, `projects/00-proxmox-host/runbook.md`, and `inventory.md` line 129, literal MAC addresses should be replaced with their respective environment variable placeholders (`$MAC_MAIN_PC`, `$MAC_PHONE`, `$MAC_PROXMOX_BUILTIN`).

---

## Topic 18: Project 05 Web UI Trial Rollback Countdown Discrepancy (60s vs 45s)

### Description
Within `projects/05-openwrt-simple-webui/README.md`, Section 4 describes the staged configuration changes and auto-rollback engine. Line 72 states that applying changes starts a "60-second trial timer", but line 73 immediately contradicts this by stating the banner reads: `"Keep these changes? Reverting in 45s..."`.

### Affected Files and Line Numbers

1. **`projects/05-openwrt-simple-webui/README.md`**
   - **Line 72:**
     > `2. When the user clicks Apply, the router creates a configuration snapshot and starts a 60-second trial timer.`
   - **Line 73:**
     > `3. A banner appears: "Keep these changes? Reverting in 45s..."`

### Resolution / Source of Truth
The timer duration in the text and the prompt banner should be unified (e.g. 60-second trial timer with banner `"Keep these changes? Reverting in 60s..."`).

---

## Topic 19: Broken and Malformed File Links

### Description
Several Markdown documents contain malformed or dead links. Some use URL-encoded spaces (`%20`) within local `file:///` URIs that do not resolve on Linux filesystems, while others link to external directories that do not exist in the repository workspace.

### Affected Files and Line Numbers

1. **`knowledge/common-troubles.md`**
   - **Line 79:**
     > `[`nginx-safe.conf`](file:///home/test/Documents/Obsidian%20Vault/lab/projects/02-per-zone-nginx-proxies/nginx-safe.conf)`  
     *(Malformed `%20` prevents direct navigation).*
   - **Line 145:**
     > `[`projects/13-personal-url-shortener/worker/`](file:///home/test/Documents/Obsidian%20Vault/lab/projects/13-personal-url-shortener/worker/)`  
     *(Malformed `%20` prevents direct navigation).*

2. **`projects/10-workstation-av-edr-stack/README.md`**
   - **Line 6:**
     > `[DIY Linux Security Stack — Feature Parity Map](../../../Linux%20AntiMalware%20Stack/linux_diy_security_stack.md) & [AV Tech Stack Breakdown](../../../Linux%20AntiMalware%20Stack/av_tech_stack_breakdown.md)`  
     *(Dead links; the directory `Linux AntiMalware Stack` is outside the repository path and does not exist).*

### Resolution / Source of Truth
- Replace local `file:///` links in `knowledge/common-troubles.md` with relative repository markdown links (`../projects/02-per-zone-nginx-proxies/nginx-safe.conf` and `../projects/13-personal-url-shortener/worker/`).
- In `projects/10-workstation-av-edr-stack/README.md`, update references to point to internal homelab documentation or note that the external vault documents are external references.

---

## 📊 Summary Matrix of Contradictions

| # | Topic | Primary Conflicting File(s) | Source of Truth / Canonical File(s) | Summary of Discrepancy |
| :---: | :--- | :--- | :--- | :--- |
| **1** | **Vaultwarden Signups** | `inventory.md:155` | `projects/03-vaultwarden-service/README.md:7,44`, `migration-report.md:133` | `SIGNUPS_ALLOWED=true` vs `SIGNUPS_ALLOWED=false` |
| **2** | **Home Assistant IP** | `knowledge/ingress-service-classification.md:21`, `projects/02-per-zone-nginx-proxies/README.md:32` | `inventory.md:114,163`, `projects/02-per-zone-nginx-proxies/nginx-safe.conf:209,217`, `README.md:163` | Assigned to `10.30.30.10` (which collides with ESP32) vs correct IP `10.30.30.5` |
| **3** | **Database / Redis Versions** | `projects/00-proxmox-host/runbook.md:174`, `knowledge/architecture-decisions.md:319` | `projects/12-central-database-service/README.md:27,48`, `inventory.md:20,108` | `PostgreSQL 17.11 / Redis 7` vs `PostgreSQL 17.12 / Redis 8.0.2` |
| **4** | **Vaultwarden DB Firewall Rule** | `projects/03-vaultwarden-service/migration-plan.md:52` | `projects/00-proxmox-host/troubleshooting-and-post-mortem.md:58-65` | `10.20.20.11/32` (causes 502 crash due to NAT masquerade) vs `10.70.70.0/24` |
| **5** | **OpenWrt VM USB Device** | `knowledge/troubleshooting-playbook.md:45,102` | `inventory.md:218,219`, `projects/00-proxmox-host/troubleshooting-and-post-mortem.md:68-75` | USB Ethernet carrier checked on `eth4` (which is VLAN 100) vs actual USB device `eth6` |
| **6** | **Pi-hole v6 FTL Reload** | `iac/tasks/pihole_oob.py:31`, `projects/07-pihole-dns-sinkhole/runbook.md:39,85` | `projects/14-mermaid-diagram-server/README.md:105-109`, `projects/13-personal-url-shortener/README.md:316` | Pi-hole v6 removed `reload`; requires `systemctl restart pihole-FTL` |
| **7** | **Authoritative Unicast .lab DNS** | `iac/tasks/pihole_oob.py:9-25`, `knowledge/architecture-decisions.md:390-410` | `inventory.md:112,113` | Missing `short.internal.lab` (10.10.10.35) and `mermaid.lab` (10.10.10.26) from deployed custom hosts |
| **8** | **Internal Web Framework** | `README.md:89,123` | `wan-controller/app.py:1`, `projects/13-personal-url-shortener/manager/app.py:4,11` | Labeled `Python/Flask Web UI` vs actual Python standard library `http.server` |
| **9** | **Shutdown Uptime Guard** | `knowledge/common-troubles.md:165-170` | `projects/00-proxmox-host/scripts/power-manager.sh:27-41` | Document claims 15-minute boot grace period exists in script, but script lacks uptime check |
| **10** | **Duplicate Midnight Cron** | `projects/00-proxmox-host/services/power-manager.cron:2,4` | POSIX crontab syntax rules | `0 0 * * *` is redundant alongside `*/2 * * * *`, causing concurrent execution at `00:00` |
| **11** | **Startup Delay Table** | `projects/00-proxmox-host/runbook.md:172-179`, `troubleshooting-and-post-mortem.md:27-35` | `inventory.md:18,22,23,24` | Omits live containers LXC 201 (`nginx-safe`), LXC 225 (`short-manager`), LXC 240 (`n8n`), LXC 245 (`mermaid`) |
| **12** | **Resource Capacity Matrix** | `knowledge/resource-planning-and-limits.md:50-65` | `problems to fix.md:67-74`, `knowledge/ingress-service-classification.md:51-55` | Omits LXC 201, 202, 225 from budget table, while retaining deferred Headscale |
| **13** | **Live Public DNS Records** | `inventory.md:50-52` | `iac/terraform/cloudflare/main.tf:47-54`, `projects/13-personal-url-shortener/README.md:6` | Asserts only `vault.snowfox.live` is public, omitting `short.snowfox.live` (proxied Worker `A` record) |
| **14** | **Telegram Bot Execution Target** | `projects/06-openwrt-telegram-bot/README.md:4,45-48` | `problems to fix.md:90-95,118` | Claims bot runs on physical router vs confirmed decision to offload to Proxmox/n8n due to flash constraints |
| **15** | **Canonical FQDN Convention** | `iac/terraform/proxmox/lxc-n8n.tf:4`, `lxc-mermaid.tf:4` | `inventory.md:110,113`, `iac/inventory.py:154,168`, `knowledge/architecture-decisions.md:405-406` | Terraform comments use `*.internal.lab`, while vault standard uses `*.lab` |
| **16** | **Unconfigured Nginx VHosts** | `projects/02-per-zone-nginx-proxies/scripts/setup-split-dns-openwrt.sh:29` | `projects/02-per-zone-nginx-proxies/nginx-safe.conf` | Script maps `photos` and `internal` to `10.10.10.10`, but Nginx has no corresponding server blocks |
| **17** | **Literal MAC Addresses** | `knowledge/dns-filtering-bypass-and-firewall-defense.md:42`, `projects/00-proxmox-host/runbook.md:122`, `inventory.md:129` | `knowledge/architecture-decisions.md:168-171`, `projects/01-dual-openwrt-routing/runbook.md:98-105` | Commits raw hardware MACs instead of required `.env` variable placeholders (`$MAC_MAIN_PC`, etc.) |
| **18** | **Rollback Timer Countdown** | `projects/05-openwrt-simple-webui/README.md:72` | `projects/05-openwrt-simple-webui/README.md:73` | Internal contradiction: 60-second trial timer vs prompt banner reading "Reverting in 45s..." |
| **19** | **Broken & Encoded Links** | `knowledge/common-troubles.md:79,145`, `projects/10-workstation-av-edr-stack/README.md:6` | Local filesystem paths | URI-encoded `%20` prevents file resolution; external links point outside vault |
