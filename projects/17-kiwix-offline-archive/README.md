# 📚 Project 17: Kiwix Offline Knowledge Archive (`kiwix`)

> **Node:** Proxmox VE LXC 270 (`10.10.10.27`)  
> **Hypervisor Bridge:** Safe Internal Zone (`vmbr1`, `10.10.10.0/24`)  
> **Base OS:** Debian GNU/Linux 13 (Trixie)  
> **Domain:** `https://kiwix.snowfox.live` (`kiwix.lab`)  
> **Status:** 🟢 Live (34 ZIM books imported 2026-12-12)  
> **Infrastructure as Code:** Declarative Terraform (`iac/terraform/proxmox/lxc-kiwix.tf`) + pyinfra task (`iac/tasks/kiwix.py`)

---

## 🎯 1. Overview & Architectural Role

Kiwix is the homelab's private offline knowledge archive. It serves compressed `.zim` libraries (Wikipedia, Stack Overflow, medical references, and other offline corpora) through `kiwix-serve` so the content remains available on the LAN/Tailscale mesh without depending on the public internet.

### Key Architectural Standards:
1. **Native LXC, No Docker:** Kiwix is a single HTTP daemon plus read-only ZIM files. Running Docker inside the LXC would add a second container runtime for no operational benefit, so `kiwix-serve` runs directly under systemd in Debian 13.
2. **Private Ingress Only:** The service is reachable only through Safe Internal split-horizon DNS and `nginx-safe` wildcard TLS. It has no public ingress and no Cloudflare Tunnel.
3. **Read-Only Content Boundary:** ZIM files and `library.xml` live under `/srv/kiwix` and are mounted read-only into the service's systemd sandbox. Content updates are explicit admin operations, not service-writable state.
4. **Server Before Content:** The first deployment brings up the server with an empty library. ZIM files are added later through the runbook so storage sizing and library metadata stay deliberate.

---

## 🏗️ 2. Network Topology & Ingress Path

```
[ LAN / Tailscale Client ]
          │
          │ HTTPS (443) -> Split-Horizon DNS (10.10.10.10)
          ▼
┌──────────────────────────────────────────────┐
│  LXC 201: nginx-safe (10.10.10.10 on vmbr1)  │
│  - Wildcard TLS (*.snowfox.live)             │
│  - Terminate TLS for kiwix.snowfox.live      │
└──────────────────────┬───────────────────────┘
                       │ HTTP (8080)
                       ▼
┌──────────────────────────────────────────────┐
│  LXC 270: kiwix (10.10.10.27 on vmbr1)       │
│  - Native kiwix-serve systemd service        │
│  - /srv/kiwix/zim/*.zim (read-only content)  │
│  - /srv/kiwix/library.xml                    │
└──────────────────────────────────────────────┘
```

---

## ⚙️ 3. Resource & Provisioning Specifications

| Parameter | Value |
| :--- | :--- |
| **Container ID** | `270` |
| **Hostname** | `kiwix` (`kiwix.lab`) |
| **vCPU** | 1 Core |
| **RAM** | 512 MiB (Dedicated), 512 MiB (Swap) |
| **Disk** | 17.0 GiB on `local-lvm` thin pool (grown from 12 GiB on 2026-12-12 for the iFixit ZIM; Terraform `lxc-kiwix.tf` still says 12G — reconcile on next apply) |
| **Bridge** | `vmbr1` (Safe Internal Zone) |
| **IP Address** | `10.10.10.27/24` (Gateway: `10.10.10.1` OpenWrt VM) |
| **DNS Resolvers** | `192.168.1.135` (Pi-hole OOB), `1.1.1.1` |
| **Reverse Proxy Target** | `http://10.10.10.27:8080` |
| **Content Path** | `/srv/kiwix/zim` |
| **Library File** | `/srv/kiwix/library.xml` |

---

## 🛠️ 4. Service Layout

- **Binary:** `/usr/local/bin/kiwix-serve` from the official `kiwix-tools` Linux x86_64 tarball (deployed version: `kiwix-tools 3.8.2`; tarball SHA-256 `b0ae98dd344aa0469a15ab42feff6d5aafb79541a82fb4e2647c74b073123815`).
- **Library manager:** `/usr/local/bin/kiwix-manage` for adding/removing ZIM books from `library.xml`.
- **Systemd unit:** `kiwix.service`, running as the dedicated `kiwix` system user.
- **Install script:** [`deploy/install.sh`](deploy/install.sh) installs/updates the binaries, creates the service user/directories, writes the systemd unit, and starts the service.
- **Unit template:** [`config/kiwix.service`](config/kiwix.service).
- **Operations:** [`runbook.md`](runbook.md).

---

## 🔒 5. Access & Split-Horizon DNS

- **Local LAN:** Pi-hole (`192.168.1.135`), physical OpenWrt (`192.168.1.1`), and OpenWrt VM (`192.168.1.129`) map `kiwix.snowfox.live` → `10.10.10.10`.
- **Tailscale Mesh:** Remote devices reach `nginx-safe` through the existing `10.10.10.0/24` subnet route and split-horizon DNS for `snowfox.live`.
- **Direct backend:** `http://10.10.10.27:8080` is a vmbr1-internal diagnostic endpoint only; the supported user entrypoint is `https://kiwix.snowfox.live`.

---

## 📦 6. Library Contents (verified 2026-12-12)

ZIM intake completed on 2026-12-12. Rubait's rule: sort every ZIM found on his PC by size, copy smallest-first, keep adding progressively larger files until the next one no longer fits. Duplicates were skipped. First pass result: **33 books, 7.96 GiB**; LXC rootfs 8.7G / 12G used, 2.4G free (79%). Later the same day the LXC rootfs was grown 12G → 17G (`pct resize 270 rootfs +5G`, online resize2fs; local-lvm had ~14.2 GiB available, so no downloader files needed moving) and the remaining iFixit ZIM was imported. Final: **34 books, 11.28 GiB** in `/srv/kiwix/zim`, all registered in `library.xml`, `kiwix.service` active and serving. LXC rootfs: 13G / 17G used, 3.8G free (77%); local-lvm 78.46% used, ~11.3 GiB available.

| ZIM file | Size |
| :--- | ---: |
| `ifixit_en_all_2025-12.zim` | 3.33 GiB |
| `docs.python.org_en_all_2026-05.zim` | 2.73 GiB |
| `futo_wiki_2026-05.zim` | 976.1 MiB |
| `rossmann_wiki_2026-05.zim` | 851.0 MiB |
| `openwrt.org_en_all_2026-03.zim` | 711.1 MiB |
| `solar.lowtechmagazine.com_mul_all_2025-01.zim` | 668.1 MiB |
| `appropedia_en_all_maxi_2026-02.zim` | 554.7 MiB |
| `security.stackexchange.com_en_all_2026-02.zim` | 419.8 MiB |
| `cloudflare.com_en_learning-center_2025-12.zim` | 181.9 MiB |
| `www.mankier.com_en_all_2026-04.zim` | 180.5 MiB |
| `kali_docs_v1_2026-05.zim` | 178.8 MiB |
| `proxmox_wiki_v2_2026-05.zim` | 125.4 MiB |
| `networkengineering.stackexchange.com_en_all_2026-02.zim` | 123.8 MiB |
| `privacyguides.org_en_all_2026-05.zim` | 89.6 MiB |
| `gentoo_en_all_maxi_2021-03.zim` | 69.0 MiB |
| `archlinux_en_all_maxi_2026-04.zim` | 33.2 MiB |
| `tor.stackexchange.com_en_all_2026-02.zim` | 30.4 MiB |
| `anonymousplanet.org_en_all_2026-05.zim` | 26.6 MiB |
| `hysteria2_docs_2026-05.zim` | 21.4 MiB |
| `xray_docs_2026-05.zim` | 18.3 MiB |
| `wireguard_docs_2026-05.zim` | 15.8 MiB |
| `based.cooking_en_all_2026-05.zim` | 15.0 MiB |
| `home_assistant_2026-05.zim` | 12.6 MiB |
| `xray_english_2026-05.zim` | 12.3 MiB |
| `kali_tools_2026-05.zim` | 10.7 MiB |
| `owasp_wiki_2026-05.zim` | 8.9 MiB |
| `fmhy.zim` | 5.6 MiB |
| `pihole_docs_2026-05.zim` | 2.7 MiB |
| `devdocs_en_javascript_2026-04.zim` | 2.6 MiB |
| `awesome_selfhosted_2026-05.zim` | 1.1 MiB |
| `v2fly_v2ray_2026-05.zim` | 809 KiB |
| `grapheneos_wiki_2026-05.zim` | 708 KiB |
| `headscale_docs_2026-05.zim` | 643 KiB |
| `gobyexample.com_en_all_2026-05.zim` | 321 KiB |

### On rubait's PC but NOT in Kiwix

| File | Size | Location | Why not imported |
| :--- | ---: | :--- | :--- |
| `v2fly_v2ray_2026-05 (1).zim` | 0.8 MiB | Secondary drive old home `mixan/share/Organized/Archives/` + `mixan/share/Duplicates/` | Exact duplicate of the imported copy. |
| `grapheneos_wiki_2026-05 (1).zim` | 0.7 MiB | Secondary drive old home (same two folders) | Exact duplicate of the imported copy. |
| `headscale_docs_2026-05 (1).zim` | 0.6 MiB | Secondary drive old home (same two folders) | Exact duplicate of the imported copy. |

Full PC inventory on 2026-12-12 was 37 ZIM files / 11.28 GiB: 18 on the main PC drive (~9.1 GiB, mostly `~/Downloads/order/archive@/zims/small ones/` plus `~/Projects/fmhy-zim/fmhy.zim`) and 19 on the secondary drive's old home (`~/backup-drive/@home/haw/mixan/share/Organized/Archives/`, ~2.2 GiB). The originals remain on the PC; Kiwix holds copies.

Adding more content is a runbook operation: copy the `.zim` into `/srv/kiwix/zim`, add it with `/usr/local/bin/kiwix-manage` (full path required; it is not on the default `pct exec` PATH), restart `kiwix.service`, and verify the book appears at `https://kiwix.snowfox.live`. See [`runbook.md`](runbook.md).

---

## 🔬 7. Deployment Log

- [EXP-001: Kiwix LXC 270 Deployment](experiments/001-kiwix-lxc-deployment.md)

