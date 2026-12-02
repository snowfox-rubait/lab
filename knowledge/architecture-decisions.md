# 📐 Homelab Architecture Design Records (ADR)

> **Purpose:** Permanent log documenting high-level architectural decisions, network topology evolutions, security model shifts, and service isolation rationale.

---

## 📑 ADR Index
- [ADR-001 Master Topology Refinement and Ingress Egress Realignment](#adr-001-master-topology-refinement-and-ingress-egress-realignment) *(2026-10-23)*
- [ADR-002 Fail-Safe Mode 1 Shutdown, Storage Bind Mounts, and Management Bots Zone](#adr-002-fail-safe-mode-1-shutdown-storage-bind-mounts-and-management-bots-zone) *(2026-10-23)*
- [ADR-003 Isolated Low-Power IoT Wireless Tier, MAC Allowlisting, and MQTT Telemetry Routing](#adr-003-isolated-low-power-iot-wireless-tier-mac-allowlisting-and-mqtt-telemetry-routing) *(2026-10-23)*
- [ADR-004 Live Node Zone Realignment, WAN Metric Priority, and Zero-Drift Standardization](#adr-004-live-node-zone-realignment-wan-metric-priority-and-zero-drift-standardization) *(2026-10-23)*
- [ADR-005 Out-of-Band Pi-hole DNS Sinkhole and Strict Fallback Parental Controls](#adr-005-out-of-band-pi-hole-dns-sinkhole-and-strict-fallback-parental-controls) *(2026-10-24)*
- [ADR-006 Dedicated Database Tier vmbr7 and Zero-Trust Inter-Bridge Firewall Hardening](#adr-006-dedicated-database-tier-vmbr7-and-zero-trust-inter-bridge-firewall-hardening) *(2026-10-24)*
- [ADR-007 Authoritative Internal Unicast DNS (.lab) Hierarchy vs. Multicast DNS (mDNS) in Segmented Zero-Trust Architecture](#adr-007-authoritative-internal-unicast-dns-lab-hierarchy-vs-multicast-dns-mdns-in-segmented-zero-trust-architecture) *(2026-10-29)*
- [ADR-008 Split-Horizon DNS with Wildcard Let's Encrypt via DNS-01 for Zero-Leak Internal HTTPS](#adr-008-split-horizon-dns-with-wildcard-lets-encrypt-via-dns-01-for-zero-leak-internal-https) *(2026-10-29)*
- [ADR-009 Dedicated Native LXC Architecture for Centralized Automation (n8n) and Diagramming (Mermaid) with Zero-Docker Footprint](#adr-009-dedicated-native-lxc-architecture-for-centralized-automation-n8n-and-diagramming-mermaid-with-zero-docker-footprint) *(2026-11-03)*
- [ADR-010 Activating the Management Bots Zone (vmbr6) and Hosting the Downloader Bot in an Unprivileged LXC with Nested Docker](#adr-010-activating-the-management-bots-zone-vmbr6-and-hosting-the-downloader-bot-in-an-unprivileged-lxc-with-nested-docker) *(2026-12-02)*

---

## ADR-004: Live Node Zone Realignment, WAN Metric Priority, and Zero-Drift Standardization

- **Date:** 2026-10-23
- **Status:** Approved & Implemented
- **Scope:** Live OpenWrt VM zone interface renaming, WAN masquerading, routing metric prioritization, Proxmox host bridge provisioning (`vmbr4`–`vmbr6`), and LXC 200 metadata unification.

---

### 1. Context & Problem Statement
Following the architecture redesign in ADR-001 through ADR-003, a comprehensive audit revealed operational configuration drift between the repository blueprints and the live node states:
1. **Legacy Interface Labels on VM 100:** OpenWrt VM still utilized early prototype interface names (`safe`, `unsafe`, `notsure`) across `/etc/config/network`, `dhcp`, and `firewall`.
2. **Missing WAN Masquerading in Mode 2:** The OpenWrt firewall `zone wan` only included `wan_fiber`, meaning traffic routed through `wan_vlan` (Mode 2) did not receive proper outbound NAT masquerading.
3. **Ambiguous Default Route Priority:** Both `wan_fiber` (USB swing WAN) and `wan_vlan` (802.1Q trunk WAN) were assigned identical metric `10`, causing routing race conditions when both links had carrier.
4. **Dangerous Legacy Firewall Hole:** An unneeded rule `Allow-Admin-WAN` left over from early initial testing exposed LuCI (80, 443) and Dropbear SSH (22) directly to the public internet.
5. **Unprovisioned Bridges on Hypervisor:** Proxmox host `/etc/network/interfaces` only defined `vmbr0`–`vmbr3`, leaving `vmbr4` (Unsafe Online), `vmbr5` (DMZ), and `vmbr6` (Bots) uncreated in the kernel.
6. **Container Metadata Discrepancy:** LXC 200 was named `nginx-home` in Proxmox metadata despite its internal hostname and function being `wan-controller`.

---

### 2. Architectural Decisions & Implementations

#### 2.1 OpenWrt VM Zone Renaming & Firewall Sync
- **Action:** Executed unified renaming across UCI subsystems on VM 100:
  - `safe` $\rightarrow$ `safe_internal` (`eth1` / `10.10.10.1/24`)
  - `unsafe` $\rightarrow$ `public_ingress` (`eth2` / `10.20.20.1/24`)
  - `notsure` $\rightarrow$ `ha_iot` (`eth3` / `10.30.30.1/24`)
- **Firewall Realignment:**
  - Added `wan_vlan` to `firewall.@zone[1].network` alongside `wan_fiber`.
  - Added outbound forwarding rule from `public_ingress` to `wan` to permit Cloudflare Tunnel edge connections.
  - Deleted legacy `Allow-Admin-WAN` rule, completely closing router admin ports to public WAN interfaces.

#### 2.2 WAN Route Metric Prioritization
- **Action:** Explicitly differentiated kernel routing metrics in `/etc/config/network`:
  - `network.wan_vlan.metric='10'` (Primary inter-router trunk WAN dialer)
  - `network.wan_fiber.metric='15'` (Secondary USB swing WAN dialer)
- **Result:** Prevents default route flapping and guarantees deterministic traffic forwarding when both WAN links are active (Mode 3).

#### 2.3 Proxmox Host Bridge Provisioning
- **Action:** Added `vmbr4`, `vmbr5`, and `vmbr6` to `/etc/network/interfaces` on Proxmox host and executed `ifreload -a`.
- **Result:** All 6 virtual bridges (`vmbr1` through `vmbr6`) plus `vmbr100` are active in the Linux kernel and ready for container attachment.

#### 2.4 LXC 200 Container & DNS Alignment
- **Action:** Synchronized Proxmox metadata via `pct set 200 -hostname wan-controller` and created a static DHCP host reservation on the physical Archer C6 router (`MAC_LXC_WAN_CONTROLLER` from `.env` ➔ `192.168.1.130`, `wan-controller.lan`).

---

### 3. Consequences & Impact
- Zero drift between live system state and documentation repository.
- Mode 2 WAN failover and fail-back functions reliably with proper outbound NAT masquerading.
- Router management interfaces are fully protected from public WAN exposure.

---

## ADR-003: Isolated Low-Power IoT Wireless Tier, MAC Allowlisting, and MQTT Telemetry Routing

- **Date:** 2026-10-23
- **Status:** Approved
- **Scope:** Physical Archer C6 wireless AP, 2.4GHz radio tuning, hardware MAC association filtering, zero-trust guest-style network isolation, and telemetry delivery to Mosquitto MQTT in `vmbr3`.

---

### 1. Context & Problem Statement
The homelab workbench includes two microcontrollers (ESP32 and ESP8266) intended for telemetry, sensor reading, and automation. Microcontroller devices operate strictly on 2.4GHz Wi-Fi, often run bare-metal or lightweight firmware lacking full TLS crypto acceleration, and are prone to firmware exploits if left unsegmented.

Key architectural risks and challenges identified:
1. **Lateral Movement:** If placed on the default home Wi-Fi (`192.168.1.0/24`), a compromised microcontroller can probe the main workstation PC, Proxmox hypervisor, and router administration portals.
2. **RF Attack Surface:** High-power Wi-Fi broadcasts far beyond the physical room/workbench, enabling remote eavesdropping or de-authentication attacks.
3. **Rogue Associations:** Relying solely on a WPA2 PSK allows any user with the password to connect rogue devices into the IoT tier.
4. **Broker Reachability:** The Mosquitto MQTT broker is designated to run in Proxmox within the isolated `vmbr3` zone (`10.30.30.0/24`). A secure, low-overhead transport path is required between physical Wi-Fi on the Archer C6 and virtual containers on Proxmox.

---

### 2. Architectural Decisions & Implementations

#### 2.1 Dedicated Low-TX 2.4GHz Wireless Tier (`snowfox-iot`)
- **Action:** Created a secondary Virtual Access Point (VAP) on the Archer C6 `radio0` (2.4GHz).
- **Settings:**
  - Dedicated SSID: `snowfox-iot` (or `Rubait_IoT`).
  - Reduced Transmission Power: Configured with low TX power (`option txpower 10` dBm / ~10mW) to constrain the RF footprint strictly to the workbench area.
  - Client Isolation: Enabled Layer-2 client isolation (`option isolate 1`), preventing connected microcontrollers from directly communicating with or scanning each other.

#### 2.2 Layer-2 Hardware MAC Allowlisting
- **Action:** Configured 802.11 MAC filtering directly at the Wi-Fi interface level:
  - Policy: `option macfilter 'allow'`
  - Allowlist: Pinned exclusively to the hardware MAC addresses of the ESP32 and ESP8266 (tracked in `.env`).
- **Result:** Any unauthorized device attempting to associate with `snowfox-iot` is dropped at the 802.11 Layer-2 association phase before DHCP or ARP are ever initiated.

#### 2.3 Zero-Trust Guest-Style Firewall Isolation
- **Action:** Bound the IoT wireless interface to a dedicated OpenWrt firewall zone (`iot`).
- **Policy:**
  - `input`: `REJECT` (Only DHCP UDP 67 and local DNS UDP 53 permitted; Dropbear SSH port 22 and LuCI HTTP/HTTPS port 80/443 strictly blocked).
  - `forward`: `REJECT` (Completely drops all traffic destined for Home LAN `192.168.1.0/24`, router management, or other service bridges).
  - Internet / WAN: Blocked by default, with optional UDP 123 NTP pinhole if local real-time clocks require time synchronization.

#### 2.4 Telemetry Routing to Mosquitto MQTT (`vmbr3`)
- **Decision:** Selected and implemented **Option A (802.1Q VLAN 30 Trunking)** over Option B (L3 routing):
  - Extends the single-cable trunk architecture proven in [EXP-002](../projects/01-dual-openwrt-routing/experiments/002-vlan-trunking.md) and fully specified in [EXP-003](../projects/01-dual-openwrt-routing/experiments/003-iot-vlan30-trunking.md).
  - Sub-interface `lan3.30` on Archer C6 is combined with the `snowfox-iot` VAP in a zero-IP Layer-2 bridge (`br-iot`).
  - Proxmox bridges `enp12s0.30` into `vmbr3`.
  - OpenWrt VM serves DHCP leases in `10.30.30.0/24` with static leases for `MAC_ESP32` (`10.30.30.10`) and `MAC_ESP8266` (`10.30.30.11`).
  - OpenWrt VM firewall strictly confines IoT devices to Mosquitto MQTT (`10.30.30.2:1883`), dropping all traffic toward other internal zones and the public WAN.

---

### 3. Consequences & Impact
- **Maximum Isolation:** Microcontrollers cannot reach the home LAN, cannot access router admin panels, cannot reach the internet, and cannot inspect adjacent IoT nodes.
- **Physical Containment:** Low transmission power limits eavesdropping range.
- **Architectural Uniformity:** Direct VLAN trunking into `vmbr3` keeps all zone firewall policies centralized within OpenWrt VM.

---

## ADR-002: Fail-Safe Mode 1 Shutdown, Storage Bind Mounts, and Management Bots Zone

- **Date:** 2026-10-23
- **Status:** Approved & Implemented
- **Scope:** Host power management, zero-network shared storage for *Arr/NAS, dedicated management bots zone (`vmbr6`), and Vaultwarden admin confinement.

---

### 1. Decisions & Implementations

#### 1.1 Automated WAN Mode 1 Fallback on Proxmox Shutdown
- **Problem:** If Proxmox powers down (either due to the midnight power-schedule or battery discharging $\le 40\%$) while in Mode 2 (VM Main), the home LAN loses PPPoE connectivity until 7:00 AM.
- **Decision:** Updated `/usr/local/bin/power-manager.sh` on Proxmox to execute `revert_wan_mode` (`curl -s -m 8 -X POST "http://192.168.1.130/api/set" -H "Content-Type: application/json" -d '{"mode":"1"}'`) before all `shutdown` calls.
- **Result:** Physical router always resumes active PPPoE dialing before the OpenWrt VM powers down.

#### 1.2 Storage Bind-Mount Architecture (Eliminating Network Pinholes)
- **Problem:** Torrents and indexers (`*Arr` / `qBittorrent` in `vmbr4`) need to transfer downloaded files to the NAS and notify Jellyfin in `vmbr1`. Opening Samba/NFS ports across the firewall compromises the quarantine zone.
- **Decision:** Utilize Proxmox host-level storage bind mounts (`/mnt/storage/media`).
- **Result:** Files are written and read at native filesystem speeds without any cross-zone network traffic or open firewall ports.

#### 1.3 Dedicated Management Bots Zone (`vmbr6` - `10.60.60.0/24`)
- **Problem:** Placing Telegram bots in `vmbr4` (untrusted P2P zone) or `vmbr2` (public tunnel zone) compromises their security requirements.
- **Decision:** Created dedicated bridge `vmbr6` (`10.60.60.0/24`) for administrative and automation bots. Default policy is drop toward all internal zones, with audited firewall pinholes permitted only for:
  - Destination `192.168.1.1:22` (Router SSH management bot)
  - Destination `10.20.20.11:8443` (Vaultwarden invitation API via internal HTTPS)

#### 1.4 Vaultwarden Admin Confinement
- **Decision:** Confined Vaultwarden `/admin` strictly to local administrator workstation (`192.168.1.197/32`) and Safe Zone (`10.10.10.0/24`). Tailscale, public Cloudflare tunnel, and unprivileged containers in `10.20.20.0/24` are completely blocked with hard 404 or immediate deny responses.

#### 1.5 Wi-Fi Parental Controls via MAC Allowlist
- **Original Concept:** The physical router applies default content and time restrictions across the wireless network (affecting guest and parents' repeater devices), while authorized devices (Main PC, Phone, Laptop) are placed on an explicit Layer-2 MAC allowlist.
- **Evolution & Implementation (ADR-005):** Fully designed, implemented, and verified in [ADR-005](#adr-005-out-of-band-pi-hole-dns-sinkhole-and-strict-fallback-parental-controls) and [Project 07: Pi-hole Out-of-Band DNS Sinkhole](../projects/07-pihole-dns-sinkhole/README.md).
- **Operational Policy:**
  - *Universal Baseline:* 100% of devices across the home (both allowlisted personal devices and family/guest devices) are bound to a strict baseline: **zero adult/NSFW content, zero adware/trackers, zero known malicious domains**.
  - *Tier Separation:* Allowlisted devices (`mac_allowlist`) are maintained as a distinct group in the Pi-hole database (Group 1) and are exempt from firewall anti-bypass port 53 redirection.
  - *Future Restrictions:* When custom restrictions (e.g. night-time curfews, bandwidth throttling, app blocking) are defined later, they layer directly onto the existing non-allowlisted tier without architecture changes.

#### 1.6 Environment Secret Sanitization
- **Decision:** Sanitized all literal Cloudflare Zone, Account, and Tunnel UUIDs as well as hardware MAC addresses into a gitignored root `.env` file, with a documented `.env.example` template committed to Git.

---

## ADR-001: Master Topology Refinement and Ingress/Egress Realignment

- **Date:** 2026-10-23
- **Status:** Approved & Implemented in `README.md`
- **Scope:** Network segmentation, bridge numbering, reverse proxy boundaries, and ingress/egress mapping across Proxmox and OpenWrt VM.

---

### 1. Context & Problem Statement
During initial lab topology planning, services were loosely categorized by "trust" without strictly mapping how each service's protocol and connection orientation (inbound reverse proxy vs. outbound polling vs. raw direct socket) actually behave in practice.

Specifically, several architectural misalignments were identified:
1. **Mail Services in HTTP Reverse Proxy:** Self-hosted mail (`Mail`) was originally placed behind Cloudflare Tunnel and an HTTP reverse proxy (`NginxPublic`). Cloudflare Tunnel does not proxy standard TCP mail protocols (`SMTP:25/587/465`, `IMAP:993`, `POP3:995`) under free/standard plans, nor does standard Nginx HTTP proxying apply to arbitrary mail exchange.
2. **Telegram Bots Behind Public Ingress:** Telegram bots (`Telegram`) were grouped with public-facing webhooks behind `NginxPublic`. However, standard Telegram bot frameworks use long-polling (`getUpdates`) making outbound HTTPS requests to `api.telegram.org`, requiring zero inbound reverse proxying or open ports.
3. **Database Pull Jobs in Public Zone:** Database cold backup sync (`DBBackup` for Neon and Supabase) was located in the public-facing zone behind an inbound Nginx proxy. In reality, this is an outbound pull job that dumps remote database records into local storage, needing strict internal isolation rather than public ingress.
4. **Ambiguous Bridge Designations:** Only `vmbr0` (Physical LAN / OOB) and `vmbr1` (Safe Zone) were concretely numbered; other service tiers were generically labeled as "dedicated bridge", creating ambiguity during Proxmox network interface configuration.
5. **Backlog Document Clutter:** The full architecture diagram was pasted into `knowledge/future-roadmap.md`, which is intended strictly as a backlog manifest, creating duplicate maintenance overhead.

---

### 2. Architectural Decisions & Changes Made

#### 2.1 Realigning Ingress & Egress Realities
- **Mail Relocation to `ZoneDMZ`:**
  - *Action:* Moved `Mail` into `ZoneDMZ - vmbr5` alongside `Asterisk / FreePBX`.
  - *Rationale:* Both Asterisk (SIP/RTP) and Mail (SMTP/IMAP) require raw, direct layer-4/protocol port handling with `Fail2ban` IP reputation enforcement, completely separate from HTTP/HTTPS web application proxies.
- **Telegram Relocation to `ZoneUnsafe`:**
  - *Action:* Removed `Telegram` from `ZonePublicSafe` and placed it in `ZoneUnsafe - vmbr4`.
  - *Rationale:* Telegram bots operate via outbound HTTPS long-polling. Placing them in `ZoneUnsafe` isolates any bot execution environment from trusted local services while providing direct NAT egress without unnecessary Nginx reverse proxy overhead.
- **DBBackup Relocation to `ZoneSafe` & Decoupling from Nginx:**
  - *Action:* Moved `DBBackup` to `ZoneSafe - vmbr1` alongside `Database`, and removed the `NginxSafe --> DBBackup` link.
  - *Rationale:* DBBackup requires no ingress. It runs as an outbound-only scheduled job pulling dumps to local disk and the central database over OpenWrt's outbound NAT route.

#### 2.2 Standardizing Proxmox Bridge Numbering
To avoid configuration drift between documentation and Proxmox `/etc/network/interfaces`, all security tiers were assigned deterministic bridge IDs:
- **`vmbr0` (`192.168.1.0/24`):** Physical Home LAN & Out-of-Band Management (PVE Host, physical router, LXC 200 WAN controller, OOB Pi-hole).
- **`vmbr1` (`10.10.10.0/24`):** Safe Internal Zone (Private LAN, Gitea, Immich, NAS, BookStack, n8n, Kiwix, Jellyfin, gray Cloudflare DNS via Tailscale).
- **`vmbr2` (`10.20.20.0/24`):** Safe Public Ingress Zone (Cloudflare Tunnel ingress for Vaultwarden; Headscale decoupled and deferred).
- **`vmbr3` (`10.30.30.0/24`):** Dedicated IoT & Home Assistant Zone (Home Assistant core & integrations, isolated from general compute).
- **`vmbr4` (`10.40.40.0/24`):** Unsafe Online Services (*Arr stack, qBittorrent, local quarantine lab).
- **`vmbr5` (`10.50.50.0/24`):** Direct Protocol Ingress DMZ (Asterisk/FreePBX VoIP, self-hosted Mail).

#### 2.3 Single Source of Truth
- **`knowledge/future-roadmap.md`:** Stripped the duplicate architecture diagram, restoring it as a clean backlog manifest of upcoming technologies and features.
- **`README.md`:** Maintained as the primary, authoritative master architecture diagram for the entire repository.

---

### 3. How It Was Verified & Implemented
1. Updated `README.md` with corrected Mermaid node linkages, removing erroneous ingress arrows and applying explicit `vmbr` bridge labels.
2. Verified Mermaid syntax compatibility in Obsidian (no raw unquoted parentheses or malformed thick arrows).
3. Cleaned `knowledge/future-roadmap.md` and verified internal markdown links.
4. Verified Git working tree and committed atomic changes to `snowfox-rubait/lab.git`.

---

### 4. Consequences & Impact
- **Clarity:** Next implementation phases (deploying LXC containers and Proxmox bridges) now have unambiguous bridge mappings and security models.
- **Security:** Inbound exposure is strictly constrained to services that genuinely require it (`ZonePublicSafe` via Cloudflare Tunnel, and `ZoneDMZ` via firewall-bounced raw ports). Trusted backup data stays strictly on internal bridges.

---

## ADR-005: Out-of-Band Pi-hole DNS Sinkhole and Strict Fallback Parental Controls

- **Date:** 2026-10-24
- **Status:** Approved & Implemented
- **Scope:** Out-of-Band Pi-hole deployment (LXC 205), Archer C6 strict-order upstream DNS failover, OpenWrt fw4 (nftables) MAC allowlisting, port 53 anti-bypass redirection, port 853 DoT rejection, and multi-tier group filtering.

---

### 1. Context & Problem Statement
Enforcing parental controls, adult website blocking, and ad/malware filtering across the physical home Wi-Fi network presented several key constraints:
1. **Physical Router Hardware Limitations:** The TP-Link Archer C6 v3 gateway has only 16MB flash and 128MB RAM. Running on-router DNS blocklists (e.g., `adblock-fast` or `simple-adblock`) rapidly exhausts system RAM, causing memory pressure and triggering MediaTek MT7603E wireless driver kernel lockups.
2. **Nightly Proxmox Power-Down Window:** Per [ADR-002](#adr-002-fail-safe-mode-1-shutdown-storage-bind-mounts-and-management-bots-zone), the Proxmox hypervisor automatically shuts down between 00:00 (midnight) and 07:00 AM to conserve power and battery health. If DNS is solely hosted inside a hypervisor container, all home internet resolution dies when the server powers off.
3. **Client OS DNS Fallback Quirks:** Modern client operating systems (Android, iOS, Windows) do not treat multiple DHCP-advertised DNS servers as strict primary/secondary. Instead, they query both in parallel or round-robin, leaking unblocked queries if any unfiltered secondary DNS is advertised directly via DHCP.
4. **Bypass Vectors on Client Devices:** Non-allowlisted devices (such as guest phones or repeater clients) can easily bypass DNS-based parental controls by manually configuring static DNS (e.g., `8.8.8.8` or `1.1.1.1`) in their Wi-Fi adapter settings, or by enabling Android "Private DNS" (DNS-over-TLS on port 853).

---

### 2. Architectural Decisions & Implementation

#### 2.1 Out-of-Band Pi-hole Deployment (LXC 205 on `vmbr0`)
- **Container Architecture:** Provisioned Debian 12 LXC container 205 (`pihole-oob`) attached directly to the Out-of-Band Home LAN bridge (`vmbr0`) with static IP `192.168.1.135/24` (gateway `192.168.1.1`).
- **Resource Footprint:** 1 vCPU, 512MB RAM, 4GB disk, `nesting=1`, `onboot=1` (MAC mapped via `MAC_PIHOLE_OOB` in `.env`).
- **Filter Lists Applied:** Loaded StevenBlack Standard hosts (ad/malware tracking) alongside StevenBlack Unified Adult & NSFW blocklist (`https://raw.githubusercontent.com/StevenBlack/hosts/master/alternates/porn/hosts`), totaling **148,038 unique blocked domains**.

#### 2.2 Router-Centric Strict-Order DNS Hierarchy
To solve the midnight hypervisor power-down dilemma while guaranteeing strict sequential query routing:
- Clients on the Home LAN receive **only** the physical router's IP (`192.168.1.1`) via DHCP.
- The physical router's `dnsmasq` instance is configured with `strictorder '1'` and `noresolv '1'`, forwarding queries through an explicit hierarchy:
  1. `192.168.1.135` — **Primary:** Out-of-Band Pi-hole LXC 205 (Fast local sinkhole, adblocking, adult blocking).
  2. `1.1.1.3` — **Secondary (Nightly Fallback):** Cloudflare for Families (Provides automated malware and adult content blocking during Proxmox 00:00–07:00 sleep).
  3. `9.9.9.9` — **Third:** Quad9 (Malware and phishing protection).
  4. `8.8.8.8` — **Emergency Last Resort:** Google Public DNS.
- With `strictorder '1'`, `dnsmasq` sends 100% of queries to Pi-hole when online. If Pi-hole becomes unreachable, it automatically queries the next upstream server in order without leaking unfiltered requests.

#### 2.3 OpenWrt `fw4` (nftables) MAC Allowlist & Anti-Bypass Rules
Configured on the physical Archer C6 router (`/etc/config/firewall`):
1. **MAC Allowlist (`set mac_allowlist`):**
   - Populated from `.env` hardware mappings: Main PC (`$MAC_MAIN_PC`), User Phone (`$MAC_PHONE`), Laptop Wi-Fi (`$MAC_PROXMOX_WIFI`), Proxmox Host NICs (`$MAC_PROXMOX_BUILTIN`, `$MAC_PROXMOX_LEGACY`), and Infrastructure Containers (`$MAC_PIHOLE_OOB`, `$MAC_LXC_WAN_CONTROLLER`, `$MAC_OPENWRT_VM`).
2. **Transparent DNS Interception (DNAT Port 53):**
   - Any UDP or TCP port 53 packets originating from `!mac_allowlist` are intercepted and redirected directly to the local router (`192.168.1.1:53`).
   - Prevents non-allowlisted devices from manually overriding DNS in their network settings.
3. **DoT / DoQ Hard Drop (Port 853):**
   - Outbound TCP and UDP port 853 traffic originating from `!mac_allowlist` is rejected with `REJECT`.
   - Forces Android "Private DNS" and iOS encrypted DNS clients to fall back to standard DNS (port 53), which is then intercepted and filtered.

#### 2.4 Universal Protection Baseline & Group Architecture
Utilized Pi-hole v6 FTL group management in `/etc/pihole/gravity.db`:
- **Universal Baseline Policy:** All devices across the entire network—whether personal, family repeater, or guest—are bound by the strict baseline: **zero adult/NSFW content, zero adware/trackers, zero known malicious domains**.
- **Group 0 (Default):** Assigned Adlist 1 (Ads/malware) and Adlist 2 (Adult/NSFW). Queries arriving via Archer C6 (`192.168.1.1`) enter Group 0 and receive full parental filtering.
- **Group 1 (`Whitelisted-Devices`):** Assigned Adlist 1 and Adlist 2. Personal allowlisted devices (`192.168.1.197`, `192.168.1.185`, `192.168.1.153`) share the exact same strict boundaries. They are maintained as a distinct group in the database so future custom restrictions can be added per tier without schema migration.

---

### 3. Verification & Test Results
- **Direct Ad Sinkhole Test:** Querying `pagead2.googlesyndication.com` returns `0.0.0.0` (Blocked).
- **Universal Adult Filtering:** Querying `pornhub.com` via router `192.168.1.1` returns `0.0.0.0` (Blocked).
- **Universal Allowlisted Device Filtering:** Querying `pornhub.com` from PC `192.168.1.197` directly to Pi-hole returns `0.0.0.0` (Blocked).
- **Firewall Ruleset:** `fw4 check` and `nft list chain inet fw4 dstnat_lan` confirmed active anti-bypass rules in kernel.

---

## ADR-006: Dedicated Database Tier (`vmbr7` - `10.70.70.0/24`) and Zero-Trust Inter-Bridge Firewall Hardening

- **Date:** 2026-10-24
- **Status:** Approved & Implemented on Hypervisor (`vmbr7` live)
- **Scope:** Extraction of Database and DBBackup containers into a dedicated Proxmox bridge (`vmbr7`), strict directional inter-bridge firewall pinholes on OpenWrt VM, and complete lateral movement containment.

---

### 1. Context & Problem Statement
Under the initial layout defined in ADR-001, both the Central Database (`Database`) and the backup pull job (`DBBackup`) resided inside `vmbr1` (Safe Internal Zone) alongside general application services (Gitea, Immich, NAS, Kiwix, BookStack, n8n).

However, this topology introduced two security limitations:
1. **Lateral Exposure from App Vulnerabilities:** If a web-facing or complex application container on `vmbr1` (e.g. BookStack or a community Docker container) is compromised, the attacker shares the same Layer-2 broadcast domain as the Central Database hosting master credential hashes, Vaultwarden records, and administrative data.
2. **Public-to-Internal Ingress Dilution:** Vaultwarden in `vmbr2` (Public Ingress) requires database connectivity. Opening pinholes into `vmbr1` allows traffic from the public-facing edge into the primary internal storage and application zone.
3. **Database Centralization Goal:** The user requires a centralized database architecture uniting all local self-hosted databases with remote cloud cold-backups (Supabase and Neon) into a single, dedicated data protection zone.

---

### 2. Architectural Decisions & Changes Made

#### 2.1 Creation of Dedicated Database Zone (`vmbr7` - `10.70.70.0/24`)
- **Proxmox Bridge:** Provisioned `vmbr7` on Proxmox host `/etc/network/interfaces` with zero physical ports (`bridge-ports none`).
- **Core Router Interface:** Assigned subnet `10.70.70.0/24` with OpenWrt VM acting as default gateway on `10.70.70.1`.
- **Workloads Hosted in `vmbr7`:**
  - **`Database` (`10.70.70.10`):** Central multi-tenant PostgreSQL 17.12 & Redis 8.0.2 container serving Gitea, Immich, Vaultwarden, n8n, and BookStack.
  - **`DBBackup` (`10.70.70.11`):** Cold-backup sync container running scheduled automated `pg_dump` of local tenant databases and encrypted pull jobs from cloud providers (**Supabase** and **Neon**).

#### 2.2 Strict Zero-Trust Inter-Bridge Firewall Policies
Configured on OpenWrt VM (`openwrt-vm`):
1. **Default Policy for `safe_database` (`vmbr7`):**
   - `input`: `REJECT`
   - `output`: `ACCEPT`
   - `forward`: `REJECT` (Complete isolation by default; all cross-zone traffic is dropped).
2. **Pinhole: Public Ingress (`vmbr2`) $\rightarrow$ Database (`vmbr7`):**
   - Source: `10.20.20.11` (Vaultwarden only)
   - Destination: `10.70.70.10:5432` (PostgreSQL)
   - Action: `ACCEPT`. All other packets from `public_ingress` to `vmbr7` or `vmbr1` are dropped.
3. **Pinhole: Safe Internal (`vmbr1`) $\rightarrow$ Database (`vmbr7`):**
   - Source: `10.10.10.0/24` (Gitea, Immich, n8n, BookStack)
   - Destination: `10.70.70.10` on ports `TCP:5432` (Postgres) and `TCP:6379` (Redis).
   - Action: `ACCEPT`.
4. **Hard Quarantine from Untrusted Zones:**
   - From `vmbr4` (*Arr / P2P), `vmbr5` (DMZ VoIP/Mail), `vmbr6` (Bots), and `vmbr0` (Home LAN / Guest): **HARD REJECT / DROP**. Zero database reachability.
5. **Egress Internet Access:**
   - `Database` engine (`10.70.70.10`): **ZERO direct internet access**.
   - `DBBackup` container (`10.70.70.11`): Pinhole permitted outbound to WAN strictly for HTTPS/TLS database replication to Supabase and Neon endpoints.

---

### 3. Consequences & Impact
- **Three-Tier Architecture:** Establishes classic industry-standard 3-Tier security: Ingress Tier (`vmbr2`) $\rightarrow$ Application Tier (`vmbr1`) $\rightarrow$ Database Tier (`vmbr7`).
- **Data Protection:** A compromise in any single web application container in `vmbr1` or `vmbr2` cannot access the underlying database filesystem or intercept traffic of adjacent services.
- **Zero Drift:** Bridge `vmbr7` is active in the Proxmox kernel and synchronized across all architecture documents, runbooks, and inventory tables.

---

## ADR-007: Authoritative Internal Unicast DNS (.lab) Hierarchy vs. Multicast DNS (mDNS) in Segmented Zero-Trust Architecture

- **Date:** 2026-10-29
- **Status:** Approved & Adopted
- **Scope:** Name resolution strategy across physical home network (`vmbr0`) and virtual segmented bridges (`vmbr1` through `vmbr7`).

---

### 1. Context & Peer Feedback Evaluation
An external architecture review suggested: *"Instead of IPs try using mDNS if it works. One less inventory to manage or you can manage it in your OpenWRT."*

While Multicast DNS (mDNS / Avahi / Bonjour on `.local`) is convenient for flat, single-broadcast-domain consumer networks, we evaluated whether replacing deterministic IP inventory with mDNS is viable for this homelab.

---

### 2. Architectural Analysis: Why mDNS Fails in This Infrastructure

1. **Layer-2 Multicast Boundaries & Routing Isolation:**
   - mDNS operates via link-local multicast over UDP port 5353 (`224.0.0.251` / `ff02::fb`) with a Time-To-Live (TTL) of 1.
   - By RFC standard and kernel design, **Layer-2 multicast packets do not cross Layer-3 routed boundaries or separate Linux bridges** (`vmbr0` through `vmbr7`).
   - Consequently, an LXC in `vmbr1` (Safe Internal) cannot discover or resolve nodes in `vmbr7` (Database) or `vmbr0` (Physical LAN) via mDNS without an active mDNS reflector/repeater daemon running on the router.

2. **Security & Zero-Trust Violation:**
   - Deploying an mDNS reflector across isolated bridges violates the core zero-trust principles established in ADR-001, ADR-003, and ADR-006.
   - Multicast reflection broadcasts service announcements (`_http._tcp`, `_ssh._tcp`, hostnames) promiscuously across all bridged zones. This would leak database, hypervisor, and administrative node metadata into untrusted or low-trust zones (such as `vmbr3` IoT microcontrollers or `vmbr2` public ingress).

3. **Invariance of Core Infrastructure Primitives:**
   - Crucial infrastructure policies cannot bind to dynamic mDNS names:
     - PostgreSQL client authentication (`pg_hba.conf`) requires explicit IP subnets (`10.70.70.0/24`) or static addresses.
     - OpenWrt firewall pinholes and nftables chains operate on Layer-3 IP selectors.
     - Fail2ban `ignoreip` requires immutable CIDR or IP definitions.
     - Physical router DNS upstream forwarding (`strictorder`) requires deterministic IP sockets (`192.168.1.135:53`).
   - Static IP allocation remains the indispensable ground truth for network stability and security auditing.

---

### 3. The Adopted Solution: Internal Authoritative Unicast DNS (`.lab`)

Instead of mDNS, we adopt **Centralized Unicast Local DNS** anchored in OpenWrt (`dnsmasq`) and Pi-hole (`pihole-FTL`) under the dedicated private top-level domain `.lab`:

| Node / Service | Static IP | Canonical FQDN | Zone / Bridge |
| :--- | :--- | :--- | :--- |
| **Physical Router Gateway** | `192.168.1.1` | `router.lab` | `vmbr0` (Home LAN) |
| **Proxmox Hypervisor Host** | `192.168.1.2` | `proxmox.lab` | `vmbr0` (Management) |
| **WAN Controller Dashboard** | `192.168.1.130`| `wan.lab` / `wan-controller.lab` | `vmbr0` (OOB WebUI) |
| **Pi-hole DNS Sinkhole** | `192.168.1.135`| `pihole.lab` | `vmbr0` (DNS OOB) |
| **Main Workstation PC** | `192.168.1.197`| `workstation.lab` / `rubait.lab` | `vmbr0` (Admin LAN) |
| **OpenWrt Core Router VM** | `192.168.1.129`| `vm-router.lab` | Multi-Bridge Core |
| **Public Ingress Reverse Proxy** | `10.20.20.10` | `ingress.lab` | `vmbr2` (Public Ingress) |
| **Vaultwarden Password Vault** | `10.20.20.11` | `vaultwarden.lab` | `vmbr2` (Encrypted HTTPS) |
| **Central Database Engine** | `10.70.70.10` | `db.lab` | `vmbr7` (Postgres / Redis) |
| **Database Backup Sync** | `10.70.70.11` | `dbbackup.lab` | `vmbr7` (Cold Backup Sync) |
| **Safe Internal Reverse Proxy**| `10.10.10.10` | `internal.lab` | `vmbr1` (Safe Apps Tier) |
| **Gitea Source Control** | `10.10.10.15` | `gitea.lab` | `vmbr1` (Safe Internal) |
| **n8n Workflow Automation** | `10.10.10.25` | `n8n.lab` | `vmbr1` (Safe Internal) |
| **Short Link Manager** | `10.10.10.35` | `short.internal.lab` | `vmbr1` (Safe Internal) |
| **Mermaid Diagram Server** | `10.10.10.26` | `mermaid.lab` | `vmbr1` (Safe Internal) |
| **Mosquitto MQTT Broker** | `10.30.30.2` | `mqtt.lab` | `vmbr3` (IoT Zone) |
| **Home Assistant Core** | `10.30.30.5` | `ha.lab` | `vmbr3` (IoT Zone) |

#### Advantages:
1. **Routable Across All Bridges:** Standard unicast DNS queries (UDP/TCP 53) traverse routed firewall pinholes seamlessly without requiring multicast reflection.
2. **Strict Firewall Compliance:** Devices can only query and resolve nodes permitted by firewall policies.
3. **Dual Benefit:** Humans and services use clean human-readable domain names (`https://vaultwarden.lab:8443`, `postgresql://user@db.lab:5432/db`), while the deterministic static IP inventory is preserved.

---

## ADR-008: Split-Horizon DNS with Wildcard Let's Encrypt via DNS-01 for Zero-Leak Internal HTTPS

- **Date:** 2026-10-29
- **Status:** Approved & Implemented
- **Scope:** Internal web service access model, SSL/TLS certificate automation, and dual-layer name resolution strategy across `vmbr0` (Physical LAN) and `vmbr1` (Safe Internal).

---

### 1. Context & Architectural Inquiry
The user proposed accessing homelab services via branded domain names (`https://<service>.snowfox.live`) while keeping them strictly private to the household:
> *"what if we do : https://(anyservice hosted on proxmox but not exposed to public).snowfox.live/ it will work for me because it would return a local ip like 192.168.1.x:port, but for anyone outside my network, they would get nothing. why don't we do that for all our services? is it already done?"*

We evaluated two technical implementation paths to achieve this requirement.

---

### 2. Comparative Technical Evaluation

#### Option A: Naive Public DNS Records Pointing to RFC1918 Private IPs (Rejected)
In this model, Cloudflare public authoritative DNS holds unproxied (DNS-only) A records pointing to internal IPs (e.g. `gitea.snowfox.live` $\rightarrow$ `10.10.10.15`).

**Critical Architectural Flaws:**
1. **DNS Rebinding Defense Dropping Responses:** Modern security resolvers (including OpenWrt `dnsmasq` with `rebind_protection '1'`, Pi-hole, Google DNS, and browser sandboxes) automatically detect and drop public DNS queries resolving to private RFC1918 address space (`10.0.0.0/8`, `192.168.0.0/16`) to prevent cross-origin rebinding exploits. Local users experience intermittent `NXDOMAIN` failures.
2. **Reconnaissance & Topology Leakage:** Public OSINT scrapers (`subfinder`, `crt.sh`, `amass`, `dig`) can enumerate the entire private service inventory, internal IP scheme, and zone topology.
3. **DNS Port Limitation:** Standard DNS records (A/AAAA/CNAME) can only return an IP address, **never a port number** (`:8006`, `:3000`). Accessing `https://pve.snowfox.live` defaults to port 443; without a reverse proxy, connection attempts fail.
4. **Untrusted SSL Warnings:** Private IPs cannot obtain public CA certificates; browsers throw alarming red self-signed security warnings.

#### Option B: Split-Horizon DNS + ACME DNS-01 Wildcard Let's Encrypt (Adopted)
In this model:
1. **Zero Public DNS Exposure:** Public Cloudflare DNS holds zero records for private internal services. External scanners receive `NXDOMAIN`.
2. **Internal DNS Authoritative Override:** Local resolvers (OpenWrt `dnsmasq` and Pi-hole) authoritatively resolve `*.snowfox.live` to the internal reverse proxy (`10.10.10.10`).
3. **Automated ACME DNS-01 Wildcard Certificates:** A valid, globally trusted Let's Encrypt wildcard certificate (`*.snowfox.live` + `snowfox.live`) is issued via Cloudflare API DNS TXT challenge, requiring **zero open inbound ports**.
4. **Internal Reverse Proxy (`nginx-safe` on `10.10.10.10`):** Listens on standard HTTPS port 443 with the wildcard certificate and proxies requests to backend microservices based on SNI `Host` headers.

---

### 3. Decisions & Implementation Blueprint

```
═════════════════════════════════════════════════════════════════════════════════
                  INTERNAL CLIENT (LAN / TAILSCALE / WI-FI)
═════════════════════════════════════════════════════════════════════════════════
                                     │
                  Resolves https://gitea.snowfox.live
                                     │
                                     ▼
                     Local OpenWrt / Pi-hole DNS
                     (Authoritative Split-Horizon)
                     address=/snowfox.live/10.10.10.10
                     rebind_domain=snowfox.live
                                     │
                                     ▼
                ┌─────────────────────────────────────────┐
                │        nginx-safe (LXC 201)             │
                │        IP: 10.10.10.10 (vmbr1)          │
                │  TLS: *.snowfox.live (Let's Encrypt)    │
                │  Port: 443 HTTPS (Standard / Trusted)   │
                └────────────────────┬────────────────────┘
                                     │
         ┌───────────────────────────┼───────────────────────────┐
         │                           │                           │
         ▼                           ▼                           ▼
[ Gitea (10.10.10.15:3000) ]  [ n8n (10.10.10.25:5678) ]  [ Proxmox (192.168.1.2:8006) ]

═════════════════════════════════════════════════════════════════════════════════
                     PUBLIC INTERNET / EXTERNAL SCANNERS
═════════════════════════════════════════════════════════════════════════════════
                                     │
                  Resolves https://gitea.snowfox.live
                                     ▼
                        Cloudflare Public DNS
                                     ▼
                       NXDOMAIN (Zero IP Leakage)
```

1. **Dual DNS Naming Standard:**
   - **Machine-to-Machine / Infrastructure:** Retains internal Unicast `.lab` hierarchy (`pve.lab`, `db.lab`, `router.lab`) per ADR-007.
   - **User-Facing Web Portals:** Resolves via `*.snowfox.live` (`pve.snowfox.live`, `gitea.snowfox.live`, `n8n.snowfox.live`, `short-admin.snowfox.live`) with standard green-padlock HTTPS.
2. **OpenWrt Anti-Rebinding Exception:**
   - Enforce `uci add_list dhcp.@dnsmasq[0].rebind_domain='snowfox.live'` on OpenWrt router to permit local resolution without triggering security drops.
3. **Automated Certificate Lifecycle:**
   - Deploy `certbot` / `acme.sh` with `dns-cloudflare` plugin inside `nginx-safe` (`10.10.10.10`) running bi-monthly cron renewal and Nginx reload hooks.

---

### 4. Production Deployment & Live Status (Verified)

- **Date Live:** 2026-10-29
- **Status:** 🟢 **PRODUCTION VERIFIED & ACTIVE**
- **Public CA Issuer:** `Let's Encrypt (YR1 / Let's Encrypt Authority)`
- **Valid Through:** 2027-01-27
- **IaC Automation:** [`iac/terraform/acme-wildcard`](../iac/terraform/acme-wildcard)

#### Live Verified Internal Endpoints (Zero Warnings):
| Service | Internal Domain | Destination Target | Bridge Zone | Status |
| :--- | :--- | :--- | :--- | :--- |
| **Proxmox Hypervisor** | `https://pve.snowfox.live` | `192.168.1.2:8006` | `vmbr0` (Physical LAN) | 🟢 200 OK (TLS 1.3) |
| **OpenWrt LuCI** | `https://router.snowfox.live` | `https://192.168.1.1:443` | `vmbr0` (Physical LAN) | 🟢 200 OK (TLS 1.3) |
| **Pi-hole OOB** | `https://pihole.snowfox.live` | `http://192.168.1.135:80/admin/` | `vmbr0` (Physical LAN) | 🟢 200 OK (TLS 1.3) |
| **WAN Controller** | `https://wan.snowfox.live` | `http://192.168.1.130:80` | `vmbr0` (Physical LAN) | 🟢 200 OK (TLS 1.3) |
| **Short Link Manager** | `https://short-admin.snowfox.live`| `http://10.10.10.35:8080` | `vmbr1` (Safe Internal) | 🟢 200 OK (TLS 1.3) |
| **n8n Automation Engine** | `https://n8n.snowfox.live` | `http://10.10.10.25:5678` | `vmbr1` (Safe Internal) | 🟢 200 OK (TLS 1.3) |
| **Mermaid Diagram Server** | `https://mermaid.snowfox.live` | `http://10.10.10.26:80` | `vmbr1` (Safe Internal) | 🟢 200 OK (TLS 1.3) |

---

### 5. Engineering Post-Mortem: What, How, Why, Failures & Solves

#### A. The "What, How, and Why" Summary
- **What:** Replaced raw IP/port homelab access with branded Split-Horizon DNS (`*.snowfox.live` $\rightarrow$ `10.10.10.10`) fronted by a hardened Nginx reverse proxy serving a genuine Let's Encrypt Wildcard TLS certificate.
- **How:** Local DNS engines (OpenWrt `dnsmasq` and Pi-hole v6) answer authoritatively for `*.snowfox.live` inside the home network, while Cloudflare public DNS returns `NXDOMAIN`. TLS certificates are requested and renewed automatically via DNS-01 API challenges (Cloudflare TXT records), streaming the certificate into LXC 201 via Terraform.
- **Why:** Delivers standard port 443 HTTPS and trusted green padlocks across all client devices (laptops, phones, tablets) without opening public router ports, without exposing topology to public scanners, and without triggering browser security warnings.

---

#### B. Failures Encountered & Engineering Solutions

#### 1. Failure: Asymmetric TCP Drops on Shared Subnet (`192.168.1.0/24`)
- **Symptoms:** Pings from workstation Wi-Fi (`192.168.1.197`) to `10.10.10.10` succeeded, but HTTP/HTTPS connections timed out during the TCP handshake.
- **Root Cause:** Asymmetric Layer 2 routing. The workstation sent `TCP SYN` to the default gateway router (`192.168.1.1`), which forwarded the packet to the OpenWrt VM router (`192.168.1.129`). The OpenWrt VM routed the packet to LXC 201 (`10.10.10.10`) on `vmbr1`. When LXC 201 replied, OpenWrt VM's return path to `192.168.1.197` bypassed the physical router and went directly to the workstation's Wi-Fi MAC over Layer 2 broadcast domain. Because the physical router never saw the `SYN-ACK`, its conntrack engine flagged the workstation's subsequent `ACK` / data packets as out-of-state and dropped them.
- **Engineering Solution:** Deployed a persistent nftables masquerade rule on the physical router in `/etc/nftables.d/20-proxmox-zones-masq.nft`:
  ```nftables
  chain srcnat_proxmox {
      type nat hook postrouting priority 100; policy accept;
      ip daddr 10.0.0.0/8 oifname "br-lan" masquerade
  }
  ```
  This forces traffic traversing the router toward `10.0.0.0/8` to be SNAT'd to the router's IP, guaranteeing symmetric bidirectional flow through conntrack.

---

#### 2. Failure: RFC 3442 DHCP Option 121 Wiping Out Workstation Default Route
- **Symptoms:** When advertising static routes to `10.0.0.0/8` via DHCP Option 121 (`121,10.0.0.0/8,192.168.1.129`), client devices immediately lost general internet connectivity.
- **Root Cause:** RFC 3442 strictly specifies that if a DHCP client accepts Option 121 (Classless Static Routes), **it MUST ignore DHCP Option 3 (Default Router Gateway)**. Because Option 121 only defined `10.0.0.0/8`, the operating system cleared `0.0.0.0/0 via 192.168.1.1`.
- **Engineering Solution:** Bundled the default route `0.0.0.0/0` directly into Option 121 and Option 249:
  ```bash
  uci set dhcp.lan.dhcp_option='121,0.0.0.0/0,192.168.1.1,10.0.0.0/8,192.168.1.129'
  uci add_list dhcp.lan.dhcp_option='249,0.0.0.0/0,192.168.1.1,10.0.0.0/8,192.168.1.129'
  uci commit dhcp && /etc/init.d/dnsmasq reload
  ```
  Workstations maintain full internet access while dynamically learning the sub-millisecond route to internal Proxmox zones.

---

#### 3. Failure: Pi-hole v6 Drop-In Configs Not Parsed
- **Symptoms:** Split DNS worked when querying OpenWrt (`192.168.1.1`), but failed when querying Pi-hole (`192.168.1.135`).
- **Root Cause:** Pi-hole v6 introduced an embedded configuration engine (`/etc/pihole/pihole.toml`) that defaults `etc_dnsmasq_d = false`, ignoring legacy `/etc/dnsmasq.d/*.conf` files.
- **Engineering Solution:** Enabled drop-in reading in `/etc/pihole/pihole.toml`:
  ```bash
  sed -i 's/etc_dnsmasq_d = false/etc_dnsmasq_d = true/' /etc/pihole/pihole.toml
  systemctl restart pihole-FTL
  ```

---

#### 4. Failure: Self-Signed Certificate Security Warning (`NET::ERR_CERT_AUTHORITY_INVALID`)
- **Symptoms:** Browsers blocked access to `https://pve.snowfox.live` with an invalid authority warning.
- **Root Cause:** Container bootstrap generated a self-signed placeholder certificate (`issuer=CN=*.snowfox.live`) so Nginx could start before public CA verification was completed.
- **Engineering Solution:** Deployed declarative Terraform module [`iac/terraform/acme-wildcard`](../iac/terraform/acme-wildcard) utilizing `vancluever/acme` and Cloudflare DNS-01 API challenges. Let's Encrypt issued a valid wildcard signed by its production root CA, streaming directly to LXC 201 with zero downtime.

---

#### 5. Failure: Cloudflare R2 Object Storage Token vs Management API Token
- **Symptoms:** User saved a token in Bitwarden with S3 credentials (`Access Key ID`, `Secret Access Key`, S3 endpoint); Cloudflare rejected it during zone verification with `code 1000: Invalid API Token`.
- **Root Cause:** The token had been created under the Cloudflare R2 storage dashboard rather than Account/Zone API Tokens. R2 tokens authenticate exclusively against S3/R2 bucket endpoints and lack permissions for DNS, Zones, or Workers.
- **Engineering Solution:** Authenticated using the user's verified Global API Key, programmatically called `POST /user/tokens` to generate a dedicated `Terraform-Homelab-Master` token with exact permissions (`DNS Write`, `Zone Settings Write`, `Firewall Services Write`, `Workers Write`, `Tunnel Write`, `SSL Write`), and synchronized the new token into Bitwarden as `Cloudflare Master Terraform Token`.

---

#### 6. Failure: SSH JumpHost Authentication Failure during Local-Exec
- **Symptoms:** Terraform provisioner local-exec stalled or prompted for password when targeting `root@192.168.1.2`.
- **Root Cause:** `~/.ssh/config` contained `Host proxmox` matching only the alias, not the literal IP address `192.168.1.2`.
- **Engineering Solution:** Expanded `~/.ssh/config` to match both alias and IP:
  ```ssh-config
  Host proxmox 192.168.1.2
      HostName 192.168.1.2
      User root
      IdentityFile ~/.ssh/id_rsa_gemini_codeberg

  Host nginx-safe 10.10.10.10
      HostName 10.10.10.10
      User root
      IdentityFile ~/.ssh/id_rsa_gemini_codeberg
  ```
  Terraform's local-exec streams certificates and triggers `systemctl reload nginx` non-interactively in sub-second time.

---

#### 7. Failure: Tailscale Subnet Router Asymmetric Routing Packet Drops
- **Symptoms:** Remote mobile clients connected to Tailscale could ping internal IP `10.10.10.10`, but HTTPS connections timed out.
- **Root Cause:** Tailscale packets entered via `tailscale0` with source addresses in `100.64.0.0/10` and were routed to `vmbr1`. When LXC 201 replied, its default gateway (`10.10.10.1` OpenWrt VM) received the return packet. OpenWrt treated `100.64.0.0/10` as WAN traffic and routed it out the PPPoE interface rather than back to Proxmox.
- **Engineering Solution:** Deployed source NAT masquerading on the Proxmox host in `/etc/systemd/system/tailscale-proxy-forward.service`:
  ```bash
  iptables -t nat -A POSTROUTING -s 100.64.0.0/10 -j MASQUERADE
  ```
  This ensures containers reply directly to the hypervisor's bridge interface.

---

#### 8. Failure: Mobile Split-DNS Carrier NXDOMAIN Trap
- **Symptoms:** Mobile phone on Tailscale could access raw IP `10.10.10.10:443`, but hostnames like `https://pve.snowfox.live` failed to resolve.
- **Root Cause:** Internal domains have zero public Cloudflare DNS records (anti-scanning privacy). Mobile cellular providers query public DNS and cache `NXDOMAIN`.
- **Engineering Solution:** Forwarded UDP/TCP port 53 on `tailscale0` to Pi-hole (`192.168.1.135:53`), and configured Tailscale MagicDNS with a Restricted Nameserver for `snowfox.live` pointing to `100.127.129.106`.

---

#### 9. Failure: Node.js 20 Engine Rejections (`EBADENGINE`) & Platform Mismatches (`EBADPLATFORM`)
- **Symptoms:** Running `npm install -g n8n` on Debian 13's default Node.js 20.19.2 failed with fatal errors:
  ```
  npm ERR! code EBADENGINE (required: { node: '>=22' })
  npm ERR! notsup Unsupported platform for @napi-rs/canvas-linux-arm64-musl: wanted {"os":"linux","arch":"arm64"}
  ```
- **Root Cause:** Modern n8n packages (LangChain, Azure SDK, Vue 3.5, OpenTelemetry) mandate Node.js >= 22.x, and npm 9 evaluated optional platform binaries strictly.
- **Engineering Solution:** Deployed the official NodeSource Node.js 22.x LTS repository (`22.23.4`) and npm `10.9.9`. Installed with `--legacy-peer-deps` to smoothly resolve the 2,017-package dependency tree.

---

#### 10. Failure: PostgreSQL Multi-Statement Transaction Error in `psql`
- **Symptoms:** Executing user and database creation in a single `psql -c` command aborted:
  `ERROR: CREATE DATABASE cannot run inside a transaction block`.
- **Root Cause:** PostgreSQL executes multiple statements passed to `-c` inside an implicit transaction (`BEGIN ... COMMIT`). `CREATE DATABASE` cannot execute within an active transaction.
- **Engineering Solution:** Executed separate atomic `psql -c` statements for `CREATE ROLE`, `CREATE DATABASE`, and `GRANT ALL PRIVILEGES`.

---

#### 11. Failure: Terraform `bpg/proxmox` Destructive Replacement Trap (`forces replacement` on Import)
- **Symptoms:** Importing live LXC containers into Terraform resulted in `Plan: 3 to add, 0 to change, 3 to destroy` with `forces replacement` on `operating_system.template_file_id`, `unprivileged`, and `initialization.user_account.keys`.
- **Root Cause:** Proxmox VE API does not persist the original OS template path after container creation, so `bpg/proxmox` provider reads `template_file_id` as `null` on import. Comparing this against `var.debian_template` triggers Terraform's immutable attribute replacement logic.
- **Engineering Solution:** Applied defensive `lifecycle` blocks:
  ```hcl
  lifecycle {
    prevent_destroy = true
    ignore_changes = [
      operating_system[0].template_file_id,
      initialization[0].user_account,
      unprivileged,
    ]
  }
  ```
  This transformed the plan to `0 to add, 3 to change (in-place), 0 to destroy`.

---

## ADR-009: Dedicated Native LXC Architecture for Centralized Automation (n8n) and Diagramming (Mermaid) with Zero-Docker Footprint

- **Date:** 2026-11-03
- **Status:** Approved & Implemented
- **Scope:** Execution model, memory optimization, and reverse proxy routing for workflow automation (`n8n.snowfox.live`) and architectural diagramming (`mermaid.snowfox.live`).

---

### 1. Context & Decision Drivers
The user required spinning up **n8n** and **Mermaid Live Editor** with strict architectural constraints:
1. **LXC Isolation without Nested Docker:** Because LXC is already a lightweight Linux container namespace, running Docker inside LXC introduces unnecessary cgroup v2 emulation, storage driver overhead (`overlayfs`/`fuse`), and ~300 MiB of idle RAM waste across containers.
2. **Strictly Non-Public Ingress:** Accessible only via LAN Split-Horizon DNS or Tailscale mesh (`*.snowfox.live`), fronted by `nginx-safe` (`10.10.10.10`).
3. **Multi-Tenant Database Persistence:** n8n state stored in the central PostgreSQL cluster on `db-central` (`10.70.70.10:5432`) across the OpenWrt firewall pinhole.
4. **Declarative Terraform Management:** Fully captured in `iac/terraform/proxmox/`.

---

### 2. Architectural Implementations

#### 2.1 n8n Workflow Automation Hub (LXC 240)
- **Container Specs:** 1 vCPU, 1024 MiB RAM, 8 GB SSD on `local-lvm`, `vmbr1` (`10.10.10.25/24`).
- **Runtime:** Native Node.js 22 LTS (`22.23.4`) installed via NodeSource; n8n installed globally via npm with `--legacy-peer-deps`.
- **Process Management:** Managed via systemd service unit `/etc/systemd/system/n8n.service` under unprivileged system user `n8n`.
- **Database:** PostgreSQL 17 on `db-central` (`10.70.70.10:5432`), database `n8n_db`, role `n8n_user`, SSL enabled (`sslmode=require`).
- **Ingress:** `https://n8n.snowfox.live` via `nginx-safe` with WebSocket upgrade (`Upgrade $http_upgrade`, `Connection "upgrade"`).

#### 2.2 Mermaid Live Editor & Diagram Renderer (LXC 245)
- **Container Specs:** 1 vCPU, 512 MiB RAM, 4 GB SSD on `local-lvm`, `vmbr1` (`10.10.10.26/24`).
- **Runtime:** Native Nginx web server serving compiled SvelteKit Single Page Application (SPA) static files in `/var/www/mermaid`.
- **Memory Footprint:** Resident memory is **< 15 MiB** (vs. ~180 MiB if running containerized Docker daemon).
- **Ingress:** `https://mermaid.snowfox.live` via `nginx-safe` proxying to `http://10.10.10.26:80`.

#### 2.3 Split-Horizon DNS & Tailscale Integration
- Added authoritative DNS entries for `n8n.snowfox.live` and `mermaid.snowfox.live` pointing to `10.10.10.10` in Pi-hole (`192.168.1.135`), physical router (`192.168.1.1`), and OpenWrt VM (`192.168.1.129`).
- Both services inherit encrypted zero-trust Tailscale remote access via the hypervisor's NAT masquerade and MagicDNS configuration.




---

## ADR-010: Activating the Management Bots Zone (`vmbr6`) and Hosting the Downloader Bot in an Unprivileged LXC with Nested Docker

- **Date:** 2026-12-02
- **Status:** Approved & Implemented (torrent stack pending VPN credentials). Follow-ups: `fwd_bots_lan` is **kept** until egress is redesigned (decision 2026-12-02); Terraform `startup` drift fixed in code (apply awaits approval); `bots` zone now in IaC.
- **Scope:** Router wiring of `vmbr6`, isolation model for bots, container privilege model for [Project 16](../projects/16-telegram-downloader-bot/README.md), and how it interacts with Project 09 (bot hub). Build log: [EXP-004](../projects/16-telegram-downloader-bot/experiments/004-downloader-bot-deployment.md).

---

### 1. Context & Decision Drivers
1. ADR-002 reserved `vmbr6` (`10.60.60.0/24`) for bots and ADR-004 created the bridge, but it had **no ports and no router interface**: nothing placed there could reach a gateway.
2. The downloader spec requires a **torrent kill switch** that works by putting the torrent aria2 container in gluetun's network namespace (`network_mode: service:gluetun`). That needs Docker.
3. The bot handles **untrusted URLs** and downloads arbitrary content, so it must not be able to reach any internal zone, even through redirects.
4. ADR-009 set a "zero-Docker LXC" rule for n8n and Mermaid. That rule was scoped to those two services' memory budget and was not meant as a global ban.

---

### 2. Decisions

#### 2.1 `vmbr6` becomes the OpenWrt zone `bots` (default-deny)
- VM 100 gets `net6` on `vmbr6` → `eth6` → `network.bots` `10.60.60.1/24`. Zone `bots`: `input REJECT`, `forward REJECT`, `output ACCEPT`.
- **Allowed:** forwarding `bots → wan`; Pi-hole DNS (`192.168.1.135:53`); ping to the gateway; admin SSH/ping **into** `bots` only from `192.168.1.2` (Proxmox) and `192.168.1.197` (workstation).
- **Blocked:** an explicit `Reject-Bots-To-Private-Nets` rule (RFC1918, `100.64.0.0/10`, `169.254.0.0/16`) sits ahead of the WAN forwarding, so even a redirect to a private address dies at the router. The router, not the application, is the real SSRF backstop because aria2, yt-dlp and gallery-dl follow redirects themselves.
- Rollback material was taken first (router tarball, VM 100 conf).

#### 2.2 Unprivileged LXC with `nesting` + `keyctl` + `/dev/net/tun`
- LXC 255 stays **unprivileged** (host uid 100000+). Docker runs inside it only for gluetun and the torrent aria2.
- This is a **scoped exception** to the ADR-009 zero-Docker preference, justified by the kill-switch requirement. Nothing else in the container uses Docker; the Docker socket is never mounted into any service.
- Trade-off accepted: `keyctl` and a TUN device widen the container's attack surface compared with a plain LXC. Mitigations: unprivileged mapping, `no-new-privileges` in the Docker daemon, the zone isolation above, and the bot running as unprivileged user `dl` under `ProtectSystem=strict`.

#### 2.3 Two separate proxy paths
`[telegram] proxy` applies only to the Telegram client; `[downloads] proxy` is separate and empty by default; proxy environment variables are scrubbed from every downloader subprocess. This prevents downloads from silently riding the Telegram proxy.

#### 2.4 Hub integration via a signed webhook, delivery deferred
The bot already signs events (HMAC-SHA256). Delivery to n8n additionally needs a **dedicated pinhole `bots → 10.10.10.10:443`** (`nginx-safe`) and the Project 09 Phase 2 receiver. The pinhole is deliberately **not** added until the receiver exists, to keep the zone as closed as possible.

#### 2.5 Settings kept outside Terraform
`keyctl` is `root@pam`-only and the provider has no device passthrough, so `features` and `dev0` are applied once with `pct set` and ignored by Terraform.

---

### 3. Consequences & Known Risks
- **Decision (2026-12-02): keep `fwd_bots_lan`.** The live router has a `bots → lan` zone forwarding, neutralised by the private-nets reject rule (verified by probing). Two earlier attempts to remove it broke the container's internet and were rolled back, so it stays until egress (including the Pi-hole DNS path) is redesigned. Reordering or deleting the reject rule would expose the home LAN, so its position is now enforced by a unit test (`iac/tests/test_firewall_bots.py`) and by the IaC render order.
- **Resolved in code (2026-12-02): Terraform drift.** `startup` blocks are declared for the five containers; `terraform plan` shows no resource changes. `apply` has not been run and still needs approval.
- **Done (2026-12-02): router IaC.** The `bots` network, zone and rules are defined in `iac/firewall_bots.py` and applied by `iac/tasks/router_vm_openwrt.py` (role `virtual_router`, OpenWrt VM 100). A golden-file test pins the render to the live router; `iac/bots-fw-check.sh` reports drift read-only. The VM's other zones are still not in IaC.
- **Done: hub delivery** (pinhole above plus the n8n receiver, verified 2026-12-02).
- `eth6` is now taken by `bots`; the USB fiber dongle's device name must be re-checked when it is plugged in (noted in `inventory.md`).

### Addendum (2026-12-02): Hub Pinhole `bots → nginx-safe:443`

- **Decision:** Add exactly one rule, `Allow-Bots-To-Nginx-Safe-HTTPS`: `10.60.60.10` (downloader bot) → `10.10.10.10:443` (`nginx-safe`), `tcp`, zone `bots → safe_internal`, placed **above** `Reject-Bots-To-Private-Nets`. It exists so the bot can deliver HMAC-signed alerts to `https://n8n.snowfox.live/webhook/notify` (Project 09 Phase 2). `fwd_bots_lan` and `fwd_bots_wan` are unchanged.
- **Why this shape:** single source IP, single destination, single port; the rest of `10.10.10.0/24`, `vmbr7` and the home LAN stay unreachable. Verified from inside the container: allowed path HTTP 200 (verified TLS); `10.10.10.10:80`, `10.10.10.25:5678`, `10.10.10.35:8080` and `10.70.70.10:5432` refused; internet egress unchanged.
- **Residual risk:** the n8n vhost on `nginx-safe` proxies all of `/`, so a compromised bot container can reach the n8n **login page**, not just the webhook. Mitigation to consider: an nginx `location` that only allows `10.60.60.10` to `/webhook/notify`.
- **IaC:** the `bots` zone and this rule are now declared in `iac/firewall_bots.py` (`pinhole_bots_hub`, above the reject rule, enforced by test). The live router already matched; the first pyinfra run is expected to be a no-op (backup of the pre-pinhole config: `/etc/config/firewall.bak-pre-hubpinhole`).
