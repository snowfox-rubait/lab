# 📚 Project 17: Kiwix Offline Knowledge Archive (`kiwix`)

> **Node:** Proxmox VE LXC 270 (`10.10.10.27`)  
> **Hypervisor Bridge:** Safe Internal Zone (`vmbr1`, `10.10.10.0/24`)  
> **Base OS:** Debian GNU/Linux 13 (Trixie)  
> **Domain:** `https://kiwix.snowfox.live` (`kiwix.lab`)  
> **Status:** 🟢 Live (server verified; ZIM intake pending)  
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
| **Disk** | 12.0 GiB on `local-lvm` thin pool |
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

## 📦 6. ZIM Intake State

The server is deployed before content import. Until ZIM files are supplied, `/srv/kiwix/zim` may be empty and `library.xml` may contain no books. Adding content is a runbook operation: copy the `.zim` file into `/srv/kiwix/zim`, add it with `kiwix-manage`, restart `kiwix.service`, and verify the book appears at `https://kiwix.snowfox.live`.

---

## 🔬 7. Deployment Log

- [EXP-001: Kiwix LXC 270 Deployment](experiments/001-kiwix-lxc-deployment.md)
