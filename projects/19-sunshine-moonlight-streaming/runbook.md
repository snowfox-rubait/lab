# Runbook — Sunshine / Moonlight

Procedures verified 2026-12-13/14. Read the pairing section before pairing
anything; the order of operations is the whole trick.

## 1. Sunshine configuration (PC)

Config: `~/.config/sunshine/sunshine.conf` (template:
[config/sunshine.conf.template](config/sunshine.conf.template)). Key points:

- `capture = wlr`, `encoder = vaapi`, `upnp = disabled` — without these,
  first start hangs in capture probing and opens no ports.
- `hevc_mode = 1`, `av1_mode = 1` — **1 means do NOT advertise**. HD 530
  HEVC encode fails and aborts Sunshine; H.264 VAAPI only. Force H.264 in
  Moonlight too.
- `csrf_allowed_origins` must include the web-UI origins actually used
  (`https://192.168.1.197:47990`, `https://100.116.246.13:47990`), or
  user creation / PIN POSTs fail with "internal error".
- `address_family = both` for dual-stack (IPv6 test). History: it was set
  to `ipv4` on 2026-12-13 after Moonlight auto-discovered the PC over mDNS
  by IPv6 while ufw only allowed IPv4 sources, so pairing never reached
  Sunshine. With the IPv6 ufw rules in place, `both` is correct.
- `min_log_level = debug` is still on from bring-up. Remove at a quiet
  moment; any config change needs a Sunshine restart, and a restart drops
  an active stream.

Service: `systemctl --user status sunshine.service` (enabled at login).
Check listeners before restarting: no UDP listeners = no active stream.

## 2. PC firewall (ufw)

Two rule sets; templates in [config/](config/), live copies in the PC home
directory. Apply as root via `pkexec` (owner approves dialog). The
tmux-sudo exception is only for when the owner is remote and types the
password himself; never enter it for him.

1. LAN/Tailscale set — `~/sunshine-ufw.sh`: streaming ports + web UI from
   `192.168.1.0/24` and `100.64.0.0/10` only.
2. IPv6 WAN set — `~/sunshine-ipv6-ufw.sh`: TCP 47984/47989/48010 and UDP
   47998/47999/48000/48002/48010 from `::/0`. **47990 excluded on purpose.**

Verify by reading back `/etc/ufw/user6.rules` (IPv6) / `ufw status`.

## 3. Router IPv6 pinhole (OpenWrt)

Router is reached from the PC: `ssh router` (OpenWrt 25.12.6, mt7621).
Full snippet: [config/openwrt-uci-pinhole.sh](config/openwrt-uci-pinhole.sh).
Essence:

- Back up first: `cp /etc/config/firewall /etc/config/firewall.bak-sunshine-ipv6`
  (only if the backup does not already exist).
- Two named UCI sections, `firewall.sunshine_ipv6_tcp` and
  `firewall.sunshine_ipv6_udp`: `src=wan`, `dest=lan`, `family=ipv6`,
  `dest_ip=::c77/::ffff:ffff:ffff:ffff`, `target=ACCEPT`, `dest_port`
  space-separated (TCP `47984 47989 48010`, UDP
  `47998 47999 48000 48002 48010`). Two rules because the TCP/UDP port
  sets differ.
- The masked `dest_ip` matches only the host suffix (`::c77`), ignoring
  the first 64 bits, so the pinhole **survives ISP prefix rotation**.
  fw4/nft renders it as `ip6 daddr & ::ffff:ffff:ffff:ffff == ::c77`.
- `uci commit firewall && /etc/init.d/firewall reload`, then verify:
  `nft list chain inet fw4 forward_wan | grep Sunshine` — both rules
  present, counters start at 0.
- Rollback: `uci delete firewall.sunshine_ipv6_tcp;
  uci delete firewall.sunshine_ipv6_udp; uci commit firewall;
  /etc/init.d/firewall reload`.

Note: the older `Allow-SSH-Alt-IPv6-PC` rule hardcodes the full current
prefix and breaks on rotation; converting it to suffix match is an open
item. Do not open 47990 in any WAN rule.

## 4. Verify the IPv6 path from outside

Before involving Moonlight, prove each layer:

1. PC-local: `curl http://[2400:f940:195d:c09b::c77]:47989/serverinfo`
   returns XML with `SUNSHINE_SERVER_FREE`.
2. External (from off-LAN): `GET /serverinfo` on GUA port 47989 returns
   HTTP 200. A control probe to a known-open port (SSH alt-port) proves
   the test method itself if Sunshine times out.
3. Router counters: `nft list chain inet fw4 forward_wan | grep Sunshine`
   — TCP counter increments with each probe.
4. Bare RTSP `OPTIONS` to 48010 gets **no reply**; that is normal outside
   a session. A forwarded SYN (counter increment) is the success signal.
5. Phone network must actually have IPv6. If Moonlight cannot reach the
   host at all and no packets hit the router counter, check the phone
   network first (e.g. test-ipv6.com) before changing PC/router config.

In Sunshine's log (`~/.config/sunshine/sunshine.log`), requests with
`Host -- [2400:f940:195d:c09b::c77]:47989` and a Moonlight user-agent
prove the phone is arriving over IPv6.

## 5. Pairing a Moonlight host entry

Facts that shape the procedure:

- A manually added Moonlight host is a **new entry needing a fresh PIN**,
  even for the same Sunshine host with an already-paired entry.
- Entering the PIN in the web UI on the same phone fails if Moonlight is
  backgrounded while switching to the browser: the pairing session dies.
  Split-screen (Moonlight + browser both visible) is the workaround that
  keeps Moonlight alive — this is the designed flow, with the normal
  `sunshine.service` running throughout.
- The web UI (47990) is never WAN-open, so remote web-UI PIN entry needs
  phone Tailscale up and `https://100.116.246.13:47990`.
- `POST https://127.0.0.1:47990/api/pin` from the PC returns **401**
  without web-UI credentials. There is no unauthenticated localhost path.
- **Exact-one paired-record rule (root cause, found 2026-12-14 ~18:12
  +06):** this Sunshine build (2026.914.233613, Omarchy) accepts a
  client certificate only when **exactly one** enabled record in
  `sunshine_state.json` `root.named_devices` matches it. Duplicate
  entries holding the same client cert make HTTPS verification fail:
  log `SSL Verification error :: Client certificate identity is not
  enabled`, Moonlight shows 401 "Certificate verification failed" and
  issues a fresh PIN. Every re-pair appends another duplicate of the
  same cert, so each attempt poisons the next — this, not (only)
  trust-list reload timing, caused the 2026-12-14 pairing loop. Even
  split-screen web-UI PIN entry "succeeded" server-side and still
  401'd while duplicates existed. **Fix that worked:** stop
  `sunshine.service`, dedupe `named_devices` by cert to exactly 1
  (backup the state file first; never print cert material), start the
  service, tap the host — no PIN needed. Owner then paired/streamed
  successfully ~18:16 +06.
- **Do not loop stdin-PIN mode (`sunshine -0`) for a new host entry.**
  It worked once on 2026-12-13, but on 2026-12-14 repeated cycles all
  completed server-side while Moonlight kept issuing PINs, accumulating
  the duplicates above. Leaving `-0` serving also stalls its HTTP
  server at the next "Please insert pin:" prompt (listeners up,
  `serverinfo` empty, backlog grows), and instance swaps mid-handshake
  break registration. Server-side phase completion is not pairing.
- **Restarting Sunshine invalidates the PIN already shown in Moonlight.**
  Any PIN issued before an instance swap is dead; never ask for it again.
- Before any pairing attempt, check the paired-device count: more than
  one enabled entry for the same client cert guarantees 401 (exact-one
  rule above). Dedupe first, then pair once.
- Moonlight entries for LAN/Tailscale/IPv6 merge into one `snowfox`
  host/pairing state phone-side, so a broken pairing state breaks all
  paths at once (the Tailscale entry failed as collateral 2026-12-14).
- Stale pairing session: Moonlight error 409 "A pairing session with
  this uniqueid already exists" means Sunshine holds an abandoned
  pairing session in memory. Restart `sunshine.service` to clear it.

Preferred sequence (split-screen web UI, service stays up):

1. Ensure `sunshine.service` is active and `serverinfo` answers. Do not
   swap Sunshine instances at any point in this sequence.
2. Phone Tailscale on. Split-screen: Moonlight on top, browser below.
3. Browser: `https://100.116.246.13:47990`, log in, open the PIN page,
   leave it ready.
4. Tap the new host entry in the Moonlight half; type the PIN it shows
   into the web-UI half and submit. Stay in split-screen until the app
   list appears.
5. Confirm in the log: pairing phases, then HTTPS requests with the
   client certificate verified and **no**
   `Client certificate identity is not enabled` line. Only then tap
   **Desktop**.

Status: split-screen web-UI entry was attempted 2026-12-14 evening; it
completed server-side but still 401'd until duplicate paired records
were deduped to exactly 1 (exact-one rule above), after which the owner
paired/streamed successfully ~18:16 +06 over Tailscale. The IPv6 A/B
itself was abandoned ~18:03 +06. Do not record pairing as done until
Moonlight shows the app list / streams.

## 6. Streaming

- Moonlight: force H.264. Desktop app entry for the full desktop.
- Keyboard: **repeated three-finger tapping** in Moonlight Android
  opens the on-screen keyboard. A single three-finger tap does not
  trigger it on the owner's realme P1 5G — keep tapping with three
  fingers until it opens (owner-confirmed 2026-12-14 22:35 +06;
  supersedes the earlier "gesture does not work" note). Same gesture
  hides it. Hacker's Keyboard as default IME gives Esc/F-keys/arrows.
- Zoom: official Moonlight Android has **no pinch zoom/pan**
  (iOS-only); pinch drags/scrolls on the PC. For small Godot UI text,
  lower the stream resolution (e.g. 720p) instead of zooming. The
  Artemis fork (ClassicOldSong/moonlight-android) advertises view
  pan/zoom and easy soft-keyboard switching, but is untested here and
  pairs as a separate client with its own certificate — it needs its
  own exactly-one paired record (§5) and can coexist with official
  Moonlight only if each cert has exactly one record.
- Home: use the LAN entry `192.168.1.197`; pause phone Tailscale or its
  subnet routes, otherwise phone→LAN hairpins via pve (source appears as
  192.168.1.2) and adds latency.
- Remote: Tailscale entry `100.116.246.13` or IPv6 entry
  `2400:f940:195d:c09b::c77` (prefix may have rotated — re-read the PC's
  current global IPv6 over Tailscale SSH before assuming).
- Baseline for comparison: Tailscale direct (not relayed) ping to the
  phone was 128 ms, single sample, 2026-12-14. The IPv6 A/B was
  abandoned 2026-12-14 before any stream measurement; Tailscale is the
  remote path. IPv6 rules/pinhole remain in place, not torn down.

## 7. Diagnostics

| Symptom | Meaning / check |
|---|---|
| Moonlight error: failed to connect to `100.116.246.13` from a `10.x` carrier source | That is the **Tailscale entry** and phone Tailscale is offline; traffic bypassed the tunnel. Check `tailscale status` / `tailscale ping 100.109.178.80` from the PC. Not an IPv6 failure. |
| Add-PC / pairing hangs, listeners up, `serverinfo` empty | A `sunshine -0` instance was left serving and stalled at the PIN prompt. Kill tmux session, start `sunshine.service`. |
| Moonlight keeps issuing new PINs / 401 "Certificate verification failed"; server-side pairing completes each time | Duplicate paired records: log shows `SSL Verification error :: Client certificate identity is not enabled`. This build accepts a cert only when exactly one enabled `named_devices` entry matches it. Stop PIN cycles, dedupe by cert to exactly 1 (backup first), restart service, tap host — no PIN needed (§5). |
| Moonlight error 409 "A pairing session with this uniqueid already exists" | Stale abandoned pairing session in Sunshine memory. Restart `sunshine.service` to clear it. |
| Pairing PIN never accepted / phases never arrive | PIN predated a Sunshine restart (invalidated), or Moonlight was backgrounded. Fresh tap for a fresh PIN with the service left running; split-screen keeps Moonlight alive. |
| Moonlight connects via IPv6 at home and is blocked | mDNS discovery prefers IPv6; ensure `address_family = both` **and** IPv6 ufw rules exist, or use the manual LAN IPv4 entry. |
| Web UI user creation / PIN POST "internal error" | CSRF: add the exact origin to `csrf_allowed_origins`, restart Sunshine. |
| Three-finger tap doesn't open the keyboard | Single tap doesn't trigger it on this phone. Keep three-finger tapping repeatedly until the keyboard opens (verified 2026-12-14). |
| Pinch doesn't zoom the stream | Official Moonlight Android has no pinch zoom/pan (iOS-only). Drop stream resolution to 720p for UI text, or evaluate the Artemis fork (untested; own exactly-one paired record). |
| Stream dies seconds in, encoder error in log | HEVC negotiated. Set `hevc_mode = 1`, `av1_mode = 1`, force H.264 in Moonlight. |
| LAN web UI / stream unreachable from phone at home, SYN-RECV | Tailscale subnet-route asymmetry; check policy rule 5200 (`ip route get 192.168.1.179` should go via Wi-Fi), pause phone Tailscale. |
| External `serverinfo` times out, SSH control probe works | Router pinhole missing/not matching: check UCI sections, zones, family, suffix, ports; check nft counters. |
| Sandbox file-transfer speed looks terrible | Known non-signal: transfers from the Muse sandbox traverse its egress CONNECT proxy (~353 KB/s IPv6 vs ~151 KB/s Tailscale measured 2026-12-13). It does not predict phone↔PC streaming. |

## 8. Rollback / teardown of the IPv6 test

1. Router: delete both UCI sections, commit, reload (section 3).
2. PC ufw: delete the IPv6 rules (commands recorded in
   `~/sunshine-ipv6-ufw.sh` on the PC).
3. Sunshine: `address_family = ipv4` if returning to LAN/Tailscale-only,
   restart service (not mid-stream).
4. Moonlight: delete the IPv6 host entry on the phone.
