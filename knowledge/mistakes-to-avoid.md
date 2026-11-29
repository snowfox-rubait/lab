# 🧠 Mistakes to Avoid (Lessons Learned)

> **Purpose:** Living catalog of architectural, networking, and system configuration pitfalls encountered across our homelab experiments. Review before designing new network topologies or provisioning services.

---

### 1. Networking & Multi-Router Topologies

#### ❌ Running multiple DHCP servers on the same broadcast domain
- **Problem:** When two routers connect to the same switch or VLAN with DHCP active, clients randomly pick whoever replies first, causing split-brain routing and unstable IP assignment.
- **Rule:** Never enable DHCP on more than one device per broadcast domain. If connecting a secondary router via its LAN/uplink interface, always set `dhcp.<interface>.ignore='1'`.

#### ❌ Forgetting DNS Rebind Protection for Custom Apex Domains
- **Problem:** Resolving local IPs (e.g. `192.168.1.x`) via a public domain name like `*.snowfox.live` gets dropped by OpenWrt/dnsmasq by default due to DNS rebind protection.
- **Fix:** Always add `list rebind_domain 'snowfox.live'` in `/etc/config/dhcp`.

#### ❌ Pushing DHCP Option 121 without Explicit Default Route (`0.0.0.0/0`)
- **Problem:** RFC 3442 mandates that when DHCP Option 121 (Classless Static Routes) is provided, client operating systems MUST ignore DHCP Option 3 (Router default gateway). If a router advertises only internal routes (e.g., `121,10.0.0.0/8,192.168.1.129`), clients delete their default gateway (`0.0.0.0/0 via 192.168.1.1`), completely dropping all general internet connectivity.
- **Fix:** Always bundle the default gateway into Option 121: `121,0.0.0.0/0,192.168.1.1,10.0.0.0/8,192.168.1.129` (and mirror in Option 249 for legacy Windows).

#### ❌ Permitting Asymmetric Layer 2 Return Paths Across Subnet Routers
- **Problem:** When two routers share a LAN (e.g. physical router `192.168.1.1` and Proxmox OpenWrt VM `192.168.1.129`), client packets to internal zones traverse the physical router, but return packets from the VM bypass the physical router and go straight to the client MAC over Layer 2. The physical router never sees the TCP `SYN-ACK`, marks subsequent client `ACK` packets as invalid/out-of-state, and drops all TCP sessions.
- **Fix:** Add a persistent nftables masquerade rule on the physical router (`ip daddr 10.0.0.0/8 oifname "br-lan" masquerade` in `/etc/nftables.d/20-proxmox-zones-masq.nft`) to force symmetrical conntrack tracking.

#### ❌ Assuming Layer 3 Firewall Rules Filter Intra-Subnet (Same-Bridge) Traffic
- **Problem:** Attempting to isolate devices sharing the same broadcast domain and subnet (e.g., IoT microcontrollers at `10.30.30.10` and Mosquitto broker at `10.30.30.2` on `vmbr3`) using router forward rules (like `Allow-IoT-MQTT-Mosquitto` in OpenWrt firewall). Because same-subnet east-west frames switch directly across Layer 2 bridge ports, packets never traverse the router's Layer 3 forward chains or routing table.
- **Fix:** Enforce isolation at Layer 2:
  1. For Wi-Fi clients, enable BSSID client isolation (`option isolate '1'`) on the wireless AP (Archer C6).
  2. For virtual machines and containers on Proxmox bridges, enable the Proxmox firewall (`pve-firewall` / `ebtables`) per interface, or segment endpoints into distinct VLANs / routed subnets.


---

### 2. Proxmox & Virtualization

#### ❌ Relying on default systemd lid actions on laptop servers
- **Problem:** Laptops used as headless hypervisors will suspend when the lid is closed or when AC power fluctuates.
- **Fix:** Both `HandleLidSwitch=ignore` in `/etc/systemd/logind.conf.d/` AND masking `sleep.target`, `suspend.target`, `hibernate.target`, `hybrid-sleep.target` are required.

#### ❌ Binding USB devices by bus/port number instead of Vendor:Product ID
- **Problem:** If a USB Ethernet dongle or serial adapter is plugged into a different USB port, the VM fails to capture it or boots without the device.
- **Fix:** Always pass through USB by persistent vendor and product ID (`host=XXXX:YYYY`), e.g., `qm set 100 --usb0 host=35b5:3500`.

#### ❌ Hard-wiring physical interface names in bridge ports before verifying existence
- **Problem:** Adding missing network cards to `/etc/network/interfaces` bridge-ports causes `ifreload -a` to fail.
- **Fix:** Always verify present interfaces with `ip -brief link` first.

---

### 3. DNS Filtering, Sinkholes & Parental Controls

#### ❌ Advertising multiple DNS servers directly via DHCP to client devices
- **Problem:** Client operating systems (Windows, Android, iOS) do not treat DHCP-advertised DNS servers as strict primary and secondary. Instead, they query them concurrently or round-robin. If an unfiltered secondary DNS is announced via DHCP, filtered queries leak and bypass blocking entirely.
- **Fix:** Advertise **only** the local physical router's IP (`192.168.1.1`) via DHCP, and let the router manage sequential upstream forwarding (`strictorder '1'`).

#### ❌ Hosting large adblock lists natively on low-RAM embedded routers
- **Problem:** Running memory-heavy blocklists (e.g., 150k+ domains) natively on a 128MB RAM embedded router (such as Archer C6) consumes system memory, triggers kernel OOM reaper, and crashes MediaTek MT7603E wireless drivers.
- **Fix:** Offload all heavy DNS filtering to a dedicated hypervisor LXC container (Pi-hole on `vmbr0`), using the physical router strictly as a fast caching forwarder.

#### ❌ Omitting DNS anti-bypass firewall interception
- **Problem:** Tech-savvy users, guest devices, or smart TVs can bypass network-wide parental controls simply by hardcoding static DNS (`8.8.8.8` or `1.1.1.1`) in network settings or turning on Android "Private DNS" (DoT port 853).
- **Fix:** Configure `fw4` / nftables to transparently intercept port 53 (DNAT redirect to local router) and hard-reject port 853 for non-allowlisted devices.

#### ❌ Assuming port-level DNS rules provide absolute 100% prevention
- **Problem:** Port 53 DNAT and Port 853 rejection provide strong **DNS bypass resistance**, but do not stop DNS-over-HTTPS (DoH on port 443) or MAC spoofing.
- **Fix:** Block the Firefox DoH canary domain (`use-application-dns.net`), drop known DoH bootstrap IPs, and recognize that MAC allowlists are operational heuristics that require disabling MAC randomization on client devices.

---

### 4. API Design & Web Management Services

#### ❌ Exposing state-changing infrastructure APIs via unauthenticated HTTP GET
- **Problem:** Writing endpoints like `GET /api/set?mode=...` without authentication allows any device on the LAN (or an untrusted website triggering a cross-site image load `<img src="http://192.168.1.130/api/set?mode=2">`) to execute a CSRF attack and flip physical router WAN modes.
- **Fix:** State mutations must strictly require **HTTP POST**, enforce source IP allowlists (e.g. administrator workstation and hypervisor host only), and validate request payloads.

---

### 5. IP Address Planning & Subnet Allocation

#### ❌ Overlapping IP assignments between server daemons and client static leases
- **Problem:** Assigning the same IP (e.g. `10.30.30.10`) to both a central server (Mosquitto MQTT broker) and a DHCP client device (ESP32) creates an immediate ARP collision and breaks network routing.
- **Fix:** Always maintain a single authoritative IP allocation table per subnet: reserve low IPs (`.2`–`.9`) for infrastructure daemons, middle IPs (`.10`–`.49`) for static client leases, and upper blocks (`.100`–`.200`) for dynamic DHCP pools.

---

### 6. Router Automation, Cron & Maintenance

#### ❌ Scheduling bare `/sbin/reboot` in OpenWrt cron without uptime guards
- **Problem:** Embedded consumer routers lack real-time clock (RTC) batteries. During boot, OpenWrt restores time from the newest file in `/etc` via `sysfixtime`. If a cron reboot triggers at `16:00:00`, the router reboots in ~30 seconds; if the clock has not stepped past `16:00:59` (or is temporarily restored to an earlier timestamp before NTP syncs), `crond` evaluates the matching rule again and reboots immediately. This triggers an infinite reboot loop that lasts tens of minutes.
- **Fix:** Never invoke bare `/sbin/reboot` in cron. Always gate automated reboots through a wrapper script (e.g., `/usr/bin/safe-reboot`) that verifies `cut -d. -f1 /proc/uptime` is $\ge$ 600s (10 minutes) and sleeps 60 seconds across the scheduled minute boundary before issuing reboot.

---

### 7. Database Migration & Inter-Container Networking

#### ❌ Importing SQLite data into PostgreSQL with integer booleans or unmigrated schemas
- **Problem:** SQLite stores booleans as integer `0`/`1`, while PostgreSQL strictly enforces boolean types (`true`/`false`). Furthermore, pre-creating tables via external tools like `pgloader` bypasses Diesel migration registry (`__diesel_schema_migrations`), leading to startup panics.
- **Fix:** Allow the application to execute native migrations against an empty database first, then insert data rows using dynamic Python schema type-casting under `session_replication_role = 'replica'`.

#### ❌ Neglecting routed/masqueraded gateway IP in `pg_hba.conf`
- **Problem:** When containers communicate across OpenWrt VM bridges (e.g., `vmbr2` $\rightarrow$ `vmbr7`), the OpenWrt router firewall masquerades the traffic with source IP `10.70.70.1`. If PostgreSQL's `pg_hba.conf` is locked down to only accept the originating container IP `10.20.20.11/32`, connections are rejected with `FATAL: no pg_hba.conf entry for host "10.70.70.1"`.
- **Fix:** Always authorize the routed gateway subnet in `pg_hba.conf` (`10.70.70.0/24`).

---

### 8. Cloudflare, Edge Security & ACME TLS Automation

#### ❌ Confusing Cloudflare R2 Storage Tokens with Account / DNS Management Tokens
- **Problem:** Generating a token under the Cloudflare R2 dashboard produces an S3-compatible bucket token (`Access Key ID`, `Secret Access Key`, `cfat_...`). Using this token in Terraform or ACME certbot for DNS verification fails immediately with `Invalid API Token (code 1000)`.
- **Fix:** Management tokens for Terraform and ACME DNS-01 verification MUST be generated under **User Profile $\rightarrow$ API Tokens** with permissions for `Zone:DNS:Edit` and `Zone:Settings:Edit`, or generated programmatically via the Cloudflare API (`POST /user/tokens`).

#### ❌ Relying on Self-Signed Certificates for Internal Portals
- **Problem:** Self-signed certificates cause persistent browser warning screens (`NET::ERR_CERT_AUTHORITY_INVALID`), break browser extensions, and disrupt WebSocket communication (e.g. Proxmox NoVNC console).
- **Fix:** Automate genuine Let's Encrypt Wildcard certificates (`*.snowfox.live`) using DNS-01 API TXT record validation. Because validation occurs entirely over the Cloudflare DNS API, zero public ports need to be forwarded or exposed to the internet.

#### ❌ Assuming Internal Domain Access on Home Wi-Fi Implies Public Internet Exposure
- **Problem:** Testing an internal branded domain (e.g. `https://n8n.snowfox.live`, `https://mermaid.snowfox.live`) without Tailscale on a home PC or phone and assuming it is accidentally exposed to the public internet because it loaded.
- **Fix:** Understand the Split-Horizon DNS boundary. Home routers and Pi-hole intercept queries for `*.snowfox.live` locally and route directly to `10.10.10.10` over LAN. Public DNS resolvers (1.1.1.1, 8.8.8.8) return `NXDOMAIN`. To verify true public internet isolation, query external DNS (`dig @1.1.1.1 n8n.snowfox.live` or `curl -I` from cellular data with Wi-Fi and Tailscale turned OFF).
