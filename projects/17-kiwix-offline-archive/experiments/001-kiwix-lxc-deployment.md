---
id: EXP-001
title: "Kiwix LXC 270 Deployment"
date: 2026-12-06
status: SUCCEEDED
project: "17-kiwix-offline-archive"
tags:
  - lab
  - homelab
  - kiwix
  - proxmox
---

# EXP-001: Kiwix LXC 270 Deployment

## 🎯 Objective
Deploy native `kiwix-serve` in Proxmox LXC 270 on `vmbr1`, expose it privately as `https://kiwix.snowfox.live`, and leave ZIM content import as a later runbook operation.

## 🔬 Hypothesis
A Debian 13 unprivileged LXC with 1 vCPU and 512 MiB RAM is sufficient for `kiwix-serve` because the workload is a single HTTP daemon serving read-only ZIM files. Docker inside the LXC is unnecessary.

## ⚙️ Execution Plan / Commands
```bash
# Create LXC 270 on vmbr1 at 10.10.10.27/24
# Install native kiwix-tools with projects/17-kiwix-offline-archive/deploy/install.sh
# Add kiwix.snowfox.live to nginx-safe and split-horizon DNS resolvers
# Verify backend, proxy, DNS, and service restart behavior
```

## 📊 Observations & Metrics
- LXC 270 created from `debian-13-standard_13.6-1_amd64.tar.zst`: unprivileged, 1 vCPU, 512 MiB RAM + 512 MiB swap, 12 GiB `local-lvm` rootfs, `vmbr1`, `10.10.10.27/24`, `onboot=1`, `startup order=6`.
- Installed `kiwix-tools 3.8.2` (libkiwix 14.2.0, libzim 9.5.0). Tarball SHA-256: `b0ae98dd344aa0469a15ab42feff6d5aafb79541a82fb4e2647c74b073123815`.
- Empty library behavior verified: `kiwix-serve` loads `/srv/kiwix/library.xml`, logs that the XML library is empty, and serves the welcome page with HTTP 200.
- After LXC reboot, `kiwix.service` returned `active`/`enabled`; systemd reported ~10.3 MiB memory for the empty-library service.
- Disk after deployment: `/` 12G total, 759M used, 11G available. `/srv/kiwix/zim` is empty pending ZIM intake.
- DNS verified: `kiwix.snowfox.live` resolves to `10.10.10.10` via Pi-hole (`192.168.1.135`), OpenWrt VM (`192.168.1.129`), and physical OpenWrt (`192.168.1.1`).
- HTTPS verified from inside the Safe Internal zone: `https://kiwix.snowfox.live/` returned HTTP 200 and `<title>Welcome to Kiwix Server</title>` through `nginx-safe`.

## 🐛 Issues Encountered & Resolution
1. **Failure: `kiwix-serve` rejected `--library=/srv/kiwix/library.xml`.**  
   Symptoms: `kiwix.service` restart-looped with `--library must not have an argument`.  
   Root cause: `kiwix-serve` treats `--library` as a flag and expects the library path as the following positional argument.  
   Resolution: changed the systemd unit and installer to `--library /srv/kiwix/library.xml`; service then loaded the empty library and served HTTP 200.

2. **Warning: Proxmox thin-pool overcommit during LXC creation.**  
   Symptoms: `pct create` warned that the sum of thin volume sizes exceeds the thin pool/free VG space.  
   Resolution: no immediate action; LXC 270's 12 GiB rootfs is thin-provisioned and currently uses 759M. Treat ZIM imports as storage-budgeted operations and check `pvesm status` before adding large files.

3. **Transient HTTPS 403 during first proxy check.**  
   Symptoms: the first HTTPS check after copying the nginx config returned 403 from the default catch-all server.  
   Root cause: the check raced the nginx reload and hit the old/default server block.  
   Resolution: rechecked after reload; `kiwix.snowfox.live` matched the Kiwix server block and returned HTTP 200.

## 🏆 Outcome & Next Actions
- [x] Verify `kiwix.service` is active in LXC 270
- [x] Verify `https://kiwix.snowfox.live` reaches the Kiwix backend through `nginx-safe`
- [x] Verify LXC reboot recovery (`onboot=1`, `startup order=6`)
- [ ] Add supplied ZIM files through the runbook
