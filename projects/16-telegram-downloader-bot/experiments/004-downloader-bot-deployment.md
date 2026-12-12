---
id: EXP-004
title: Downloader Bot Deployment (LXC 255) & Activation of the vmbr6 Bots Zone
date: 2026-12-02
status: SUCCEEDED   # deployed and verified; owner claim, VPN credentials and hub receiver are still pending (see Outcome)
project: telegram-downloader-bot
tags:
  - telegram
  - downloader
  - lxc
  - unprivileged
  - docker
  - gluetun
  - aria2
  - yt-dlp
  - openwrt
  - vmbr6
  - terraform
---

# EXP-004: Downloader Bot Deployment (LXC 255) & Activation of the `vmbr6` Bots Zone

> **Provenance (read this first).** Two working sessions happened on 2026-12-02 (times UTC+6).
> - **Session A (earlier agent, ~15:00-16:15):** built everything. It stopped midway; its progress log was handed over. Steps tagged **[A]** below are **reconstructed from that log plus artefacts on disk** and were **not re-executed**. Exact error output was not captured, so causes marked *unrecorded* are unknown, not guessed.
> - **Session B (follow-up audit, ~16:22-16:45):** re-verified live state and fixed docs. Facts tagged **[B]** were observed directly on the live systems.
> - **[A+B]** means Session A did it and Session B confirmed the result.

---

## 🎯 Objective
Deploy the single-user Telegram downloader bot specified in [README.md](../README.md) (thin relay + server-side queue + per-tool adapters, hardened) into a **new unprivileged LXC** on Proxmox, and bring the **Management Bots Zone (`vmbr6`)** online so the container has a gateway, DNS and internet without any path to the other zones.

---

## 🔬 Hypothesis
1. `vmbr6` can be attached to the OpenWrt core router (VM 100) as a new default-deny zone without disturbing the existing zones.
2. An **unprivileged** LXC with `nesting` + `keyctl` + a passed-through `/dev/net/tun` can run Docker, which is required for the torrent kill switch (`network_mode: service:gluetun`).
3. A Python relay + SQLite queue + adapters can be deployed as a hardened systemd service whose only network need is outbound HTTPS.
4. Success = tests pass, services stay up, the bot reaches Telegram, and every private destination stays unreachable from the container except Pi-hole DNS.

---

## ⚙️ Execution & Configuration Applied

### Phase 0: Router wiring of `vmbr6` **[A+B]**
Context: Proxmox bridges `vmbr4`-`vmbr6` existed in the kernel (ADR-004) but had **no ports**, and OpenWrt had no NIC on them, so a container there would have had no gateway.
- Backups taken **before** touching the core router: `~/backups/openwrt-vm100-pre-vmbr6-20261202.tar.gz` (router config, workstation) and `/root/vm100-pre-vmbr6-20261202.conf` (VM 100 config, Proxmox host). **[B]** Both files exist.
- Hot-plugged a vNIC into VM 100: `net6: virtio=BC:24:11:60:60:01,bridge=vmbr6` (no reboot). **[B]** confirmed in `qm config 100`.
- OpenWrt: `network.bots` on `eth6`, static `10.60.60.1/24`; firewall zone `bots` (`input REJECT`, `output ACCEPT`, `forward REJECT`); forwarding `bots → wan`; DNS pinhole to Pi-hole `192.168.1.135:53`; ping-gateway rule; admin SSH/ping from `192.168.1.2` and `192.168.1.197` into `bots`. **[B]** confirmed via `uci show`.

### Phase 1: Container (Terraform + host) **[A+B]**
- `iac/terraform/proxmox/lxc-downloader-bot.tf`: LXC 255 `downloader-bot`, Debian 13, `unprivileged = true`, 2 vCPU, 1536 MiB (+512 swap), 8 GB root, separate 16 GB `/srv/downloads` volume (`backup = false`), `vmbr6`, `10.60.60.10/24`, DNS Pi-hole then `1.1.1.3`.
- Applied **once by hand on the Proxmox host** (not Terraform-managed, see Issue 9): `pct set 255 --features nesting=1,keyctl=1`, `pct set 255 --dev0 /dev/net/tun,mode=0666`, `pct set 255 --startup order=7,up=0`. **[B]** `pct config 255` shows all three.

### Phase 2: Provisioning **[A+B]**
`deploy/provision.sh` (idempotent): IPv4-only tuning, packages (`aria2 ffmpeg sqlite3 python3-venv docker.io docker-cli docker-compose` ...), service user `dl` (uid/gid 1000), directories with tight modes, Docker daemon config (`local` log driver, `no-new-privileges`).

### Phase 3: Bot implementation **[A]**
`bot/dlbot/` (~2,900 lines): `bot.py` (relay, allowlist, claim flow, commands, inline buttons), `classify.py`, `db.py` (SQLite WAL state machine), `scheduler.py` (concurrency, disk checks, watchdogs, restart recovery), `adapters/` (yt-dlp, aria2 direct+torrent via JSON-RPC, gallery-dl, custom scripts), `ssrf.py`, `redact.py`, `scan.py`, `maint.py` (backups, retention, signed hub sender), `tg.py`. Tests: `tests/test_dlbot.py`, `tests/test_scheduler.py`, `tests/smoke_server.py`.

### Phase 4: Deployment **[A+B]**
`deploy/install.sh` (idempotent; token via environment, secrets generated on the server) installs a root-owned venv at `/opt/dlbot/venv`, `dlbot.service` (user `dl`, `ProtectSystem=strict`, `NoNewPrivileges`), `aria2-direct.service`, and the update `.path`/`.service`/`.timer`. The torrent stack (`deploy/torrent/compose.yaml`: gluetun + aria2 in gluetun's network namespace) is **shipped but deliberately not started**.

### Phase 5: Documentation **[A+B]**
Session A: README rewrite to the new spec, `runbook.md`, hub contract in Project 09, inventory, resource planning, Proxmox runbook, `iac/inventory.py`. Session B: corrected the README firewall section and hub prerequisite, wrote this log, ADR-010, and the troubles/mistakes entries.

---

## 📊 Observations & Verification

All **[B]**, 2026-12-02 ~16:25-16:45.

| Check | Result |
| :--- | :--- |
| Unit tests (`pytest`, venv `/tmp/dlbot-venv`) | **51 passed** in 1.4 s |
| Server-side smoke test (`smoke_server.py`, throw-away DB, real aria2 + yt-dlp) | **15/15 passed**: SSRF blocks, classifier, real download → `clean`, `.exe` → `quarantined` |
| Services in LXC 255 | `dlbot`, `aria2-direct`, `dlbot-update.path`, `dlbot-update.timer` all `active` |
| Bot log | `connected as @downloader96bot; owner NOT claimed`, `recovery: {}`; one transient `getUpdates: ReadTimeout` (retried after 1 s; poll timeout 50 s vs HTTP read timeout 65 s, not a defect) |
| DB | tables present, `jobs` = 0 rows, `meta` has `schema` + `last_backup`, no `owner_id` yet |
| Disk | `/srv/downloads` 16 GB, 15 GB free |
| Docker | 26.1.5 installed, **no containers running** (torrent stack not started) |
| `/dev/net/tun` | `crw-rw-rw-` present in the container |
| Egress | `https://api.telegram.org` reachable (HTTP 302); DNS resolves through Pi-hole |
| **Isolation from the container** | TCP connect to `192.168.1.2:22`, `:8006`, `192.168.1.1:22/443`, `192.168.1.129:22`, `192.168.1.130:443`, `192.168.1.135:80`, `192.168.1.197:22`, `10.10.10.10:80/443`, `10.70.70.10:5432` → **all refused**. Only `192.168.1.135:53` is open. |
| Router (effective nft, `bots` chains) | order is: admin pinholes → ping → `reject_from_bots` / DNS pinhole → **`Reject-Bots-To-Private-Nets`** (RFC1918 + `100.64/10` + `169.254/16`, 15 packets rejected so far) → accept `bots → wan` → accept `bots → lan` |
| Service hardening | `dlbot` runs as `User=dl`, `ProtectSystem=strict`, `NoNewPrivileges=yes` |
| `terraform plan` (read-only, **not applied**) | `0 to add, 5 to change, 0 to destroy`: see Issue 17 |

---

## 🔬 Evidence vs. Verification Scope Matrix

| Claim | Status |
| :--- | :--- |
| Code passes unit + smoke tests | ✅ Verified live **[B]** |
| Services run and survive a restart of `dlbot` | ✅ Journal shows two clean stop/start cycles with recovery **[B]** |
| Zone isolation (only Pi-hole DNS reachable) | ✅ Probed from inside the container **[B]** |
| Bot answers Telegram messages | 🟡 **Owner is now claimed** (`meta.owner_id` present in the bot DB, verified in Session C). The user reported testing the bot by hand; that was not independently verified. |
| Torrent adapter and **kill switch** | ❌ **Not tested.** Gluetun is not running and no VPN credentials exist. Only the shared-network-namespace mechanism was checked **[A]**. |
| Hub webhook | ✅ **Verified end to end (Session C, 2026-12-02 17:46 UTC+6).** `webhook_url` set and `dlbot` restarted; a test event sent through the bot's own `Hub.push` crossed the pinhole and nginx-safe, was accepted by n8n and delivered to Telegram (`message_id` in execution 3). A forged signature is rejected (401). Natural triggers (real `failed`/`quarantined`/`disk-low` events) not yet observed. |
| Reboot of the whole LXC / Proxmox host brings everything back | ❌ Not tested (`order=7,up=0` is set, unit files are `enabled`). |
| `vzdump` backup of LXC 255 | ❌ Not tested. |
| Terraform matches live state | ⚠️ **Does not match**, see Issue 17. |

---

## 🐛 Issues Encountered & Resolution

### Build-time (Session A, from its progress log)

1. **`vmbr6` had no uplink.** Bridges existed with no ports and OpenWrt had no interface on them. *Resolution:* asked which network to use, then wired `vmbr6` into VM 100 as zone `bots` after taking rollback backups (Phase 0). Lesson recorded in `mistakes-to-avoid.md`.
2. **Container reachable only with the lab key; no SSH agent for the Terraform provider.** *Resolution:* point SSH at `~/.ssh/id_rsa_gemini_codeberg` explicitly; start an agent for the `terraform apply`. Admin pinhole verified (connection reached `sshd`).
3. **`deploy/` directory did not exist.** *Resolution:* created the project tree before writing `provision.sh`.
4. **Egress initially failed in the new zone.** The cause was **not recorded** in the log. After the router-side fix the agent reported "egress works and every private destination is still blocked". Final state verified by **[B]** (Verification table).
5. **`docker` CLI missing on Debian 13.** Docker's daemon ran fine (overlay2 inside the unprivileged LXC) but `apt install docker.io` does not ship the CLI. *Resolution:* `docker-cli` added to `provision.sh`.
6. **TUN check inconclusive.** Alpine's BusyBox `ip` has no `tuntap`, so the probe proved nothing. *Resolution:* retested with real iproute2; containers sharing a network namespace (the gluetun pattern) confirmed to work.
7. **Compose `--env-file` pointed at the wrong file.** *Resolution:* header changed to `secrets.env`, where the torrent RPC secret is interpolated.
8. **IPv6 stalls.** Pi-hole returns AAAA records but the bots zone has no IPv6 route. *Resolution:* `provision.sh` disables IPv6, prefers IPv4 in `gai.conf`, forces apt IPv4. Troubleshooting row added to the runbook.
9. **`keyctl` and TUN cannot be set through Terraform.** `keyctl` is `root@pam`-only and provider `~> 0.60` has no device passthrough. *Resolution:* applied once with `pct set`, `features` placed in `ignore_changes`, procedure documented in the `.tf` header and runbook §4.
10. **Code-level fixes during development.** A "sloppy retryable heuristic" in the gallery-dl adapter was rewritten. One `write_file` failed with "file not found" (agent checked what was actually on disk and re-wrote it). Early unit tests did not import `bot.py`, `scheduler.py` or `__main__.py`, so import checks, scheduler tests with a fake adapter and "already-started path" tests were added.
11. **Two scheduler tests failed at some point.** The pytest cache still lists `test_cancel_running_job` and `test_pause_and_resume` as last-failed. Cause and fix were **not recorded**; **[B]** confirmed all 51 tests pass now.
12. **Runbook SQL used guessed table/column names.** *Resolution:* checked against `db.py`; the re-claim command now uses the `meta` table (`k='owner_id'`). **[B]** confirmed that table exists.
13. **Doc drift found while updating inventory.** `eth6` was already assigned to the USB fiber dongle in the router table (now `bots`), and the Proxmox runbook's boot-order table disagrees with live `pct config` for LXC 205 and 202. *Resolution:* notes added in both places; the 205/202 mismatch is **flagged, not resolved**.

### Audit-time (Session B, observed live)

14. **README claimed "default-deny with five pinholes" but omitted two live router items.** There is a rule `Reject-Bots-To-Private-Nets` and a forwarding `fwd_bots_lan` (`bots → lan`). *Resolution:* README §3 corrected.
15. **Latent hazard: `fwd_bots_lan`.** A zone-level `bots → lan` forwarding means that, if the private-nets reject rule were ever removed or reordered, the container could reach the whole home LAN. It is neutralised **only** by that rule today. Why it was added is **not recorded**. *Status:* **open, not changed** (live core-router change; needs your decision). Suggested fix: delete `fwd_bots_lan` and re-test DNS, since the Pi-hole rule is an explicit rule and should not depend on it (verify, don't assume). *Decision (2026-12-02, user):* **keep it**; two removal attempts broke the container's internet and were rolled back. Redesign egress before another try.
16. **Hub webhook can't work yet.** Delivery to n8n needs a pinhole `bots → 10.10.10.10:443` that does not exist. *Resolution:* prerequisite documented in Project 16 §10 and Project 09 README. *Status:* open (needs the pinhole and the Phase 2 n8n receiver). *Update (Session C, 2026-12-02):* pinhole `Allow-Bots-To-Nginx-Safe-HTTPS` created and verified; receiver built (see Session C below).
17. **Terraform drift: `terraform plan` shows 5 in-place changes.** All five are the same thing: Terraform wants to **remove the `startup` block** (boot order) from `downloader_bot` (`order=7`) and from `nginx_safe`, `n8n`, `mermaid`, `short_manager` (`order=4/5`). The boot orders were set with `pct set`, outside Terraform. The four older containers' drift was **not investigated** beyond this; the likely cause is the same manual `pct set`, which is a hypothesis. **A `terraform apply` right now would wipe those boot orders.** *Status:* **fixed in code (Session D, 2026-12-02); `apply` not run.** `startup { order = N  up_delay = M }` is declared in all five resources with the live values and `terraform plan` shows no resource changes.
18. **Router `bots` zone is not in the IaC.** `iac/tasks/router_openwrt.py` has no `bots` config; only the live router and the rollback tarball hold it. *Status:* open. *Update (Session C):* the new `pinhole_bots_hub` rule also exists only on the live router and must be added to the IaC together with the zone. *Resolved (Session D, 2026-12-02):* defined in `iac/firewall_bots.py`, applied by the new `iac/tasks/router_vm_openwrt.py` (the OpenWrt VM had **no** IaC task at all; `router_openwrt.py` only covers the physical Archer C6). Render matches the live router byte for byte; read-only drift check reports converged.

### Session C (2026-12-02, hub receiver and pinhole) **[C]**

**What was built:** the Project 09 Phase 2 receiver (`projects/09-telegram-bot-hub/workflows/downloader-notify.workflow.json`, imported into n8n as `dlbotNotify00001`), a rotated HMAC shared between `/etc/dlbot/secrets.env` and the workflow, and the router pinhole `Allow-Bots-To-Nginx-Safe-HTTPS` (`10.60.60.10 → 10.10.10.10:443`, tcp, before `Reject-Bots-To-Private-Nets`). Nothing committed; `terraform apply` not run; torrents/VPN untouched; `fwd_bots_lan` kept.

19. **n8n CLI "hung" on `Acquiring database migration lock...`** (reported by the previous session). *Finding:* not a stale lock. The line is normal start-up output; the live instance was healthy, `n8n_db` had no advisory/ungranted locks and 243 migrations applied. A later `import:workflow` worked first time (as user `n8n`, `n8n.env` loaded, heap capped at 256 MB, 150 s timeout) with no memory spike and no outage. The original hang was **not reproduced; cause unknown** (hypothesis: collision with the live instance or memory pressure). *Resolution:* safe import recipe recorded in `common-troubles.md`.
20. **Code node cannot do HMAC in n8n 2.35.7** (`crypto` and `$env` blocked; `n8n.env` allows neither, and allowing `$env` would expose the DB password to workflows). *Resolution:* Crypto node over the **raw body** plus a constant-time compare in a Code node. *Consequence / deviation:* the HMAC secret is a workflow node parameter, i.e. plaintext in `n8n_db`, not in the credential store the spec asked for. Accepted and documented; follow-ups in `common-troubles.md`.
21. **Admin chat ID unobtainable via `getUpdates`** (`dlbot` already long-polls the bot). *Resolution:* read `meta.owner_id` from the bot's own DB, read-only. The ID is deliberately not stored in Git; the repo workflow keeps the placeholder `__ADMIN_CHAT_ID__`.
22. **HMAC rotated.** The value `install.sh` generated was replaced by a fresh 32-byte random one, generated in `/dev/shm`, pushed with `pct push`, compared by fingerprint only, and shredded. `dlbot` was **not restarted** (the user was testing it), so it keeps the old value in memory until its next restart; harmless while `webhook_url` is empty. *Update:* `dlbot` was restarted at 17:46 UTC+6 after confirming the job queue was idle (only one finished job); it now uses the rotated value.
23. **200 is not delivery.** The Telegram node is `continueRegularOutput` by design, so a failed send still returns 200. Delivery was confirmed from the n8n execution record (`message_id` present); the forged request produced no send.
24. **Firewall ordering and zone name.** The destination zone is `safe_internal`; the new ACCEPT had to be moved above `Reject-Bots-To-Private-Nets` with `uci reorder` (verified new rule 36 < reject 37, `fw4 check` passed).
25. **Auto-revert safety net died with its SSH session.** The armed 3-minute revert was not running when disarmed. It never fired (the rule remained), but it would not have protected the change. Tests passed, and the backup `/etc/config/firewall.bak-pre-hubpinhole` exists on the router. Lesson recorded in `mistakes-to-avoid.md`.
26. **False "tampered body accepted" in the local test harness.** The harness reused a stale HMAC; the real flow recomputes it. Re-run with the real data flow: rejected (`signature`).
27. **Enabling the hub.** Backed up `/etc/dlbot/config.toml` as `config.toml.bak-pre-hub` (same `root:dl 0640`, holds no secrets), set `[hub] webhook_url = "https://n8n.snowfox.live/webhook/notify"` (and corrected the stale `/api/notify` comment), restarted `dlbot` (both services active, reconnected as `@downloader96bot`, `recovery: {}`). The bot's journal shows two `getUpdates: Conflict: terminated by other getUpdates request` warnings at 11:26 UTC, which are the user's manual `getUpdates` calls clashing with the bot's long-poll; they stopped on their own and confirm the diagnosis in `common-troubles.md`. `Hub.push` swallows HTTP errors, so delivery was proven from n8n's execution record, not from the call returning.

**Verification (Session C):**

| Check | Result |
| :--- | :--- |
| n8n health (uptime, `/healthz`, locks, migrations) | ✅ 10 h up, 200, no locks, 243 migrations |
| Workflow imported, inactive, secret injected, 9 nodes | ✅ DB row verified without printing the secret |
| Verify-node logic: valid / forged / tampered / stale (-10 min) / unknown kind / wrong source / missing header | ✅ 1 accept, 6 reject (local test, throwaway key) |
| Live signed POST from Proxmox host | ✅ 200, Telegram `message_id` recorded |
| Live forged POST | ✅ 401, no message |
| From bot container: `https://n8n.snowfox.live/healthz` | ✅ 200, verified TLS |
| From bot container: `10.10.10.10:80`, `10.10.10.25:5678`, `10.10.10.35:8080`, `10.70.70.10:5432` | ✅ all refused |
| Bot container internet egress; `dlbot` + `aria2-direct` after the change | ✅ 200; both active |
| Event emitted by `dlbot`'s own sender (`Hub.push`) and delivered end-to-end | ✅ execution 3, Telegram `message_id` recorded (a deliberately triggered test event, not a natural failure) |

**Still open (as of Session C):** DB-key backup, `terraform apply` approval, final review and commit, observe one natural alert. *Update 2026-12-02: DB-key backup and commit are done; `terraform plan` shows no changes; the natural alert is still unobserved.*

---

## 🏆 Outcome

The bot, its container and the `bots` network zone are **deployed, tested and isolated as designed**, and **usable from the phone** (owner claimed 2026-12-02, first yt-dlp job `clean`). The torrent path is untested by design (no VPN credentials) and the direct-HTTP/aria2 path and the management commands have not been exercised through Telegram yet.

**Current state (2026-12-02 ~16:45 UTC+6)**

| Item | State |
| :--- | :--- |
| LXC 255 `downloader-bot` | 🟢 running, unprivileged, `10.60.60.10` on `vmbr6`, `order=7,up=0` |
| `dlbot`, `aria2-direct` | 🟢 active; `@downloader96bot` connected |
| Owner | 🟢 claimed (verified via `meta.owner_id`) |
| Torrent adapter / gluetun | ⚪ disabled (`torrent.enabled = false`), no VPN credentials |
| Hub webhook | 🟢 enabled: `webhook_url` set, `dlbot` restarted 2026-12-02, real-sender test delivered |
| Git | 🟢 committed (`89f849e` feat(dlbot), `06fc368` docs sync); working tree clean (verified 2026-12-02) |

### Session D (2026-12-02, autonomous run, no live changes) **[B]**

Re-verified live state before editing anything, then closed the two IaC gaps. **Nothing was applied to the router, Proxmox or n8n; nothing committed.**

| Check | Result |
| :--- | :--- |
| LXC 255, `dlbot`, `aria2-direct`, n8n `/healthz` | 🟢 running / active / 200; no `dlbot` warnings in the journal |
| Router `bots` rules order (live `uci show`) | 🟢 all allows above `Reject-Bots-To-Private-Nets`; `fw4 check` passes |
| Bot unit tests (clean venv, copy of `bot/`) | 🟢 51 passed |
| Server-side smoke test (runbook §4, throw-away DB) | 🟢 15/15 (aria2 + yt-dlp through the real scheduler, SSRF blocks, executable quarantined) |
| `terraform plan` (re-run) | matched the handoff: 5 in-place `startup` removals |
| `terraform plan` after the fix | 🟢 no resource changes (new output `downloader_bot_ip` only); `fmt`, `validate` clean |
| Router IaC render vs live `uci show` | 🟢 byte-for-byte identical (golden file `iac/tests/golden_bots_uci_show.txt`) |
| `iac/bots-fw-check.sh` (CHECK_ONLY) on the live VM | 🟢 converged, exit 0; a deliberately tampered target reported exactly the one differing line, exit 3 |
| `pyinfra --dry` of the new task | 🟢 loads and plans cleanly |
| IaC tests (`python -m pytest -q iac/tests`) | 🟢 14 passed |

**Findings**
19. **The OpenWrt VM had no IaC at all.** The inventory lists `openwrt_vm` (role `virtual_router`) but no task or playbook branch used it; `router_openwrt.py` targets only the physical Archer C6. The earlier handoff text ("router IaC is `router_openwrt.py`") pointed at the wrong router. *Resolution:* new `iac/firewall_bots.py` (pure data, renderer, invariants), `iac/tasks/router_vm_openwrt.py` and a `virtual_router` branch in `iac/playbook.py`. Scope is the `bots` network, zone and rules only; the VM's other zones are still manual.
20. **The router has no `diff` binary** (busybox build), so a first draft of the drift report printed nothing useful. *Resolution:* `showdiff` in the generated script uses `grep -vxFf`.
21. **Apply design.** The generated script is a no-op when the live sections already match. On drift it backs up `firewall`, `network` and `dhcp`, deletes and recreates the bots sections in canonical order (so the reject rule stays last), re-verifies, runs `fw4 check`, then commits and reloads; any mismatch reverts the uncommitted change. An existing `network.bots` interface is never rewritten, only reported as drift.
22. **Terraform `-1` values.** The plan prints `up_delay`/`down_delay = -1` for unset values. They are omitted in the `.tf` instead of written as `-1`; the re-plan confirms this is correct.

**Next actions**
- [x] Claim ownership: `ssh -i ~/.ssh/id_rsa_gemini_codeberg root@10.60.60.10 dlbot-claim`, then `/claim <code>` from the phone within 15 minutes
- [x] End-to-end test from Telegram, yt-dlp link (job 1 `clean`, 2026-12-02)
- [ ] End-to-end test from Telegram, remaining: direct HTTP link (aria2), `/queue`, `/status`, `/disk`, `/health`
- [ ] Supply VPN credentials, start the torrent stack, and **test the kill switch** (`docker stop gluetun` must cut `aria2-torrent` off)
- [x] `fwd_bots_lan`: decision 2026-12-02 is to **keep** it (Issue 15)
- [x] Terraform `startup` drift fixed in code (Issue 17); `terraform apply` still needs approval
- [x] `bots` zone added to the router IaC (Issue 18)
- [x] Hub: add the `bots → 10.10.10.10:443` pinhole and build the n8n Phase 2 receiver (Issue 16)
- [x] Back up `DLBOT_DB_KEY` from `/etc/dlbot/secrets.env` into Vaultwarden (confirmed by the owner, 2026-12-02)
- [x] Commit the work (`89f849e`, `06fc368`)

**Rollback:** router `~/backups/openwrt-vm100-pre-vmbr6-20261202.tar.gz`, VM 100 `/root/vm100-pre-vmbr6-20261202.conf`; the container itself is disposable (`prevent_destroy` is set in Terraform, so remove it deliberately if you ever rebuild).

**Related:** [README](../README.md) · [Runbook](../runbook.md) · [ADR-010](../../../knowledge/architecture-decisions.md#adr-010-activating-the-management-bots-zone-vmbr6-and-hosting-the-downloader-bot-in-an-unprivileged-lxc-with-nested-docker) · [Project 09 hub contract](../../09-telegram-bot-hub/README.md)

### Follow-up (2026-12-03, intake features) **[C]**

Deployed branch `feat/downloader-intake-features` (commit `4bc5333`) to LXC 255 via the runbook §4 procedure (`install.sh` from `/root/dlbot-src`; `/etc/dlbot` and the DB kept). Features: multi-URL messages and method commands, Telegram media intake (≤ 20 MB), bulk link files, command menu set at startup, job action buttons, `[messages]` templates, owner-only inline mode with tap-to-enqueue, and private-chat reply triggers. Verification: 62 unit tests passed before deploy; after deploy `dlbot` and `aria2-direct` are active, the journal shows `connected as @downloader96bot; owner claimed` with `recovery: {}`, and `getMyCommands` returns the 18-command menu. Torrent/VPN state unchanged (still disabled, no credentials). Rollback: redeploy the previous `main` code with the same §4 procedure; config and DB are untouched by `install.sh`.

### Follow-up (2026-12-03, guest mode) **[C]**

Deployed branch `feat/guest-mode-capture` (commit `1e0313c`) to LXC 255 via the runbook §4 procedure. Guest mode is enabled at startup (`supports_guest_queries=true` verified by `getMe`), inline mode remains enabled, and private-chat replies accept `@save <method>`. Guest capture is owner-only: reply to a link in another non-secret chat with `@downloader96bot <method>`; job details go to the private bot chat. Verification: 65 unit tests passed; after deploy `dlbot` and `aria2-direct` are active and the journal shows `connected as @downloader96bot; owner claimed` with `recovery: {}`. Rollback: redeploy the previous `main` code with the same §4 procedure; config and DB are untouched by `install.sh`.

### Follow-up (2026-12-03, inline paused) **[C]**

Inline mode is paused, not removed: `inline_query` is no longer requested in `getUpdates`, the `handle()` inline branch is commented out, `/help` no longer advertises inline mode, and startup sets `supports_inline_queries=false` so the inline picker stops interfering with guest replies. The inline implementation remains in the codebase for re-enable. Verification: 65 unit tests passed; after redeploy to LXC 255, `dlbot` and `aria2-direct` are active, the journal shows `connected as @downloader96bot; owner claimed` with `recovery: {}`, and `getMe` verified `supports_inline_queries=false` with `supports_guest_queries=true`.

### Follow-up (2026-12-03, duplicate canonicalization) **[C]**

Investigation found jobs #6 and #7 downloading the same YouTube video (`c5TSRxrDEK8`) because duplicate keys treated `www.youtube.com` and `youtube.com` as different hosts; jobs #4/#5 showed the same pattern for one Shorts ID. Fix: `normalize_url` now canonicalizes `www`/bare hosts and keys YouTube `watch`/`shorts`/`live`/`embed`/`youtu.be` forms by video ID (preserving playlist ID when present), extraction dedupes by that canonical key, and startup refreshes stored `url_hash` values from the encrypted URLs. Verification: 66 unit tests passed; after redeploy, jobs #4/#5 share one hash prefix and #6/#7 share one hash prefix, with `dlbot` and `aria2-direct` active. Existing duplicate files were not deleted.

### Follow-up (2026-12-04, cookie-jar runtime and Karigori migration) **[C]**

Problem: Karigori lesson downloads depended on a plaintext Netscape cookie file at `/etc/dlbot/profiles/karigori-cookies.txt`, and refreshing it meant copying plaintext cookies onto the server again. Fix: `cookie-jar` from `snowfox-rubait/cookie-master-bot` was deployed to LXC 255 (`/usr/local/bin/cookie-jar`, home `/var/lib/dlbot/cookie-jar`, identity `/etc/dlbot/cookie-jar/identity.txt` `0600` for `dl`, public key `age1td8t8nmtxrvn8wvv0r8c00fzmxs5hdmu5z057gs67f0twgkzmvcs4sn7lq`). The bot now imports owner private-chat Cookie Master Bot encrypted bundle `.json` documents through `cookie-jar import`; profiles with `cookie_jar_site`/`cookie_jar_profile` materialize a short-lived runtime cookie file per job for yt-dlp, gallery-dl, aria2, and scripts (`DLBOT_COOKIE_FILE`), while legacy static profiles still work. The existing Karigori plaintext cookie was encrypted inside LXC 255 to the jar public key, imported as `www.karigoripathsala.com / Default`, and verified by materializing it back and comparing bytes with the original. The live `karigori` profile was then switched to `cookie_jar_site = "www.karigoripathsala.com"` / `cookie_jar_profile = "Default"`, `dlbot` was restarted, the bot resolved a temporary runtime cookie path for the profile, and the plaintext cookie file was removed. Verification: 69 unit tests passed; lab PR #5 merged as `0da1e29`; after deploy `dlbot` was active and connected as `@downloader96bot` with owner claimed. Rollback: restore `/etc/dlbot/profiles/karigori.toml.bak-20261204-cookie-jar` and place a fresh static cookie file again, or redeploy the previous `main` code with the runbook §4 procedure.

### Follow-up (2026-12-04, cookie list and override) **[C]**

Problem: cookie selection was correct but opaque: bundles already carry site/profile metadata, yet the bot had no `/cookie list`, and a job could not explicitly override which jar entry to use when several entries exist. Fix: keep bundle metadata as the canonical identity (no duplicate user-typed import name), add `/cookie list` showing `site / profile`, jar ID, saved time, and bot profiles using each entry, and accept `cookie=site/profile` on download commands as a one-job override. Selectors may also be a unique jar ID or profile name; ambiguous or unknown selectors are rejected before queueing. Default selection remains host rule → bot profile → `cookie_jar_site`/`cookie_jar_profile`. Verification: 70 unit tests passed; branch `feat/cookie-list-override` deployed to LXC 255 with `dlbot` and `aria2-direct` active and journal `connected as @downloader96bot; owner claimed`, `recovery: {}`. Rollback: redeploy the previous `main` code with the runbook §4 procedure; jar contents and profile config are unchanged.

### Follow-up (2026-12-04, cookie dispatch and download dependencies) **[C]**

Problem: `/cookie list` appeared in the command menu and help, but the command returned unknown because `Bot.cmds` did not map `cookie` to `c_cookie`. Fix: add the dispatch entry and a regression test asserting every command-menu command is dispatched. Dependency hardening: install yt-dlp with `default,curl-cffi,deno` extras (EJS scripts, impersonation support, Deno runtime), add `requests[socks]` for gallery-dl proxy support, and provision AtomicParsley plus rtmpdump alongside ffmpeg/aria2. Arbitrary third-party yt-dlp/gallery-dl plugins were not bulk-installed; plugins are executable code, so only the existing Karigori yt-dlp plugin remains installed. Verification: 75 unit tests passed; deployed to LXC 255 with `dlbot` and `aria2-direct` active, installed code contains the cookie dispatch, `cookie-jar list` shows the Karigori entry, and Deno/curl_cffi/Cryptodome/socks imports verify in the venv. Rollback: redeploy the previous `main` code with the runbook §4 procedure; jar contents and profile config are unchanged.

Problem: explicit cookie selection still had to be repeated for every job on the same site/tool, and queued jobs did not say which cookie was used or why. Fix: scoped cookie pins. An explicit `cookie=site/profile` selection is validated (exactly one jar entry; materialized cookies not all timestamp-expired), stored as a pin keyed by adapter/script + normalized host, and reused for later jobs in that scope. Explicit `p=profile` overrides a pin for that job; otherwise precedence is explicit cookie, pin, domain-rule profile, then none. Pins store only the selector and jar saved time, so re-importing the same site/profile updates the pinned entry automatically. `/cookie pins` lists pins, `/cookie unpin <host|all>` clears them, and queued messages plus `/status <id>` detail report the cookie used and selection source. Server-side cookie revocation remains unobservable; missing or timestamp-expired pinned cookies fail closed. Verification: 78 unit tests passed. Rollback: redeploy the previous `main` code with the runbook §4 procedure; DB meta `cookie_pins` is ignored by older code.

Problem: yt-dlp video jobs downloaded only the media file, leaving description/thumbnail/subtitle handling to separate manual steps. Fix: video presets now always pass `--write-description`, `--write-thumbnail`, `--convert-thumbnails jpg`, `--write-subs`, `--write-auto-subs`, `--sub-langs en`, `--sub-format vtt/srt`, `--embed-subs`, `--embed-thumbnail`, `--merge-output-format mkv`, `--remux-video mkv`, and `--no-write-playlist-metafiles`. MKV is used because it reliably carries embedded subtitle tracks and attached cover art across codecs; `--write-thumbnail` keeps the separate thumbnail file after embedding. The subtitle parser was extracted to `dlbot/subtitles.py` and shared by `sub.py`; after yt-dlp succeeds, the adapter parses `.srt`/`.vtt` files into `transcripts/*.txt` and deletes raw subtitle files only after a non-empty transcript is written. The audio preset is exempt. Verification: 80 unit tests passed. Rollback: redeploy the previous `main` code with the runbook §4 procedure.

### Follow-up (2026-12-05, /files browser) **[C]**

Problem: finished files could only be retrieved over SFTP/LAN; the owner wanted to download them from the phone through Telegram. Review constraints: files-stay-home is a design boundary with `sub.py` as the sole send-back exception; Telegram `callback_data` is capped at 64 bytes so paths cannot ride in buttons; the existing `pending_pop` is one-shot destructive and cannot drive pagination; `send_document` hardcoded `text/plain` and shared the 65 s client timeout, which a 49 MB upload would exceed; and still-downloading partials look like finished files in a plain listing. Fix: `/files [job-id]` opens an inline-keyboard browser jailed to `/srv/downloads` (paths resolved with containment checks; symlink escapes and non-regular files are invisible and unsendable), with server-side menu sessions in the `pending` table (`pending_get`/`pending_delete`, sliding TTL), 10 entries per page, newest job folders first, a confirm card (name, size, modified) before any upload, single-flight uploads with a cancel button, size-scaled timeout and one `retry_after` retry, a 49,000,000-byte send limit, partials refused, and sendability re-checked at upload time. `send_document` now guesses MIME type and accepts a per-upload timeout. Config gained `[files]` (`page_size`, `max_send_bytes`, `session_ttl_seconds`); in-bot help, command menu, README, and runbook updated. Verification: 90 unit tests passed (10 new: jail/traversal, symlink escape, FIFO exclusion, partial refusal, size boundary, pagination edges, confirm-then-upload flow, oversize card, expired session, non-owner callback). Deployed to LXC 255 via the runbook §4 procedure; `dlbot` active with journal `connected as @downloader96bot; owner claimed`, `recovery: {}`; `getMyCommands` returns 20 commands including `files`; in-container checks as user `dl` listed 23 root entries newest-first, confirmed escape blocking, and passed `check_sendable` on a real file. Not yet done: a live Telegram tap-through and real upload by the owner. Observed unrelated: startup logged `setMySettings: BOT_GUESTCHAT_FRAGMENT_USERNAME_REQUIRED` while `getMe` still reports `supports_guest_queries=true`; the guest-mode live test remains open. Rollback: redeploy the previous `main` code with the runbook §4 procedure; the `[files]` config is ignored by older code and menu sessions expire on their own.

### Follow-up (2026-12-06, tool candidate review) **[C]**

Context: the owner is exploring wider download capability and proposed pre-installing tools from a 54-entry candidate list so setup is not needed at the moment of need. Review outcome: no bulk install. The bot only runs named adapters and server-registered scripts, so an unregistered binary adds no capability; the wiring (script registration, SSRF/scan compatibility, progress handling, tests) is the real work and is done at trial time, while installation itself is minutes. Candidates are therefore documented by name with activation criteria, and fetched/wired only on evidence. Failed-job history at review time showed cookie problems (429, private video) and pre-plugin Karigori URLs — no PO-token failures.

| Candidate | Status | Activation trigger |
| :--- | :--- | :--- |
| `bgutil-ytdlp-pot-provider` | Future possibility | YouTube PO-token / bot-check failure after cookies are wired |
| `gdown` | Future possibility | Google Drive link fails the quota/confirm flow under yt-dlp |
| `megatools` | Future possibility | MEGA link (no current adapter covers MEGA) |
| `N_m3u8DL-RE` | Future possibility | HLS/DASH URL yt-dlp cannot finish |
| MKVToolNix (`mkvmerge`) | Future possibility | Demonstrated FFmpeg muxing failure |
| yt-dlp plugins (`yt-dlp-getpot-wpc`, `yt-dlp-plugins` ecosystem), gallery-dl sources (`module-sources`, `gdl-extractors`), Streamlink plugins (`streamlink-ttvlol`, `nicochannel`, `asobistage`) | Future possibility, per-plugin review only | Specific site failure; pinned commit; never bulk-activated (plugins are executable code; only the owner's Karigori plugin is installed) |
| `rclone`, StreamFab | Excluded by owner (2026-12-06) | — |
| `mp4decrypt`, Shaka Packager (decryption use) | Rejected | DRM stripping is out of bot scope; the pipeline downloads via extractors and remuxes with FFmpeg |

Already installed and wired, so not candidates: yt-dlp (`default,curl-cffi,deno` extras, incl. `yt-dlp-ejs`), gallery-dl, aria2, curl, FFmpeg, AtomicParsley, rtmpdump. Trial path for any future candidate: pinned version, registered script in `scripts.toml`, SSRF/scan pipeline compatibility, tests, and a follow-up entry here.

### Follow-up (2026-12-06, gdown/megatools pre-wired as scripts) **[C]**

Context: after the candidate review above, the owner chose to pre-wire the two candidates covering real gaps (MEGA had no adapter; Drive was partial) so the capability is ready before it is needed. Fix: `scripts/drive.py` (gdown `>=6` added to the bot dependencies; file and folder downloads; `DLBOT_COOKIE_FILE` passed as gdown's cookies file when a job profile supplies one) and `scripts/mega.py` (megatools `megadl`; added to `provision.sh` and installed in LXC 255). Both re-validate their host allowlist, keep output inside the job directory, and are registered in `scripts.toml` by `install.sh` (180-minute timeouts); `/script` lists them and `/help` documents them. Bare links still route through the classifier — the scripts are the explicit fallback via `/script drive.py <url>` and `/script mega.py <url>`.

Problems found during verification: (1) naming the Drive script `gdown.py` shadowed the gdown package (`sys.path[0]` is the scripts directory), so it was renamed to `drive.py`; the stale `gdown.py` registration was removed from the server. (2) That removal's regex mangled `scripts.toml` (the `args = []` bracket ended the match early), crashing dlbot at startup with a TOML parse error; the file was rewritten with the three valid script blocks and the service recovered — edit TOML structurally, not by regex. (3) gdown's multi-line exception left a fragment as the job error; the script now reports the first line only.

Verification: 99 tests pass (9 new script-contract tests). In-container smoke as user `dl`: bad hosts exit 2 with a clear message; an invalid Drive ID and an invalid MEGA link exit 1 with clean one-line errors and no files produced; `dlbot` and `aria2-direct` active after deploy. A successful real download still needs the owner's live test with actual Drive/MEGA links. Rollback: remove the two `scripts.toml` blocks and script files; the gdown dependency and megatools package are inert without the scripts.

### Follow-up (2026-12-06, sub.py language list/selection) **[C]**

Problem: `sub.py` only downloaded English subtitles, so the owner could not see which subtitle languages a video offered or choose another language. Fix: registered scripts gained an opt-in `user_args` flag; `c_script` collects bounded extra tokens only for scripts that enable it, and `ScriptAdapter` appends them after `-- <url>` as argv elements (no shell). `sub.py` enables `user_args`: no selection defaults to `en`, `list` runs yt-dlp `--dump-single-json` and writes `transcripts/subtitle-languages.txt` with manual/auto language codes and formats (subtitle URLs are not included), and one validated language code (for example `bn` or `pt-BR`) downloads only that language. `all`, comma lists, regex selectors, and option-like tokens are refused. In-bot help, README, runbook, and `scripts.example.toml` were updated; the live `scripts.toml` sub.py block was migrated structurally and TOML-validated before deploy.

Verification: 105 tests pass (6 new: selection validation, language-list formatting without subtitle URLs, list/download script modes, bot user-arg gating, adapter argv). Deployed to LXC 255 via the runbook §4 procedure; `dlbot` active with `connected as @downloader96bot; owner claimed` and `recovery: {}`. In-container smoke as user `dl` with the bot's clean-env PATH: `all` exits 2 with usage guidance; `list` on a public test video returned manual `de`/`en` and auto `de`/`en`; explicit `en` produced a transcript; `bn` on that video exits 2 with a clear no-subtitles message. Rollback: redeploy the previous `main` code and remove `user_args = true` from the sub.py block; old code ignores the key and extra selections are ignored/refused by the older script contract.

### Follow-up (2026-12-06, sub.py last<n> batch mode) **[C]**

Problem: the owner wanted English subtitles from the last N videos of a channel, with N selectable rather than fixed at 100. Fix: `sub.py` selections now accept `last<n>` (n = 1..500) with an optional language token (`last250 bn`; no language means `en`). Batch mode normalizes YouTube channel handles to `/videos`, enumerates with yt-dlp `--flat-playlist`, processes videos sequentially in one script job with per-video failure isolation and a checkpoint file, writes transcripts under `batch-transcripts/`, and sends back `transcripts/batch-index.txt` plus `transcripts.zip` instead of up to N separate documents. The sub.py script timeout was raised to 360 minutes for batch runs; single/list modes remain bounded by their subprocess timeouts. In-bot help, README, runbook, `scripts.example.toml`, and the live `scripts.toml` sub.py block were updated (live block migrated structurally and TOML-validated).

Verification: 109 tests pass (4 new: last<n> parsing bounds, channel URL normalization, batch index/zip creation, batch zip send-back). Deployed to LXC 255 via the runbook §4 procedure; `dlbot` active with `connected as @downloader96bot; owner claimed` and `recovery: {}`. In-container smoke as user `dl`: `last501` exits 2; `last3` on `@full-swing` enumerated 3 videos, downloaded 2 English transcripts, and marked the run partial because the first video hit HTTP 429 — the index and zip were still produced. Rollback: redeploy the previous `main` code and restore the sub.py `timeout_minutes`/`send_files` values; batch output directories are inert without the new script mode.

### Follow-up (2026-12-07, topic-based /help with tappable topics) **[C]**

Problem: `/help` was one growing string in `bot.py`, so every new feature made the same message longer and harder to maintain. Fix: help lives in `bot/dlbot/help_topics.py` as `HELP_TOPICS` (download, scripts, cookies, torrents, jobs, files, server). `/help` sends only the generated index with inline topic buttons (`h:<topic>` callbacks, edited in place, with a “← All topics” back button); `/help <topic>` sends one topic, with singular/plural aliases (`file`/`files`, `script`/`scripts`, etc.) and an unknown-topic reply that shows the index. `c_help` now uses its argument instead of ignoring it, and `on_callback` handles the `h:` prefix before the pending-token path. The scripts topic also records the earlier help gaps: `last<n>` range (1..500) and channel `/videos` normalization, batch index + zip with the 20 MB script send-back limit, script profile/cookie selectors, private Drive cookie support, and MEGA password-protected links unsupported. The command-menu `help` description is now `Help: /help [topic]` and `script` now names `sub.py|drive.py|mega.py`.

Verification: 111 tests pass (2 new: help index/topic/alias/unknown, help callback edit/back; the intake-feature test now checks coverage across topics and that every menu command is named in exactly one topic). Deployed to LXC 255 via the runbook §4 procedure; `dlbot` active with `connected as @downloader96bot; owner claimed` and `recovery: {}`. In-container smoke: the installed `help_topics` module renders the index (565 chars) and all seven topics (88–999 chars each, under the 4,000-character send limit), the installed `COMMAND_MENU` carries the new help/script descriptions, and `dlbot`/`aria2-direct` are active. The Telegram-side `getMyCommands` result was not read back in this session (startup calls `setMyCommands`; a live tap-through is still the owner's check). Rollback: redeploy the previous `main` code; the `h:` callback prefix is inert without the new handler.

### Follow-up (2026-12-07, Batch 1+2 button UX) **[C]**

Problem: most bot actions still needed typed IDs/arguments (`/status <id>`, `/cancel <id>`, `/limit 2M`, `/cookie unpin <host>`, `/script <name> <url> <args>`). Fix: inline-button UX across the bot, reusing the existing callback pattern (`h:`/`j:`/`f:`/`x:` prefixes, owner-only callbacks, `editMessageText` in place):
- `/queue` lists jobs with tappable `#id` buttons (view detail) plus Cancel all with a Yes/No confirm; `/status` with no id lists recent jobs with `#id` buttons; job detail (`v:<id>`) edits in place with action buttons.
- Job messages gain a Browse files button (`b:<id>`) when the job has a folder; `/disk` largest-dir lines get the same button when the directory maps to a job.
- `/limit` with no arguments shows tappable speed (Off/500K/2M/5M) and concurrency (Jobs 1/2/3/5) buttons (`l:` callbacks) that set the value and re-render.
- `/cookie pins` and `/cookie list` show an Unpin button per pin (`u:<host>`) plus Unpin all with a confirm step.
- New `/server` command (menu entry 21) sends a tappable panel: Logs, Disk, Health, Info, Rules, Update; Update asks first.
- `/script` with no arguments lists scripts as buttons; tapping one stores a one-shot `script_pick` in DB meta (15-minute expiry) and asks for the URL, and the next URL message is routed to that script via `c_script`. For `sub.py`, tapping shows English / List languages / Last 10 / Last 100 option buttons first. Typing the full `/script` command still works unchanged.
- Help topics, README, and runbook updated; the help-coverage test now also covers `/server`.

Verification: 117 tests pass (6 new: queue buttons + cancel-all confirm, limit buttons, cookie unpin button, server panel + update confirm, script picker flow consuming the next URL, browse button opening job files; job-button test extended for the Browse row). Deployed to LXC 255 via the runbook §4 procedure; `dlbot` active with `connected as @downloader96bot; owner claimed` and `recovery: {}`. In-container smoke: installed `COMMAND_MENU` has 21 commands including `server`, and the button helpers render queue/limit/server panels. A live Telegram tap-through is still the owner's check. Rollback: redeploy the previous `main` code; the new `v:`/`q:`/`l:`/`u:`/`s:`/`p:`/`b:` callback prefixes are inert without the new handler, and a stale `script_pick` meta key is ignored by older code.

### Follow-up (2026-12-07, guest picker) **[C]**

Problem: in a friend chat, replying to a link with `@downloader96bot <method> <params>` meant typing the download choice up front, and the same YouTube link could legitimately be video, audio, or subtitles. Fix: a bare guest mention (`@downloader96bot` with no method/preset/profile) no longer auto-queues — `on_guest_message` sends a picker to the owner's private chat (Video / Audio / Subtitles / 720p / gallery-dl / Direct / Cancel) backed by a one-shot `guest_pick` pending token, and answers the guest query with "Check your private chat with the bot." Tapping a choice edits the picker to `OK: <choice>` and enqueues with that method/preset; Subtitles runs `c_script("sub.py <url>")` (default English transcript). A mention with a method still queues directly, and guest media replies are unchanged. Picker tokens are one-shot (consumed by `pending_pop`) and stale rows are pruned by the 24-hour `pending_gc`. Help topics, README, and runbook updated.

Verification: 120 tests pass (3 new: bare mention sends the picker and queues nothing, picker Audio enqueues `ytdlp`/`audio` and consumes the token, picker Subtitles runs `sub.py <url>`). Deployed to LXC 255 via the runbook §4 procedure; `dlbot` active with `connected as @downloader96bot; owner claimed` and `recovery: {}`. In-container smoke: installed `on_guest_message`/`on_callback` carry `guest_pick` and the download help topic mentions the picker; `dlbot`/`aria2-direct` active. (Note: two smoke attempts first failed on the smoke check itself — `HELP_INDEX`/`HELP_TOPICS["download"]` is a dict, not the topic text; the installed code was correct.) A live Telegram tap-through (reply with bare mention in a friend chat, tap a choice, watch the job) is still the owner's check. Rollback: redeploy the previous `main` code; a bare mention then auto-queues again, and an unconsumed `guest_pick` pending row is inert without the new handler.

### Follow-up (2026-12-12, /movetopc restricted rsync migration) **[C]**

Problem: finished downloads accumulated in LXC 255 (`/srv/downloads`, 2.0 GB clean at setup) and moving them to the PC was manual SFTP. Owner asked for a one-command migration: check the PC is alive and has enough free space, copy all downloaded files to `~/Downloads/downloaderBot/`, then delete the server copies.

Design: `/movetopc [dry] [only:<job-folder>]` enqueues the registered `movetopc.py` script (`needs_url=false`, `user_args=true`, report sent back as `movetopc-report.txt`). Only DB jobs in state `clean` are selected; active/paused/scanning/quarantined/failed/cancelled jobs are never touched. Preflight proves PC liveness and free space (selected bytes + 1 GB margin) before any copy. Each job folder is rsynced to `~/Downloads/downloaderBot/<job-folder>/`, the PC sha256 manifest must exactly match the server manifest, and only then is the server folder deleted. A PC folder that already exists with different content is a collision (skip, source kept); symlinks/non-regular files refuse that job; a lock file prevents concurrent moves.

Transport problem and fix: the first design (firewall pinhole `bots → 192.168.1.197:22` + restricted receiver key) was applied via `iac/firewall_bots.py` and verified converged, but LXC→PC SSH still timed out. Diagnosis: the pinhole rule matched packets, PC UFW already allowed SSH (`limit tcp 22` from anywhere; a temporary narrow UFW allow for `10.60.60.10` was added with owner approval and later removed), the OpenWrt LAN zone masquerades `bots → lan` traffic to `192.168.1.129`, and new wired→wireless inbound to the PC is blocked (Wi-Fi AP isolation; PC outbound to Proxmox/router works, router/Proxmox inbound to PC does not). The pinhole was therefore removed from the router and from IaC desired state (the IaC converge script does not delete sections absent from desired state, so the live section was deleted explicitly with a config backup, `fw4 check`, commit and reload). Final transport needs no new pinhole: the PC runs a user service `movetopc-tunnel.service` that SSHes to `dl@10.60.60.10` over the existing admin pinhole and reverse-forwards PC sshd to `127.0.0.1:2222` in LXC 255. Keys are dedicated and restricted on both ends: PC tunnel key → LXC `restrict,port-forwarding,permitlisten="127.0.0.1:2222"` (no shell); bot key `/etc/dlbot/movetopc_ed25519` → PC receiver `~/.local/bin/movetopc-receiver` (`from="127.0.0.1",restrict,command=...`) allowing only free-space, folder manifest, and `rrsync -wo` into `~/Downloads/downloaderBot` (no shell; verified `id` is refused). `rrsync` disables rsync `-s/--protect-args` — first fake-job attempt failed on that and kept the source, as designed; the flag was removed.

Verification: 125 unit tests pass (5 new movetopc tests: menu/dispatch, command enqueue, arg validation, manifest/symlink refusal, clean-only selection). Deployed to LXC 255 via `install.sh`; `dlbot`/`aria2-direct` active, connected as @downloader96bot, `getMyCommands` includes `movetopc`. Live dry-run as `dl`: PC alive, 104.6 GB free, 25 clean folders / 89 files / 2.0 GB would move, nothing copied or deleted. Live fake-job test (`9999-movetopc-test`, 2 files / 1.0 MB, inserted as a clean DB row): copied to the PC, manifest-verified, source deleted, PC copy inspected and then removed, fake DB row removed. Real downloads were not moved; the owner runs `/movetopc` when ready. Rollback: remove the `movetopc.py` script registration/`[movetopc]` config and stop the PC tunnel service; no firewall change to revert.

UI follow-up (2026-12-12): owner noted the movetopc job initially looked like a download (cookie line in the queued message, speed/ETA progress from the generic script watcher). Fixed: movetopc jobs skip cookie reporting/materialization and directory-size watching; queued/running/finished messages and the report caption are Move-to-PC specific. Help menu/topics and README/runbook already covered `/movetopc` from PR #37 and were amended with this UI note.

Rerun/outage follow-up (2026-12-12): owner ran the real `/movetopc` (job 10000): 25/25 folders, 89 files, 2.0 GB moved and verified, sources deleted; PC `~/Downloads/downloaderBot` holds all 25. Two reruns (10001/10002) during a PC power outage failed at the df preflight (tunnel down) and listed every already-moved clean DB row as "skipped (missing on server)", with the last skipped line masking the real error. No data loss: outage hit preflight, nothing copied or deleted. The stale pre-outage tunnel session also held `127.0.0.1:2222` in the LXC (`remote port forwarding failed` on the PC) until killed; `ClientAliveInterval 30`/`ClientAliveCountMax 3` now set in LXC sshd drop-in so it self-clears. Fixed in code: missing clean folders count as already-moved info, previous movetopc report folders are excluded, empty selection succeeds without contacting the PC, and the real failure reason is printed last.

Trash/delete follow-up (2026-12-12): owner asked how to delete what remains in bot storage and specified a two-step model: moved files are automatically parked in `trash/`, and `/delete` deletes only what is in `trash/`. Implemented: movetopc moves verified sources to `/srv/downloads/trash/<dirname>` instead of deleting; `/delete` lists trash entries/sizes with a confirm card and empties only `trash/` (jailed, symlinks unlinked not followed). Help/menu/README/runbook updated; 128 tests pass.
Problem log (2026-12-12, movetopc hardening): (1) Job UI looked like a download — cookie line plus fake speed/ETA from the generic script watcher; fixed with migration-specific queued/running/finished messages, no cookie materialization, report caption (PR #38). (2) Reruns during a PC power outage failed at df preflight and listed already-moved rows as skipped, masking the real error; fixed already-moved-as-info, empty-selection offline success, real error last, previous movetopc folders excluded (PR #39). (3) Stale pre-outage tunnel session held 127.0.0.1:2222 in the LXC, blocking tunnel reconnect; cleared manually, sshd ClientAliveInterval/CountMax drop-in added so it self-clears. (4) Hotfix installed movetopc.py dl-owned and the adapter refused it ("script must be root-owned"); restored root:root 755 — always deploy via install.sh, never hand-chown scripts to dl. (5) No way to delete leftovers from Telegram; owner specified trash model — verified sources park in trash/, /delete empties only trash/ after confirm.
