# 🧭 Open Decisions Triage — 2026-12-06

> **Purpose:** Re-baseline the older audit/architecture open-decision notes against current lab `main` and the verified host state of 2026-12-05/06, so stale items stop reading as active work. This triage made no host changes.
>
> **Status legend:** OPEN = still needs a decision or work. DORMANT = real mechanism, premise currently inactive. DEFERRED = intentionally not active. PARTIAL = partly delivered elsewhere. SUPERSEDED = replaced by later verified state. PLANNED = backlog only, not an active problem. PENDING FUTURE = rubait explicitly parked it for later (2026-12-12).

---

## Triage Table

| Item | Status | Evidence | Next trigger |
| :--- | :--- | :--- | :--- |
| Nighttime DNS upstream failover (dnsmasq waits ~2.5s for offline Pi-hole before `1.1.1.3`) | **DORMANT** | Pi-hole LXC 205 is live and the ~2.51s `strictorder` penalty is documented in [Project 07](../projects/07-pihole-dns-sinkhole/README.md), but the midnight shutdown is disabled and rubait confirmed on 2026-12-12 it stays off: the power-manager split keeps `power-manager.sh battery` active every 2 minutes (shutdown when discharging at <=60%, raised from <=50% on 2026-12-12) with the `power-manager.sh time` line commented out. | Re-enabling the time-based shutdown reactivates this as a nightly issue. Until then, keep the `strictorder` fallback; a midnight router cron swap adds state churn on a router without a battery-backed RTC. |
| ISP dual PPPoE session for Mode 3 Multi-WAN (`mwan3`) | **PENDING FUTURE — blocked** | [EXP-002](../projects/01-dual-openwrt-routing/experiments/002-vlan-trunking.md) verifies VLAN 100 transport and Mode 1/2 switching, but marks simultaneous dual PPPoE sessions "Conditional / Unverified" pending ISP BRAS/ONU multi-session policy. [Project 11](../projects/11-multiwan-load-balancing/README.md) remains Stage 1 staged. | ISP confirmation that two concurrent PPPoE sessions are allowed (or a second credential), then an off-peak maintenance window. |
| Live verification of Mode 2 after the masquerade fix | **SUPERSEDED** | The EXP-002 evidence matrix already marks independent Mode 1 & 2 switching verified. The remaining masquerade/policy-routing work belongs to Mode 3 in Project 11, not to Mode 2 browsing. | None. Do not reopen as a Mode 2 item. |
| Host laptop SSH alias `User haw` at `192.168.1.153` | **RESOLVED by retirement (this change)** | `192.168.1.153` is the ThinkPad standby Wi-Fi reservation (audit Topic 18 in [infrastructure-audit-post-mortem.md](infrastructure-audit-post-mortem.md)); verified Proxmox access is `root` via `Host proxmox`. The `haw@thinkpadarchbtw` key identity is a legacy client key, not a separate verified login. | None, unless a real separate `haw` machine is introduced with its own reservation. |
| MQTT / IoT / Home Assistant roadmap (EXP-003) | **PENDING FUTURE — deferred** | `vmbr3`/`ha_iot` are provisioned and inventory marks IoT Wi-Fi "Ready," but activation waits on real ESP32/ESP8266 MACs and the Wi-Fi passphrase. Home Assistant and Mosquitto remain Planned in [inventory.md](../inventory.md). EXP-003 now carries `status: DEFERRED`. The redundant intra-subnet MQTT firewall rule (audit Topic 17) must be fixed before activation, since same-subnet traffic never traverses the router's forward chain. | Supplying real device MACs/passphrase and deciding to run Home Assistant/Mosquitto. |
| Hardware limits documentation | **OPEN — doc corrected in this change** | [resource-planning-and-limits.md](resource-planning-and-limits.md) previously claimed the "complete planned suite" fit comfortably while omitting Immich from the matrix. Immich is held as of 2026-12-06 (6 GB minimum / 8 GB recommended with ML on an 8 GB host). No "no more LXCs beyond X" cap is adopted; the binding constraints are per-service RAM, the single 120 GB disk, and backup. | A hardware/storage change, or a service whose resident RAM breaks the listed-fleet totals. |
| Backups / DBBackup sync (LXC 211) | **OPEN — elevated** | DBBackup remains Planned in inventory. The 2026-12-05 audit found no Proxmox backup jobs, an empty `/var/lib/vz/dump`, no snapshots, and a single disk with pending/uncorrectable SMART sectors. Local backup/restore therefore outranks the Supabase/Neon cold-pull scope. | A backup-first maintenance decision: scheduled `vzdump` to separate storage plus a restore test, before reboot/update work. |
| n8n Phase 5 (Vaultwarden HIBP watchdog) | **OPEN** | [Project 08](../projects/08-n8n-workflow-automation/README.md) Phases 1–4 are done on live LXC 240; Phase 5 remains unchecked. | Building the Bitwarden CLI sidecar and sandbox-testing `bw report password-health`. |
| n8n Phase 6 / Telegram incident dispatch | **OPEN — narrowed** | The downloader-bot alert receiver shipped under [Project 09](../projects/09-telegram-bot-hub/README.md) Phase 2 on 2026-12-02 with a real-sender test delivered. Remaining scope: Proxmox backup, WAN status, and Pi-hole dispatchers, plus observing one natural hub alert. Project 09 Phases 3–4 (interactive callbacks, multi-channel escalation) remain open; no standalone hub daemon exists. | A natural failed/quarantined/disk-low event, or building the remaining dispatchers. |
| Gitea (LXC 260), captive portal (04), OpenWrt WebUI (05), router bot (06), workstation EDR (10), FileBrowser/BookStack/Jellyfin/*Arr, VoIP/mail DMZ | **PLANNED** | Each remains spec/blueprint/backlog in its project doc or [future-roadmap.md](future-roadmap.md); none has live deployment evidence. LXC 260 is free again after the temporary `karigori-test` container was purged. | Explicit prioritization. Captive portal (04) is explicitly pending-future as of 2026-12-12, alongside mwan3 and HA/MQTT. These are backlog, not active faults. |
| Kiwix | **MOVED to Project 17** | Install was directed on 2026-12-06 as lab project 17 at `kiwix.snowfox.live` (LXC 270, `vmbr1`). Completion and ZIM content are tracked in the Project 17 docs, not here. The older "storage tier on vmbr4" placement is superseded. | Project 17 verification, then user-supplied ZIM files. |
| Immich | **HELD** | Held on 2026-12-06 because the weak hardware denies full benefit and ML is resource-heavy. The hold rationale is documented with Project 17/roadmap work; the resource-planning verdict now scopes its totals to exclude Immich. | More RAM/storage, or an explicit ML-off design with measured headroom and a restore test. |

---

## Known Drift Not Fixed Here

- **power-manager IaC:** resolved 2026-12-12. Repo script/cron now match the live host read-back: split `battery`/`time` modes, battery shutdown at <=60% discharging, midnight `time` line commented out (rubait: keep midnight shutdown off).
- **Duplicate counting in the old notes:** Mode 3, EXP-003, and HA/MQTT each appeared three times across the decision list, Project 01 gaps, and backlog sections. The table above counts each once.

## What Would Change These Statuses

ISP concurrent-session confirmation, re-enabling the time-based shutdown, supplying ESP MACs/passphrase, a verified backup plus restore test, Project 17 completion, or a live read-only router/host check contradicting the repo state above.

