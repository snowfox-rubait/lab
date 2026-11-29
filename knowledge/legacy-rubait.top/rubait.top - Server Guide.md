> Last updated: May 9, 2026 (IPv6 + DDNS Restoration)  
> Purpose: Complete reference for the self-hosted infrastructure running on a recycled laptop via Proxmox VE.

---

## Table of Contents

1. [Hardware & Infrastructure](https://claude.ai/chat/92e812dd-4057-451b-a697-b69937094786#1-hardware--infrastructure)
2. [Network Architecture](https://claude.ai/chat/92e812dd-4057-451b-a697-b69937094786#2-network-architecture)
3. [Container Overview](https://claude.ai/chat/92e812dd-4057-451b-a697-b69937094786#3-container-overview)
4. [Storage](https://claude.ai/chat/92e812dd-4057-451b-a697-b69937094786#4-storage)
5. [Services & Security](https://claude.ai/chat/92e812dd-4057-451b-a697-b69937094786#5-services)
6. [Credentials](https://claude.ai/chat/92e812dd-4057-451b-a697-b69937094786#6-credentials)
7. [Important Config Locations](https://claude.ai/chat/92e812dd-4057-451b-a697-b69937094786#7-important-config-locations)
8. [How Things Connect](https://claude.ai/chat/92e812dd-4057-451b-a697-b69937094786#8-how-things-connect)
9. [Maintenance & Operations](https://claude.ai/chat/92e812dd-4057-451b-a697-b69937094786#9-maintenance--operations)
10. [Known Issues & Quirks](https://claude.ai/chat/92e812dd-4057-451b-a697-b69937094786#10-known-issues--quirks)
11. [Planned / Deferred](https://claude.ai/chat/92e812dd-4057-451b-a697-b69937094786#11-planned--deferred)
12. [Hotspot & Captive Portal](#12-hotspot--captive-portal)
13. [Bug Bounty & Security Auditing](#13-bug-bounty--security-auditing)

---

## 1. Hardware & Infrastructure

|Item|Detail|
|---|---|
|Machine|Old recycled laptop|
|Hypervisor|Proxmox VE 9 (Debian 13), booted from USB|
|Storage|2TB USB external HDD (btrfs, subvolumes)|
|Internet|Residential, no static IP|
|DNS|Cloudflare managing `rubait.top`, `snowfox.live`|
|Remote access|Tailscale (Backdoor) + Direct Public IP|

**Proxmox host hostname:** `server`  
**Tailscale IP:** `100.108.53.109` (key expiry disabled, management only)  
All service DNS records (`*.rubait.top`, `*.snowfox.live`) point to your **Home Public IP**. The host IP `100.108.53.109` is for management/Samba only — nginx lives on CT101, not the host.

---

## 2. Network Architecture

```
Internet → Cloudflare Proxy (WAF Filtering) → Home Public IP (Port 80/443)
                                    ↓
                              CT101 Nginx (mTLS + Stealth Blocks)
                            ↙      ↓       ↘        ↘
                        CT100   CT107    CT102    CT106    VM104 (OpenWrt)
                     git+vault  sync    search  matrix    ↓
                                               Dumb AP (4MB)
                                                  ↓
                                               WiFi Clients
```

### Security Strategy: Defense in Depth
1.  **Cloudflare Edge (Outer Shield):** 
    *   WAF Custom Rules block any unauthorized subdomains.
    *   Origin IP is masked via Cloudflare Proxy.
    *   **Dual-Stack:** Supports both IPv4 (A) and IPv6 (AAAA) records.
2.  **Firewall (Host Moat):** 
    *   `nftables` drops all traffic except from Cloudflare IPs (v4/v6), Local LAN (`192.168.x.x`), and Tailscale.
    *   Samba ports (445/137-139) restricted to Local/Tailscale only.
3.  **Reverse Proxy (CT101 Gate):** 
    *   **mTLS:** Nginx requires cryptographic certificates for private subdomains.
    *   **Stealth:** `server_tokens off` enabled. Unknown subdomains hit a **Black Hole** (444 No Response).
    *   **Ghosting:** unauthorized visitors (400 errors) see a fake "Site Under Maintenance" page.
    *   **IPv6 Listening:** Nginx listens on both `0.0.0.0` and `[::]`.
4.  **Persistence (DDNS):**
    *   Systemd timer `cloudflare-ddns.timer` runs `/usr/local/bin/cloudflare-ddns.sh` every 5 mins.
    *   Automatically updates all A records (Host IPv4) and AAAA records (CT101 IPv6) when IPs change.

### Subdomains

|Subdomain|Service|Security|Container|
|---|---|---|---|
|`git.rubait.top`|Gitea|**mTLS Locked + WAF**|CT100|
|`vault.rubait.top`|Vaultwarden|**mTLS Locked + WAF**|CT100|
|`search.rubait.top`|SearXNG|**mTLS Locked + WAF**|CT102|
|`chat.snowfox.live`|Element Web|**mTLS Locked + WAF**|CT101|
|`server.snowfox.live`|Conduit (Matrix)|Public (WAF Filtered)|CT106|
|`portal.rubait.top`|Captive Portal|Public (WAF Filtered)|CT105|
|`rubait.top`|Root / Well-known|Public|CT101|

*Note: `obsidian.rubait.top` (CouchDB) decommissioned May 2026. Replaced by Syncthing.*

---

## 3. Container Overview

|CT|Hostname|IP|Services|
|---|---|---|---|
|CT100|`git-vault`|`192.168.0.225`|Gitea, Vaultwarden|
|CT101|`proxy`|`192.168.0.99` + IPv6|Nginx, Tailscale, Certbot|
|CT102|`searxng`|`192.168.0.147`|SearXNG|
|VM104|`openwrt-main`|`192.168.0.3`|Hotspot Gateway, Captive Portal, Firewall|
|CT105|`hotspot-server`|`192.168.0.105`|FastAPI, PostgreSQL (Captive Portal Brain)|
|CT106|`conduit`|`192.168.0.247`|Conduwuit (Matrix homeserver)|
|CT107|`syncthing`|`192.168.0.107`|Syncthing (File Sync)|
|EXT|`dumbap`|`192.168.10.2`|Dumb Access Point (Stripped 4MB OpenWrt)|

All containers are **unprivileged LXC** containers.  
Container rootfs does not hold service data — data lives on the HDD.

### Entering a container (from Proxmox host)

```bash
pct enter 100   # git-vault
pct enter 101   # proxy
pct enter 102   # searxng
pct enter 106   # conduit
pct enter 107   # syncthing
```

---

## 4. Storage

**Device:** USB external HDD → UUID `6246975e-1523-4c2f-8d7e-77acb35111ac`  
**Filesystem:** btrfs with subvolumes  
**Mount structure:**

|Subvolume|Host mountpoint|Bind-mounted into|
|---|---|---|
|`@personal`|`/mnt/personal`|Samba share (`personal`) — rubait only|
|`@files`|`/mnt/files`|Samba share (`files`) — rubait only|
|`@shared`|`/mnt/shared`|Samba share (`shared`) — rubait + mizan|
|`@mizan`|`/mnt/mizan`|Samba share (`mizan`) — mizan only|
|`@obsidian`|`/mnt/obsidian`|CT107 (Syncthing)|
|`@gitea`|`/mnt/gitea`|CT100|
|`@vaultwarden`|`/mnt/vaultwarden`|CT100|
|`@snapshots`|`/mnt/snapshots`|—|

### Automount

Mounts are managed by systemd automount units:

```
/etc/systemd/system/mnt-gitea.automount
/etc/systemd/system/mnt-vaultwarden.automount
/etc/systemd/system/mnt-snapshots.automount
/etc/systemd/system/mnt-personal.automount
/etc/systemd/system/mnt-files.automount
/etc/systemd/system/mnt-shared.automount
/etc/systemd/system/mnt-mizan.automount
/etc/systemd/system/mnt-obsidian.automount
```

`TimeoutIdleSec=0` is set on all of them — drive never auto-unmounts.

---

## 5. Services

### CT101 — Nginx Reverse Proxy

**Config location:** `/etc/nginx/sites-available/`  

---

### Host — Samba (NAS)

**Config:** `/etc/samba/smb.conf`  
**Credentials file:** `/etc/samba/rubait-creds` (chmod 600, root owned)  
**Services:** `systemctl status smbd nmbd`

| Share    | Path           | Access              |
| -------- | -------------- | ------------------- |
| personal | `/mnt/personal`| rubait only         |
| files    | `/mnt/files`   | rubait only         |
| shared   | `/mnt/shared`  | rubait + mizan      |
| mizan    | `/mnt/mizan`   | mizan only          |

**Connect:** `smb://192.168.0.2/<share>` or `smb://100.108.53.109/<share>` (via Tailscale — Proxmox host IP)  

---

### CT107 — Syncthing (Obsidian Sync)

**GUI URL:** `http://192.168.0.107:8384`  
**Device ID:** `MZPCYRN-RBOM3H4-MFHDC7F-C56UXHP-LJJWOSP-7N3N7PN-UJNXH6K-IHWWUAN`  
**Purpose:** Replaced CouchDB LiveSync with pure file-based sync.  
**Service:** `systemctl restart syncthing` (inside CT107)

#### Sync Folders

|Folder ID|Path|Label|Shared With|
|---|---|---|---|
|`obsidian-vault`|`/mnt/obsidian`|Obsidian Vault|PC, Phone|

#### Connected Devices
- **Rubait-PC:** `NT7IW7Z-NWQC7MR-UELYNU3-RJXZATQ-ID6D6LG-JDBJZXK-ET7P3GZ-WDCVEAH`
- **Phone:** `3U7X2OS-55T4MZ2-SKILNUV-VUUCJLK-NKUA57I-XBFCR5L-2K5U7U5-53PHMAU`

#### Permissions
Since CT107 is unprivileged, host directory `/mnt/obsidian` is owned by `100000:100000` (mapped root) to allow write access.

---

### CT102 — CouchDB (Decommissioned)

> ✓ **Decommissioned May 2026.** Service stopped, data deleted, and replaced by Syncthing.

---

### CT102 — SearXNG

**URL:** `https://search.rubait.top`  

---

## 6. Credentials

*   **Samba Credentials:** `/etc/samba/rubait-creds` (Host)
*   **Cloudflare API Token:** Stored in the personal mount under `important/md/cloudflare/`. Protected with `chmod 600`.
*   **mTLS CA:** `/etc/nginx/mtls/snowfox-ca.crt` (CT101)

---

## 7. Important Config Locations

*   **Nginx Configs:** `/etc/nginx/sites-available/` (CT101)
*   **nftables Rules:** `/etc/nftables.conf` (Host)
*   **DDNS Script:** `/usr/local/bin/cloudflare-ddns.sh` (Host)
*   **Syncthing Config:** `/home/syncthing/.config/syncthing/` (CT107)

---

## 8. How Things Connect

### Traffic flow (example: git.rubait.top)

1. User hits `git.rubait.top`
2. Cloudflare DNS resolves to Home Public IP
3. Request arrives at CT101 (nginx)
4. Nginx on CT101 terminates SSL, proxies to service container

### Obsidian Sync flow

1. Syncthing on Laptop/Phone connects to CT107 (192.168.0.107)
2. Files are synced directly to `/mnt/obsidian` (on the USB HDD)
3. Obsidian on devices watches local file changes and updates the UI in real-time.

---

## 11a. CT103 Replacement Plan

Nextcloud has been replaced. The services it provided are covered by lighter alternatives:

| Nextcloud Feature | Replacement         | Status         |
| ----------------- | ------------------- | -------------- |
| File sync         | Samba               | ✓ Done         |
| Notes             | Syncthing           | ✓ Done — Replaced CouchDB May 2026 |
| Talk              | Conduwuit (Matrix)  | ✓ Done         |

---

## 10. Known Issues & Quirks

*   **522 Connection Timed Out:** Site currently inaccessible via Cloudflare. Confirmed that Router Firewall is blocking incoming 80/443 (v4 and v6). Requires manual fix in router settings (`192.168.0.1`).
*   **mTLS Browser Support:** Some mobile browsers struggle with client certificates. Recommend using Firefox or specialized apps.

---

## 11. Planned / Deferred

*   **Move Proxy to VM:** Consider moving Nginx from LXC to a dedicated VM for better isolation.
*   **Automatic Backup:** Script BTRFS snapshots to be uploaded to remote storage.

---

