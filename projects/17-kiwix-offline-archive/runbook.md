# Project 17 Runbook: Kiwix Offline Knowledge Archive

> **Service:** `kiwix.service` in Proxmox LXC 270 (`10.10.10.27`)  
> **User entrypoint:** `https://kiwix.snowfox.live`  
> **Backend diagnostic endpoint:** `http://10.10.10.27:8080`

---

## 1. Health Checks

From the Proxmox host:

```bash
pct status 270
pct exec 270 -- systemctl status kiwix.service --no-pager
pct exec 270 -- curl -fsS http://127.0.0.1:8080/ >/dev/null && echo kiwix-backend-ok
pct exec 201 -- curl -kfsS --resolve kiwix.snowfox.live:443:127.0.0.1 https://kiwix.snowfox.live/ >/dev/null && echo kiwix-proxy-ok
```

DNS checks from the Proxmox host:

```bash
dig +short @192.168.1.135 kiwix.snowfox.live A
dig +short @192.168.1.129 kiwix.snowfox.live A
dig +short @192.168.1.1 kiwix.snowfox.live A
```

Each resolver should return `10.10.10.10`.

---

## 2. Add a ZIM File

1. Copy the `.zim` file into LXC 270 at `/srv/kiwix/zim/<file>.zim`.
2. Set ownership/permissions so the service can read it but not modify it:

```bash
pct exec 270 -- chown root:kiwix /srv/kiwix/zim/<file>.zim
pct exec 270 -- chmod 0640 /srv/kiwix/zim/<file>.zim
```

3. Add the book to the library:

```bash
pct exec 270 -- /usr/local/bin/kiwix-manage /srv/kiwix/library.xml add /srv/kiwix/zim/<file>.zim
pct exec 270 -- /usr/local/bin/kiwix-manage /srv/kiwix/library.xml show
```

4. Restart and verify:

```bash
pct exec 270 -- systemctl restart kiwix.service
pct exec 270 -- curl -fsS http://127.0.0.1:8080/ >/dev/null && echo ok
```

5. Open `https://kiwix.snowfox.live` from LAN/Tailscale and confirm the new book is listed and searchable.

---

## 3. Remove or Replace a ZIM File

1. Inspect the library and note the book ID/path:

```bash
pct exec 270 -- /usr/local/bin/kiwix-manage /srv/kiwix/library.xml show
```

2. Remove the book entry with `kiwix-manage` using the ID shown by `show`, then restart `kiwix.service`.
3. Delete or archive the `.zim` file only after the library no longer references it.
4. For replacement, add the new file first, verify it serves, then remove the old entry/file.

---

## 4. Update kiwix-tools

Run the project installer inside LXC 270. It downloads the official Linux x86_64 `kiwix-tools` tarball, records its SHA-256 under `/usr/local/share/kiwix/`, installs the binaries, rewrites the systemd unit, and restarts the service.

```bash
pct exec 270 -- /usr/local/sbin/kiwix-install.sh
pct exec 270 -- kiwix-serve --version || true
pct exec 270 -- systemctl status kiwix.service --no-pager
```

Record the new version and tarball SHA-256 in the experiment log after a successful update.

---

## 5. Storage Growth

ZIM files dominate disk use. Before importing a large ZIM, check free space:

```bash
pct exec 270 -- df -h / /srv/kiwix
pvesm status
```

If `/srv/kiwix` needs more room, grow LXC 270's rootfs or add a dedicated Proxmox mount point volume for `/srv/kiwix`, then update `iac/terraform/proxmox/lxc-kiwix.tf` and this runbook in the same change. Do not place the ZIM library on a network share for convenience; local Proxmox storage keeps search/read latency predictable.

---

## 6. Backup & Restore

Back up the small, non-replaceable state first:

- `/srv/kiwix/library.xml`
- LXC 270 config (`pct config 270`)
- Project 17 docs/IaC in this repository

ZIM files are large and usually re-downloadable, but user-supplied ZIMs should be copied to durable storage before treating them as replaceable. Restore order: recreate LXC 270 from Terraform/IaC, run `deploy/install.sh`, restore `library.xml`, restore/copy ZIM files into `/srv/kiwix/zim`, restart `kiwix.service`, then verify DNS/proxy checks above.

Weekly `vzdump` excludes the ZIM library so each generation does not carry ~11G of static content (verified 2027-01-01):

```bash
vzdump 270 --mode snapshot --compress zstd --exclude-path /srv/kiwix/zim
```

**No trailing slash.** `--exclude-path /srv/kiwix/zim/` does not match: tar warns `tar does not match exclusion with a trailing slash '/srv/kiwix/zim/'` and the ZIMs are included anyway (the first 2027-01-01 attempt grew toward the full ~11G archive before it was stopped). The corrected form above produced a ~286MiB archive with zero `.zim` entries and `/srv/kiwix/library.xml` included. Save a ZIM SHA-256 manifest beside each backup set (e.g. `kiwix-zim-SHA256SUMS.txt` in the 2027-01-01 set), and take a full (no-exclusion) 270 backup quarterly or whenever the library changes; the 2026-12-20 set (11G) is the current full baseline. Restoring 270 from an excluded set requires re-supplying the ZIMs to `/srv/kiwix/zim` afterwards.

---

## 7. Troubleshooting

- **`kiwix.snowfox.live` does not resolve:** check Pi-hole `/etc/dnsmasq.d/05-custom-snowfox.conf`, physical OpenWrt `dhcp.@dnsmasq[0].address`, and OpenWrt VM `dhcp.@dnsmasq[0].address` for `/kiwix.snowfox.live/10.10.10.10`.
- **TLS works but backend is 502:** check `pct exec 270 -- systemctl status kiwix.service` and `pct exec 270 -- curl -v http://127.0.0.1:8080/`.
- **Book missing after copy:** confirm the file is in `/srv/kiwix/zim`, readable by group `kiwix`, added to `library.xml`, and the service was restarted after the library change.
- **Service fails after library edit:** run `/usr/local/bin/kiwix-manage /srv/kiwix/library.xml show` (full path; not on the default `pct exec` PATH); fix or restore `library.xml` before restarting repeatedly.

