# 20 — Phone Bridge Hosting (Proxmox vs Cloudflare)

Android Phone Bridge lets Muse see and operate rubait's phone (realme P1 5G,
ColorOS) over Tailscale. Today the bridge server runs in Termux on the phone
itself, paired with the Phone Bridge app (`io.github.hsd221.phonebridge`).
Rubait does not want Termux open 24/7: battery strain is real.

> **Status (2027-01-01, decision open):** hosting move proposed by rubait
> after coming home. Verdict recorded below; no migration done. Companion
> check-ins, MacroDroid attention/say/punishment/capture macros, and
> Shizuku (13.5, MacroDroid + Phone Bridge authorized) are live on the
> current Termux shape.

## Verdict

**Proxmox if we move it, Cloudflare never — but moving the server may not
fix the battery problem.**

- The Termux process itself is cheap. The strain is the wake lock +
  Tailscale always-on + ColorOS killing/restarting background apps.
  Moving the server to Proxmox removes Termux, but the phone app must
  still hold a live connection to Proxmox over Tailscale — same VPN cost,
  wake lock moves from Termux to the app.
- Cloudflare means a public endpoint that can tap/type/unlock the phone,
  protected only by bolted-on auth, plus a third-party dependency in the
  control path. The trustTailnet exact-peer-IP allowlist work (upstream
  PR #8, merged) exists to avoid exactly that shape. Rejected.
- Proxmox on the tailnet keeps the existing trust boundary: tailnet
  peers only, exact-IP allowlist, own hardware, LXC next to other
  services.

## Open architecture question

Does the bridge app support a reverse/outbound connection to a remote
server, or is it welded to the Termux-localhost shape? If welded, moving
means forking the app transport (upstream PR territory), not just
deploying an LXC. Answer from the code before committing.

## Cheaper battery wins first

1. Drop the Termux wake lock; accept bridge death on lock, restart via
   Termux SSH on demand (proven working when Termux survives).
2. Battery-optimization exemptions for Termux / Shizuku / MacroDroid so
   ColorOS stops kill/restart cycles (restarts cost more than idle).
   Shizuku died silently once on 2027-01-01 and took clipboard read
   with it; re-pairing was needed.
3. Lean on MacroDroid + Shizuku for always-on bits (already resident);
   treat Phone Bridge as on-demand.

## Attention channel (autonomous operation)

Muse working autonomously needs a way to get rubait's attention when
stuck (phone locked, unlock failed, unexpected state), including while
the phone is locked. Existing MacroDroid intent macros cover this:

| Intent | Effect |
|---|---|
| `com.muse.SAY` + `msg` extra | Arbitrary dialog + vibrate + spoken text |
| `com.muse.ATTENTION` | Fixed "BE BETTER" dialog + vibrate + voice |
| `com.muse.punishment` | 5-minute spam-lock (watchdog/SOS/call constraints) |
| `com.muse.CAPTURE` | Screenshot + rear/front photo/video |

Fired via Termux SSH `am broadcast`. Known gap: broadcast intents are
unauthenticated — any app knowing the action string can trigger them.
Secret-extra hardening was reminded 2027-01-01 evening and remains
pending rubait's go-ahead. Locked-screen delivery of dialog/voice
needs a deliberate test.

## Related

- Upstream: hsd221/android-phone-bridge PR #8 (peer-IP allowlist,
  merged 2027-01-01), PR #9 (ColorOS unlock IDs, tightening requested;
  implement + watched device test decided for 2027-01-02).
- Unlock still fails on ColorOS bouncer IDs
  (`UNLOCK_UI_UNAVAILABLE`); lock and Shizuku clipboard read verified
  2027-01-01 night.

Locked-screen test 2027-01-01 23:22 +06: Muse Say fired while locked
woke the screen, dialog showed on lock screen, voice loud, vibration
worked but weaker than expected. Silent mode suppresses voice/vibrate.
Do not use voice attention in sleep hours — it will wake others.

## Deployment (2027-01-02)

Migrated to Proxmox as its own service, per the universal service
granularity standard. This project directory is the service's home.

| Item | Value |
|---|---|
| LXC | 275 `phone-bridge`, Debian 13, unprivileged, nesting=1 |
| Resources | 1 core, 512 MB RAM, 512 MB swap, 4 GB rootfs (local-lvm) |
| LAN | `10.10.10.30/24` on `vmbr1` (Safe Internal), gw `10.10.10.1` |
| Tailscale | Own node `phone-bridge`, `100.97.182.12`, TUN passthrough (`--dev0 /dev/net/tun`) |
| Service | Node 22, upstream `hsd221/android-phone-bridge` built at `/opt/android-phone-bridge`, systemd `phone-bridge.service`, config/state in `/var/lib/phone-bridge` (config 0600) |
| Public URL | `http://100.97.182.12:8787` (tailnet only) |
| Auth | `trustTailnet` exact-peer allowlist: phone `100.109.178.80`, Muse sandbox `100.120.92.89`; `/admin/*` token-only |
| Health | `GET /health` verified `{"ok":true,"protocol":1,"version":"0.4.2-pre.2"}` |

Phone app pairs directly to the Proxmox URL; the Termux-hosted server
is legacy fallback only. Termux home backup before the planned
F-Droid reinstall: phone storage `Muse/backup-2027-01-02/`
(3.1 GB tarball, SHA256 recorded, package lists included).

See [runbook.md](runbook.md) for operations.
