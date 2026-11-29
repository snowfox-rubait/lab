
# ⚠️ Common Hardware, Driver & Network Troubles

> **Scope:** Known quirks, firmware crash patterns, and quick recovery triggers across homelab nodes.

---

## 📶 MediaTek Wi-Fi MCU Firmware Crash (Archer C6 v3 / MT7603E & MT7615E)

### Symptoms:
- 2.4 GHz Wi-Fi SSID disappears completely.
- 5 GHz Wi-Fi may broadcast but rejects new client associations.
- LuCI Web interface hangs indefinitely (HTTP 307 redirect loop or timeout).
- SSH works, but load average spikes to $\approx 4.0$.
- In `top` or `ps`, `hostapd` is stuck in unkillable kernel sleep state `D` (Disk/Hardware wait).
- In `dmesg`: `mt7603e 0000:01:00.0: MCU message 11 (seq 2) timed out` followed by flood of `hostapd: handle_probe_req: send failed`.

### Root Cause:
The MediaTek MT7603E wireless PCIe chip's on-die MCU microcontroller locked up. Because `hostapd` issued an ioctl to the dead radio driver, it entered an unkillable uninterruptible kernel sleep (`TASK_UNINTERRUPTIBLE` / `D`), blocking `ubus` calls. LuCI calls `ubus` to fetch wireless status, causing uHTTPd CGI requests to hang forever.

### Resolution:
Because the MCU lockup is in hardware/kernel driver state, standard `service network restart` or `wifi up` cannot unwedge the PCIe bus.
Trigger a hardware reboot from SSH:
```bash
sync && echo b > /proc/sysrq-trigger
```
Upon reboot, the PCIe reset initializes the MT7603E/MT7615E firmware cleanly, restoring both `Rubait` (2.4 GHz), `Rubait_5G`, and LuCI.

---

## 🔁 OpenWrt Scheduled Cron Reboot Loop (RTC / sysfixtime Skew)

### Symptoms:
- Router reboots continuously at the scheduled cron time (e.g., at 16:00:00).
- Ethernet link flaps down and up repeatedly every ~40–60 seconds for multiple cycles (up to 30–40 minutes).
- Proxmox kernel log reports: `enp12s0: Link is Down` followed by `Link is Up` in rapid succession.
- Syslog shows: `cron.err crond: time disparity of X minutes detected`.

### Root Cause:
1. **No Battery-Backed RTC:** Embedded consumer routers like TP-Link Archer C6 v3 do not have a real-time clock (RTC) chip.
2. **`sysfixtime` Initial Clock Guess:** During boot (`/etc/init.d/sysfixtime`), OpenWrt sets the system clock to the timestamp of the newest file found under `/etc` (e.g., `15:42`).
3. **Reboot Loop Window:** When the cron trigger `0 4,16 * * * /sbin/reboot` fired at `16:00:00`, the router rebooted (~25-35s boot time). Upon boot, before WAN/PPPoE was up and NTP could contact upstream time servers, the clock temporarily restored to `15:42` (or remained inside the `16:00` minute). Once NTP or `sysfixtime` stepped the clock, or while the clock traversed the target minute, crond matched `minute 0, hour 16` again and immediately issued another `/sbin/reboot`.
4. This cycle repeated on every boot until NTP stepped past `16:00:59` before `crond` could evaluate the rule, or until the network stabilized enough to step to `16:43`.

### Prevention & Resolution:
Never invoke bare `/sbin/reboot` in an OpenWrt cron job. Always protect scheduled reboots with an uptime threshold guard script (`/usr/bin/safe-reboot`):
```bash
#!/bin/sh
UPTIME=$(cut -d. -f1 /proc/uptime)
# Abort if router has been up for less than 10 minutes (600s)
if [ "${UPTIME:-0}" -lt 600 ]; then
    logger -t safe-reboot "Aborting scheduled reboot: system uptime is only ${UPTIME}s (< 600s)."
    exit 1
fi
logger -t safe-reboot "Scheduled reboot proceeding (uptime: ${UPTIME}s)..."
sleep 60
/sbin/reboot
```
In crontab (`/etc/crontabs/root`), use:
```crontab
0 4,16 * * * /usr/bin/safe-reboot
```

---

## 🕳️ Pi-hole v6 FTL Web Server & REST API Architecture (`400 Bad Request`)

### Symptoms:
- Accessing `https://pihole.snowfox.live/` displays a broken login page or logs: `400 Bad Request: {"error":{"key":"bad_request","message":"Bad request","hint":"The API is hosted at pi.hole/api, not pi.hole/admin/api"}}`.
- Authentication calls to `/api/auth` or status probes to `/api/info/login` fail with HTTP 400.

### Root Cause:
In Pi-hole v5, the admin web UI was hosted by Lighttpd with all assets and endpoints scoped under `/admin/`. In Pi-hole v6, `pihole-FTL` embeds its own lightweight web server listening directly on port 80:
- Web UI assets reside at `/admin/` (e.g., `/admin/login`, `/admin/queries`).
- All REST API endpoints reside directly at `/api/` (e.g., `/api/info/login`, `/api/auth`).
An Nginx reverse proxy configured with `location / { proxy_pass http://192.168.1.135:80/admin/; }` rewritten `/api/*` into `/admin/api/*`, which `pihole-FTL` explicitly rejects.

### Resolution:
In [`nginx-safe.conf`](../projects/02-per-zone-nginx-proxies/nginx-safe.conf), separate the root URL redirect from path proxying:
```nginx
server {
    listen 443 ssl;
    listen [::]:443 ssl;
    server_name pihole.snowfox.live;

    # Exact root redirects to /admin/
    location = / {
        return 301 https://$host/admin/;
    }

    # Proxy all paths preserving original URIs (/admin/ and /api/)
    location / {
        proxy_pass http://192.168.1.135:80;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

---

## ⚠️ Proxmox LXC Terraform Provider In-Place Replacement Hazard

### Symptoms:
- Running `terraform plan` or `terraform apply` on existing containers (e.g., `proxmox_virtual_environment_container.nginx_safe`) plans a destructive action: `-/+ destroy and then create replacement`.

### Root Cause:
In the `bpg/proxmox` provider (`v0.66+`), modifying or importing container attributes such as `operating_system.template_file_id`, `unprivileged`, or `user_account.keys` are marked as immutable and force full resource destruction and replacement (`forces replacement`). Running a blanket `terraform apply` will destroy production containers, wiping custom configurations and certificates.

### Prevention & Resolution:
1. Always inspect plans carefully for `-/+ destroy and then create replacement`.
2. Use resource targeting when provisioning new containers:
   ```bash
   terraform apply -target=proxmox_virtual_environment_container.short_manager
   ```
3. If an existing live container was imported and triggers replacement warnings, remove it from Terraform state until lifecycle blocks (`ignore_changes`) are properly established:
   ```bash
   terraform state rm proxmox_virtual_environment_container.nginx_safe
   ```

---

## 🔗 Short Link Manager Split Architecture & Cloudflare Worker Resolution Error

### Symptoms:
- Accessing `https://short-admin.snowfox.live/` displays an alert:
  `Failed to reach Cloudflare Worker: <urlopen error [Errno -2] Name or service not known>`.

### Architecture Clarification:
The shortener platform utilizes a dual-tier security architecture:
1. **`short-admin.snowfox.live` (Tier 2 - Private Management)**:
   - Hosted on Proxmox LXC 225 (`10.10.10.35:8080`) in the **Safe Internal Zone (`vmbr1`)**.
   - Zero inbound public access; accessed strictly via local Split-Horizon DNS / Tailscale.
   - Used by the lab administrator to generate short links and view registry tables.
2. **`short.snowfox.live` (Tier 1 - Public Redirection Edge)**:
   - Hosted globally on **Cloudflare Workers + Cloudflare KV** with a strict Bangladesh (`BD`) geo-fence.
   - Resolves publicly to Cloudflare Anycast IPs for 24/7/365 redirection (<15ms latency).

### Root Cause:
When opening the private admin UI (`short-admin.snowfox.live`), `app.py` triggers an outbound background call to `https://short.snowfox.live/api/links` to synchronize the link registry. If the Cloudflare Worker and custom domain route have not yet been deployed to Cloudflare via `wrangler`, the domain `short.snowfox.live` does not exist in DNS, triggering Python's `[Errno -2] Name or service not known`.

### Resolution:
Deploy the Cloudflare Worker and KV binding in [`projects/13-personal-url-shortener/worker/`](../projects/13-personal-url-shortener/worker/) using Wrangler (`wrangler deploy`) or Terraform. Once the worker is deployed and bound to `short.snowfox.live`, the private admin dashboard synchronizes seamlessly.

---

## ⏱️ Proxmox ThinkPad Midnight Auto-Shutdown Loop (`power-manager.sh`)

### Symptoms:
- Powering on the Proxmox ThinkPad laptop between 00:00 and 00:15 causes it to automatically shut down within 2 minutes.
- SSH sessions receive broadcast warnings: `The system will power off in 2 minutes!` and `/run/nologin` prevents new logins.

### Root Cause:
The nightly power-saving cron script (`/usr/local/bin/power-manager.sh`) executes every 2 minutes via crontab:
`*/2 * * * * /usr/local/bin/power-manager.sh`
The script checks if the local time is within the shutdown window (`CURRENT_HOUR == 0 && CURRENT_MIN <= 15`). If booted during this window, it immediately executes `shutdown -h +2`.

### Resolution:
1. If booted during the window for maintenance, immediately cancel the pending shutdown and remove the nologin lock:
   ```bash
   shutdown -c && rm -f /run/nologin
   ```
2. In `power-manager.sh`, an uptime guard ensures the machine will not trigger auto-shutdown if it has been booted for less than 15 minutes:
   ```bash
   UPTIME_MINS=$(awk '{print int($1/60)}' /proc/uptime)
   if [ "$UPTIME_MINS" -lt 15 ]; then
       logger -t power-manager "Boot grace period active (${UPTIME_MINS}m < 15m); skipping scheduled shutdown."
       exit 0
   fi
   ```

---

## 🛡️ WAN Controller (`wan.snowfox.live`) Host/Origin & NAT Allowlist

### Symptoms:
- Invoking `POST /api/set` on `https://wan.snowfox.live` returns `403 Forbidden`.

### Root Cause:
Two separate security layers rejected the request:
1. **Nginx Client IP Allowlist on LXC 200**:
   Requests originating from `vmbr1` (`10.10.10.0/24`) pass through OpenWrt VM 100 which NATs the traffic to its WAN IP `192.168.1.129`. Because `192.168.1.129` was omitted from `/etc/nginx/sites-available/wan-controller.conf`, Nginx dropped the connection with 403 Forbidden.
2. **Application Host/Origin Validation in `/opt/app.py`**:
   The backend daemon verified `ALLOWED_HOSTS = {"192.168.1.130", "127.0.0.1", "localhost", "wan.lab"}`. Requests routed via `wan.snowfox.live` passed `Host: wan.snowfox.live`, causing `app.py` to reject the request.

### Resolution:
1. Add OpenWrt VM NAT IP (`192.168.1.129`) to Nginx allowlist on LXC 200:
   `allow 192.168.1.129;`
2. Add `wan.snowfox.live` to `ALLOWED_HOSTS` in `/opt/app.py`:
   `ALLOWED_HOSTS = {"192.168.1.130", "127.0.0.1", "localhost", "wan.snowfox.live", "wan.lab"}`

---

## 📦 Cloudflare Workers KV Metadata Limit Trap (`413 Payload Too Large`)

### Symptoms:
- Creating or shortening a URL in [`projects/13-personal-url-shortener`](file:///home/test/Documents/Obsidian Vault/lab/projects/13-personal-url-shortener/README.md) fails with:
  `Failed to process request (KV PUT failed: 413 Payload Too Large)`.
- Occurs primarily when shortening URLs containing long query strings, affiliate tags, tracking parameters, or session tokens (length > ~400–500 characters).

### Root Cause:
In Cloudflare Workers KV:
- The **value** stored against a key can be up to **25 MiB**.
- The **metadata** object attached via `env.SHORT_LINKS.put(slug, destination, { metadata })` has an inviolable hard cap of **1024 bytes (1 KiB)** after JSON serialization.
When `destination` was duplicated inside `metadata` to avoid N+1 lookups during `/api/list`, any long destination URL caused `JSON.stringify(metadata)` to exceed 1024 bytes. Cloudflare Worker runtime immediately aborted the `put()` operation with HTTP 413.

### Resolution:
1. In `worker.js`, separate full storage from registry metadata previews:
   ```javascript
   const isTruncated = destination.length > 400;
   const metadata = {
     title: title ? String(title).slice(0, 100) : "",
     destination: isTruncated ? destination.slice(0, 400) : destination,
     truncated: isTruncated,
     created_at: new Date().toISOString(),
     clicks: 0
   };

   // Store full destination in the 25 MiB KV value without loss
   await env.SHORT_LINKS.put(slug, destination, { metadata });
   ```
2. In `/api/list`, lazy-load the untruncated value from KV only if `meta.truncated === true`:
   ```javascript
   let destinationUrl = meta.destination || "";
   if (meta.truncated || !destinationUrl) {
     destinationUrl = (await env.SHORT_LINKS.get(key.name)) || destinationUrl;
   }
   ```
3. Deploy updated script via Terraform in `iac/terraform/cloudflare/`.

---

## 🥷 Nginx Stealth `404 Not Found` Mapping for Protected Administrative Endpoints

### Symptoms:
- Attempting to mask a protected endpoint (like `vault.snowfox.live/admin`) by adding `error_page 403 =404;` results in Nginx returning `HTTP/1.1 302 Moved Temporarily` redirecting to the literal URI `=404`.
- Automated port scanners or directory fuzzers receive `403 Forbidden`, confirming the admin panel exists.

### Root Cause:
In Nginx configuration syntax, `error_page 403 =404;` without a URI parameter is parsed as redirecting to a location named `=404`. To return a true HTTP 404 response body without an external HTTP redirect hop, Nginx requires a named location handler.

### Resolution:
Define an internal named location `@notfound` and reference it in `error_page`:
```nginx
location @notfound {
    return 404 "404 Not Found\n";
}

location /admin {
    error_page 403 =404 @notfound;
    allow 192.168.1.197;    # Workstation PC
    allow 10.10.10.0/24;     # Internal management tier
    deny all;                # Deny all external tunnel connections (returns stealth 404)

    proxy_pass https://10.20.20.11:8443;
    ...
}
```
Unauthorized external visitors connecting via Cloudflare Tunnel receive a clean `404 Not Found` (zero information disclosure), while authorized local subnets pass through to Vaultwarden.

---

## 🌐 Tailscale Subnet Router Asymmetric Routing & Mobile Split-DNS Traps

### Symptoms:
- Tailscale connects successfully on remote phones or laptops (`100.x.y.z` is reachable, green in app).
- Accessing internal services via domain (`https://pve.snowfox.live`, `https://short-admin.snowfox.live`) fails with `DNS_PROBE_FINISHED_NXDOMAIN` or `ERR_NAME_NOT_RESOLVED`.
- Accessing internal services via IP (`http://10.10.10.10` or `http://10.10.10.35:8080`) hangs and times out despite routes being approved in the admin console.

### Root Causes:
1. **Asymmetric Routing Across Virtual Bridges:**
   When the subnet router (Proxmox host) forwards incoming WireGuard packets from `tailscale0` (`100.64.0.0/10`) to containers in `vmbr1` (`10.10.10.10`), the packets retain their Tailscale CGNAT source IP (`100.x.y.z`). When `10.10.10.10` generates a reply, its local routing table directs traffic to its default gateway (`10.10.10.1` / OpenWrt VM 100). Because OpenWrt does not host the Tailscale interface, it forwards the `100.x.y.z` packet out to the WAN / ISP PPPoE gateway, where it is silently dropped by upstream routing filters.
2. **Private Split-Horizon DNS vs. Cellular Resolvers:**
   Per ADR-008, private internal services (`pve.snowfox.live`, `short-admin.snowfox.live`, `pihole.snowfox.live`) do not exist in public Cloudflare DNS. A mobile phone on cellular or external Wi-Fi queries default public resolvers (8.8.8.8 or mobile carrier) and immediately receives `NXDOMAIN`.
3. **Client Subnet Route Acceptance:**
   The Tailscale mobile app does not route advertised RFC1918 subnets (`10.10.10.0/24`, `192.168.1.0/24`) unless the client toggle **"Use Tailscale subnets"** is explicitly enabled in app settings.

### Resolution:
1. **Configure NAT Masquerade & Connection Tracking on Subnet Router:**
   On the Proxmox host, masquerade traffic originating from the Tailscale mesh when routed to local bridges:
   ```bash
   iptables -t nat -A POSTROUTING -s 100.64.0.0/10 -j MASQUERADE
   iptables -A FORWARD -s 100.64.0.0/10 -j ACCEPT
   iptables -A FORWARD -d 100.64.0.0/10 -m state --state RELATED,ESTABLISHED -j ACCEPT
   ```
   This ensures target containers send reply packets directly back to the Proxmox host IP on the bridge, resolving asymmetric routing.
2. **Transparent Safe Zone Proxy Forwarding (`tailscale-proxy-forward.service`):**
   Forward HTTP (:80) and HTTPS (:443) arriving on `tailscale0` directly to `nginx-safe` (`10.10.10.10`):
   ```bash
   iptables -t nat -A PREROUTING -i tailscale0 -p tcp --dport 80 -j DNAT --to-destination 10.10.10.10:80
   iptables -t nat -A PREROUTING -i tailscale0 -p tcp --dport 443 -j DNAT --to-destination 10.10.10.10:443
   ```
   Clients can connect either directly via subnet IP (`10.10.10.10`) or via the gateway's Tailscale IP (`100.127.129.106`).
3. **Forward Mesh DNS on Port 53 to Pi-hole:**
   Forward port 53 (UDP & TCP) on `tailscale0` to Pi-hole OOB (`192.168.1.135:53`):
   ```bash
   iptables -t nat -A PREROUTING -i tailscale0 -p udp --dport 53 -j DNAT --to-destination 192.168.1.135:53
   iptables -t nat -A PREROUTING -i tailscale0 -p tcp --dport 53 -j DNAT --to-destination 192.168.1.135:53
   ```
4. **Tailscale MagicDNS Restricted Nameserver:**
   In [Tailscale Admin Console $\rightarrow$ DNS](https://login.tailscale.com/admin/dns), add a **Custom Nameserver** pointing to `100.127.129.106`, toggled with **"Restrict to search domain"** set to `snowfox.live`.
5. **Client Toggle:**
   In the mobile Tailscale app settings, toggle **"Use Tailscale subnets"** to **ON**.

---

## 🏰 Why Can I Access Private Services (`*.snowfox.live`) Without Tailscale? (Split-Horizon DNS vs. Tailscale Mesh)

### The Confusion:
*"I turned off Tailscale on my phone/laptop, but I can still open `https://n8n.snowfox.live`, `https://short-admin.snowfox.live`, and `https://mermaid.snowfox.live`! Does this mean my private services are publicly exposed to anyone on the internet?"*

### The Reality:
**No. None of your private services are exposed to the internet.**

Your homelab uses **Split-Horizon DNS** (documented in [ADR-008](architecture-decisions.md#444)):

```
═════════════════════════════════════════════════════════════════════════════════════
                                WHERE ARE YOU CONNECTED?
═════════════════════════════════════════════════════════════════════════════════════

  1. AT HOME (Connected to Home Wi-Fi / Ethernet - 192.168.1.0/24)
     ─────────────────────────────────────────────────────────────
     Device queries: "Where is n8n.snowfox.live?"
     │
     ▼
     Local Router / Pi-hole DNS intercepts query (Split-Horizon override):
     Returns: 10.10.10.10 (nginx-safe on vmbr1)
     │
     ▼
     Traffic routes entirely within your local house network.
     * Tailscale is NOT needed because you are already inside the castle walls.
     * Traffic NEVER touches Cloudflare or the public internet.


  2. OUTSIDE (On Cellular 4G/5G or Coffee Shop Wi-Fi) - TAILSCALE OFF
     ────────────────────────────────────────────────────────────────
     Device queries: "Where is n8n.snowfox.live?"
     │
     ▼
     Public Resolvers (Google 8.8.8.8 / Cloudflare 1.1.1.1 / Mobile Carrier):
     Returns: NXDOMAIN (Non-Existent Domain).
     │
     ▼
     Browser shows: "This site can’t be reached (ERR_NAME_NOT_RESOLVED)".
     * Scanners and public visitors CANNOT see or connect to your services.


  3. OUTSIDE (On Cellular 4G/5G or Coffee Shop Wi-Fi) - TAILSCALE ON
     ───────────────────────────────────────────────────────────────
     Device queries: "Where is n8n.snowfox.live?"
     │
     ▼
     Tailscale MagicDNS intercepts query for search domain "snowfox.live":
     Forwards DNS to Pi-hole via Subnet Router (100.127.129.106 -> 192.168.1.135)
     Returns: 10.10.10.10
     │
     ▼
     WireGuard encrypted tunnel connects securely to your Proxmox subnet router.
     * ONLY YOU can access your private services from outside.
═════════════════════════════════════════════════════════════════════════════════════
```

### Why Cloudflare Does NOT Point Private Services to Your Tailscale IP:
You might ask: *"Why doesn't Cloudflare public DNS hold A records pointing n8n.snowfox.live to my Tailscale IP `100.127.129.106`?"*

This was intentionally designed per ADR-008 for two security reasons:
1. **OSINT Reconnaissance Leakage:** Putting hostnames in public Cloudflare DNS allows crawlers (Shodan, Censys, VirusTotal) to catalog every internal tool you run and map your Tailscale IP. Keeping them off public DNS returns `NXDOMAIN` to everyone outside.
2. **DNS Rebind Drops:** Cellular carriers and hotel/airport Wi-Fi often silently drop DNS replies returning `100.64.0.0/10` (CGNAT/Tailscale) or `10.0.0.0/8` IPs due to anti-rebinding filters.

### Summary Rule of Thumb:
- **At Home (Wi-Fi):** You connect natively via local Split-Horizon DNS. (Tailscale optional).
- **Away (Cellular/External Wi-Fi):** Tailscale is required. Without it, you get `NXDOMAIN`.
- **Publicly Accessible Exception:** Only `vault.snowfox.live` (Cloudflare Tunnel) and `simplearch.snowfox.live` (Cloudflare Pages) are configured in Cloudflare and reachable by anyone without Tailscale.

---

## 🚫 Missing KVM Kernel Module on Boot (Virtual Router VM 100 Fails to Start)

### Symptoms:
- Public web services (such as `vault.snowfox.live`) return **`HTTP 530 / Error 1033 (Argo Tunnel Error)`**.
- In LXC 202 (`nginx-public`), `cloudflared` repeatedly reports:
  `Could not lookup srv records on _v2-origintunneld._tcp.argotunnel.com ... i/o timeout`
  `From 10.20.20.10: Destination Host Unreachable`.
- The gateway `10.20.20.1` is completely unreachable.
- On Proxmox host, `qm status 100` reports `status: stopped`.
- Attempting `qm start 100` fails with:
  `KVM virtualisation configured, but not available. Either disable in VM configuration or enable in BIOS.`

### Root Cause:
Following a host boot or kernel update, the `kvm` and `kvm_intel` kernel modules were not automatically loaded by systemd. Without the kernel virtualization driver loaded (`/dev/kvm` missing), QEMU cannot initialize hardware-accelerated VMs, causing OpenWrt VM (VM 100) to fail on boot. Because VM 100 is the gateway for `public_ingress` (`vmbr2`), LXC 202 loses all outbound routing and cannot reach Cloudflare edge servers.

### Resolution:
1. Load KVM modules immediately:
   ```bash
   modprobe kvm_intel
   ```
2. Start OpenWrt VM 100:
   ```bash
   qm start 100
   ```
3. Make KVM module autoload permanent across boots:
   ```bash
   echo kvm > /etc/modules-load.d/kvm.conf
   echo kvm_intel >> /etc/modules-load.d/kvm.conf
   systemctl restart systemd-modules-load
   ```

---

## 💤 Nightly Proxmox Power Down & Dnsmasq Primary Upstream Timeout

### Symptoms:
- Between 00:00 and 07:00 AM (during scheduled hypervisor sleep), web browsing on home Wi-Fi and LAN experiences a ~2.5-second initial delay when resolving new domains.
- Once resolved, cached sites load at full line speed.
- All parental controls and adult/malware sinkholing remain 100% active.

### Root Cause:
The physical router (`192.168.1.1`) runs `dnsmasq` configured with `strictorder '1'` pointing first to Pi-hole (`192.168.1.135` on LXC 205) and second to Cloudflare Family (`1.1.1.3`). When Proxmox suspends/powers down overnight, LXC 205 is offline. Because `strictorder` is enforced, `dnsmasq` sends the query to the primary socket (`192.168.1.135`) and waits ~2.5 seconds for a socket timeout before falling back to `1.1.1.3`.

### Operational Status & Mitigations:
- **Current Architecture:** Acceptable tradeoff. Nighttime traffic is low, and failover functions reliably without human intervention.
- **Optional Automated Workaround:** If nighttime latency must be eliminated:
  Add a cron job on the physical router to dynamically flip the primary DNS upstream:
  - `0 0 * * * uci set dhcp.@dnsmasq[0].server='1.1.1.3' && /etc/init.d/dnsmasq restart`
  - `5 7 * * * uci set dhcp.@dnsmasq[0].server='192.168.1.135 1.1.1.3' && /etc/init.d/dnsmasq restart`

---

## ⏰ ThinkPad S5 ACPI RTC Wake Limitations & Dual-WoL Router Fallback

### Symptoms:
- Laptop hypervisor (ThinkPad T460) powers off cleanly at 00:00 via `power-manager.sh` or `rtcwake -m off`, but fails to boot automatically at 07:00 AM using BIOS/hardware RTC alarms.
- Hypervisor remains powered off until manually pressing the power button or sending a Wake-on-LAN (WoL) packet.

### Root Cause:
Consumer and business ThinkPad laptops frequently disable or clear ACPI RTC wake timer registers when entering mechanical S5 soft-off power state, or the internal RTC alarm is inhibited when AC power supply fluctuates. Additionally, embedded routers like the Archer C6 lack an internal battery RTC, so their own post-reboot clock skew could misfire cron-triggered wake scripts if not gated.

### Resolution:
Do not rely on the laptop's internal `rtcwake` hardware timer for waking from S5. Instead:
1. Enable Wake-on-LAN (Magic Packet) in ThinkPad BIOS (`Network -> Wake On LAN -> Enabled`, `Wake on LAN from Dock -> Disabled`).
2. Keep the physical router (`192.168.1.1`) active 24/7 on UPS.
3. Configure physical router cron to send WoL magic packets across the wired broadcast domain at 07:00 AM:
   ```bash
   etherwake -b -i br-lan 48:2a:e3:xx:xx:xx
   ```
4. Follow up with a second packet 60 seconds later to guarantee wake in case the switch port was negotiating link speed.






