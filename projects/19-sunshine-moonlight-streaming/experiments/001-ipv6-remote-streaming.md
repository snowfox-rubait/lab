# Experiment 001 — IPv6 remote streaming alongside Tailscale

- **Dates:** 2026-12-13 (bring-up, LAN/Tailscale) and 2026-12-14 (IPv6 test)
- **Question:** Can native IPv6 (router pinhole to the PC's global address)
  beat Tailscale for remote Moonlight streaming, and is it worth keeping
  alongside Tailscale?
- **Verdict:** **ABANDONED 2026-12-14 ~18:03 +06 — owner sticks with
  Tailscale.** The IPv6 network path was proven layer by layer, but
  Moonlight client-side pairing for the manually added IPv6 host never
  registered, so no IPv6 stream and no latency/jitter A/B measurement
  ever happened. Do not cite IPv6 as faster; there is no measurement.

## Baseline and motivation

- Tailscale path verified working and "surprisingly performant" remotely.
  `tailscale ping` PC→phone on 2026-12-14: **direct** (not relayed),
  128 ms, single sample. Direct-but-slow is exactly the case where native
  IPv6 might help if the latency lives in the WireGuard/NAT path rather
  than the carrier/uplink path; if Tailscale were relayed, IPv6 would be
  the obvious fix, and if the carrier path is the bottleneck, IPv6 gains
  little. The A/B test exists to distinguish these.
- A sandbox file-transfer measurement (~353 KB/s over IPv6 vs ~151 KB/s
  over Tailscale, 10 MB rsync, 2026-12-13) was **not** evidence about
  streaming: both paths traversed the Muse sandbox egress CONNECT proxy,
  which was the bottleneck. Recorded here so nobody re-derives a
  conclusion from it.

## 2026-12-13 — Bring-up (LAN/Tailscale)

Problems found and fixed, in order:

1. **Sunshine first start hung** in capture probing, no ports open.
   Fix: `capture = wlr`, `encoder = vaapi`, `upnp = disabled`.
2. **ufw default-drop** blocked all Sunshine ports. Fix: rule script
   scoped to LAN `192.168.1.0/24` + Tailscale `100.64.0.0/10` only
   (PC has a public IPv6; never internet-wide by default). Applied via a
   temporary tmux-sudo session with the owner typing the password himself
   (remote, pkexec dialog unreachable). Not standing policy.
3. **mDNS/IPv6 trap:** Moonlight auto-discovered the PC and connected over
   its global IPv6, which ufw blocked (IPv4-only rules). Fix at the time:
   `address_family = ipv4`, manual LAN IPv4 entry in Moonlight.
4. **LAN routing asymmetry:** pve advertises `192.168.1.0/24` via
   Tailscale; PC accepted routes, so replies to the phone routed into
   `tailscale0` (SYN-RECV, web UI unreachable). Fix: policy rule 5200
   `to 192.168.1.0/24 lookup main` + persistent unit. Also noted: phone
   Tailscale accepts the LAN subnet route, so phone→LAN hairpins via pve
   (source 192.168.1.2); pause phone Tailscale at home for direct LAN.
5. **Web UI "internal error"** on user creation = CSRF protection.
   Fix: `csrf_allowed_origins` with LAN + Tailscale origins.
6. **Pairing PIN via web UI on the same phone kept failing:** Moonlight
   backgrounded during app switch, pairing session died before the next
   phase. Fix that worked: stop service, `sunshine -0` (stdin PIN) in
   tmux, owner sends PIN, agent types it while Moonlight stays
   foreground; then restore service. (Full protocol in runbook §5.)
7. **HEVC stream crash:** negotiated HEVC, `hevc_vaapi` failed on HD 530
   (`Failed to end picture encode issue: 24`), Sunshine aborted.
   Fix: `hevc_mode = 1`, `av1_mode = 1` (1 = do not advertise), force
   H.264 in Moonlight.
8. Swapping Sunshine from tmux instance back to systemd **mid-session
   killed the stream**. Rule: never swap instances while streaming.

Result: H.264 streaming verified, ~1 h Godot playtest over Moonlight,
mouse input working. `min_log_level = debug` left on (remove later).

## 2026-12-14 — IPv6 alongside Tailscale (A/B test setup)

Owner decision: set up IPv6 **alongside** Tailscale as a test, not a
replacement.

1. Sunshine: `address_family` `ipv4` → `both` (backup
   `sunshine.conf.bak-ipv6test`), restart with no stream active.
   Dual-stack listeners verified; `serverinfo` answered on GUA
   `2400:f940:195d:c09b::c77` and LAN IPv4.
2. PC ufw IPv6 rules written to `~/sunshine-ipv6-ufw.sh` (TCP
   47984/47989/48010, UDP 47998/47999/48000/48002/48010, from `::/0`,
   web UI 47990 excluded). pkexec timed out (owner remote); applied via
   the tmux-sudo exception (owner typed password), verified in
   `/etc/ufw/user6.rules`.
3. External probe before pinhole: SSH alt-port banner OK (control),
   Sunshine 47989/48010 timed out → router pinhole missing, as expected.
4. Router pinhole applied via PC `ssh router` hop at owner's direction:
   UCI sections `firewall.sunshine_ipv6_tcp` / `sunshine_ipv6_udp`,
   wan→lan, family ipv6, `dest_ip ::c77/::ffff:ffff:ffff:ffff` suffix
   match (survives prefix rotation), backup
   `/etc/config/firewall.bak-sunshine-ipv6`, commit + reload. nft
   `forward_wan` verified both rules with masked-suffix match.
5. External probe after pinhole: `GET /serverinfo` on GUA:47989 →
   HTTP 200 `SUNSHINE_SERVER_FREE`; 48010 SYN forwarded (counter
   incremented); bare RTSP OPTIONS unanswered (normal).
6. Moonlight first error was a red herring: failure to connect to
   `100.116.246.13` from a carrier `10.x` source = old Tailscale entry
   with phone Tailscale offline (PC confirmed: phone offline ~4 min,
   ping timeout). Meanwhile Sunshine's log showed Moonlight arriving
   over the IPv6 GUA — **phone network IPv6 verified**.
7. Pairing the manually added IPv6 host entry needed a fresh PIN.
   Localhost `/api/pin` returned 401 without web-UI credentials, so
   stdin-PIN mode again. Two procedural failures, both now in the
   runbook:
   - **PIN/order trap:** PINs shown before `-0` staging died on Sunshine
     restart. Three PINs burned across cycles. Rule: stage `-0` first,
     then user taps for a fresh PIN.
   - **`-0` stall:** after typing a PIN, the tmux instance blocked its
     HTTP server at the next "Please insert pin:" prompt (listeners up,
     `serverinfo` empty, backlog 9). Moonlight then could not add the
     host, looking like a network/firewall failure. Fix: kill tmux
     instance, restore `sunshine.service` immediately after pairing
     phases land; verify `serverinfo` 200 before telling the user to
     stream.
8. Correct-order `-0` cycles still did not pair client-side. Across the
   evening, pairing phases landed repeatedly (17:36, 17:41, 17:44 +06)
   and paired-device count grew 2 -> 3 -> 4, all entries holding the
   same client cert, yet Moonlight showed 401 / fresh PINs and never
   the app list. Server-side success is **not** pairing success.
9. At the owner's direction, failed attempts were cleaned up: paired
   devices deduped 4 -> 1 keeping the original local/Tailscale pairing
   (backup `sunshine_state.json.bak-20261214-dedupe`), failed IPv6
   Moonlight entry deleted phone-side, IPv6 host re-added. Redo cycles
   (17:48, 17:50, 17:50 +06) reproduced the loop, including with the
   `-0` instance left serving instead of swapping back to the service.
10. Symptom isolated in the log ~17:55 +06:
    `SSL Verification error :: Client certificate identity is not
    enabled` immediately after each pairing. Initial inference (later
    superseded, step 14): the `-0` instance loads its trusted-client
    list only at startup and rejects the cert it just paired.
11. Service restored with all pairings loaded. Correct next method,
    proposed 17:56 +06: split-screen web-UI PIN entry — phone
    Tailscale on, Moonlight + browser (`https://100.116.246.13:47990`)
    in split-screen so Moonlight is never backgrounded, normal
    `sunshine.service` running throughout, no instance swaps.
12. **IPv6 A/B closed ~18:03 +06:** owner abandoned the IPv6 test and
    kept Tailscale as the remote path. IPv6 ufw rules and router
    pinhole remain in place (not torn down); web UI 47990 was never
    WAN-open.
13. Collateral damage: the Tailscale entry then failed too — all
    Moonlight entries merge into one `snowfox` host/pairing state.
    Stale-session error 409 "A pairing session with this uniqueid
    already exists" was cleared by restarting `sunshine.service`.
    Split-screen web-UI PIN entry was attempted: web UI reported
    Success, pairing saved server-side, Moonlight still 401'd. This
    disproved the trust-list-reload-only explanation.
14. **Final root cause ~18:12 +06:** this Sunshine build
    (2026.914.233613, Omarchy) accepts a client certificate only when
    **exactly one** enabled `root.named_devices` record matches it.
    Duplicate entries with the same cert fail verification; every
    re-pair appended another duplicate, poisoning the next attempt.
15. **Fix and success:** stop service, dedupe `named_devices` by cert
    to exactly 1, start service, tap host — no PIN needed. Owner
    paired/streamed successfully ~18:16 +06 over Tailscale.
16. **Client input/display limits, corrected 22:35 +06:** the
    three-finger-tap keyboard DOES work on the owner's realme P1 5G,
    but a single tap doesn't trigger it — repeated three-finger
    tapping is required until the keyboard opens. This supersedes the
    interim "gesture does not work / suspected Realme three-finger
    screenshot conflict" note from earlier that evening. Official
    Moonlight Android has no pinch zoom/pan (iOS-only); workaround
    for small Godot UI text is a 720p stream. Artemis fork advertises
    pan/zoom + easy soft-keyboard switching; untested, and as a
    separate client it would need its own exactly-one paired record.

## Results so far

| Check | Result |
|---|---|
| External `serverinfo` over IPv6 | HTTP 200, verified |
| Router pinhole suffix match | Live in nft, counters increment |
| Phone-network IPv6 | Verified (Moonlight reached GUA) |
| Moonlight pairing | Loop root-caused to duplicate paired records (exact-one rule, step 14); dedupe to 1 fixed it, streamed successfully ~18:16 +06 over Tailscale. IPv6 entry itself not retested after the fix |
| IPv6 stream latency/jitter vs Tailscale 128 ms baseline | **Never measured** — test abandoned 2026-12-14, Tailscale kept |

## Open items / next steps

- [ ] If IPv6 retried: confirm exactly one enabled paired record per
      cert first, then stream and record the A/B result here before
      claiming anything.
- [ ] If kept: DDNS/AAAA for prefix rotation (Moonlight entry embeds the
      prefix); convert SSH pinhole to suffix match.
- [ ] Remove `min_log_level = debug` at a quiet moment.
- [ ] Re-check phone Tailscale health separately; it was offline during
      the test, which is itself an argument for a second path.
