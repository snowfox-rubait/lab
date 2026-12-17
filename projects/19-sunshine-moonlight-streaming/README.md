# 19 — Sunshine / Moonlight Streaming

Remote desktop/game streaming from the workstation PC (`snowfox`) to the phone
(realme P1 5G) using [Sunshine](https://github.com/LizardByte/Sunshine) as the
host and Moonlight as the client. Three access paths exist, in order of
preference depending on where the phone is:

| Path | Address used in Moonlight | When |
|---|---|---|
| LAN (home) | `192.168.1.197` | Phone on home Wi-Fi; pause phone Tailscale / subnet routes so traffic does not hairpin via pve |
| Tailscale (remote) | `100.116.246.13` | Fallback remote path; works anywhere Tailscale is up |
| Native IPv6 (remote, abandoned test) | `2400:f940:195d:c09b::c77` | A/B test abandoned 2026-12-14; network path proven, rules left in place |

> **Status (2026-12-14, experiment closed):** LAN and Tailscale streaming
> verified working (2026-12-13 night, ~1 h Godot playtest). The IPv6 A/B
> test was **abandoned by the owner on 2026-12-14 ~18:03 +06; Tailscale
> remains the remote path.** The IPv6 network path was proven end-to-end
> (dual-stack Sunshine, ufw rules, router suffix-match pinhole, WAN
> `serverinfo` HTTP 200, Moonlight reached Sunshine over IPv6), but
> Moonlight pairing looped for hours despite repeated server-side pairing
> successes. Final root cause (found ~18:12 +06): this Sunshine build
> (2026.914.233613) accepts a client certificate only when **exactly one**
> enabled paired record matches it; duplicate `named_devices` entries
> with the same cert fail verification (401), and every re-pair appended
> another duplicate. Deduping to exactly 1 and restarting fixed it —
> owner paired/streamed successfully ~18:16 +06 over Tailscale. See
> [experiments/001-ipv6-remote-streaming.md](experiments/001-ipv6-remote-streaming.md).
> No IPv6 latency/jitter measurement exists; do not claim IPv6 is faster.
> The IPv6 ufw rules and router pinhole remain in place (not torn down);
> web UI 47990 was never WAN-open.

## Architecture

```mermaid
flowchart LR
    Phone["Phone — Moonlight<br/>realme P1 5G<br/>Tailscale 100.109.178.80"]
    Router["OpenWrt router 192.168.1.1<br/>25.12.6, mt7621<br/>IPv6 pinhole wan→lan"]
    PC["PC snowfox — Sunshine<br/>LAN 192.168.1.197<br/>Tailscale 100.116.246.13<br/>IPv6 2400:f940:195d:c09b::c77"]
    Phone -- "LAN IPv4 (home)" --> PC
    Phone -- "Tailscale / WireGuard" --> PC
    Phone -- "Native IPv6 via pinhole" --> Router --> PC
```

Router firewall rules belong to
[01-dual-openwrt-routing](../01-dual-openwrt-routing/); this project owns the
Sunshine service, its host firewall rules, and the pinhole *requirement*
(the exact UCI sections are templated in
[config/openwrt-uci-pinhole.sh](config/openwrt-uci-pinhole.sh)).

## Host specs

- PC: HP EliteDesk-class mini, Intel i5-6500T / HD 530, Omarchy (Arch +
  Hyprland). Sunshine from the Omarchy repo, `capture = wlr`,
  `encoder = vaapi`.
- **H.264 is the only working encode path.** HEVC VAAPI fails mid-encode on
  the HD 530 (`Failed to end picture encode issue: 24`, Sunshine aborts);
  AV1 likewise unusable. Config sets `hevc_mode = 1` and `av1_mode = 1`
  (**1 = do NOT advertise**; 0 = advertise by capability and does *not*
  disable). Moonlight must also be forced to H.264.
- PC addresses: LAN `192.168.1.197/24`, Tailscale `100.116.246.13`,
  global IPv6 `2400:f940:195d:c09b::c77`. The `::c77` suffix is the stable
  DHCPv6 lease; the /64 prefix can rotate when the ISP re-delegates. A
  SLAAC address in the same /64 also exists but is not used for streaming.
- Phone: realme P1 5G, Tailscale `100.109.178.80`. Its remote network was
  verified to provide IPv6 on 2026-12-14 (Moonlight reached Sunshine over
  the GUA); that is a property of the current carrier network, not a
  guarantee everywhere.

## Ports

| Port | Proto | Purpose | WAN (IPv6) |
|---|---|---|---|
| 47984 | TCP | HTTPS (paired client API) | open via pinhole |
| 47989 | TCP | HTTP `serverinfo` / pairing | open via pinhole |
| 47990 | TCP | Sunshine web UI | **NEVER open to WAN** — LAN/Tailscale only |
| 48010 | TCP | RTSP session setup | open via pinhole |
| 47998, 47999, 48000, 48002, 48010 | UDP | Video / audio / control / mic | open via pinhole |

## Dependencies

- Sunshine service on the PC (`sunshine.service`, user unit, enabled).
- PC ufw rules: LAN/Tailscale set (`~/sunshine-ufw.sh` on the PC) and IPv6
  WAN set (`~/sunshine-ipv6-ufw.sh`); templates in [config/](config/).
- OpenWrt IPv6 pinhole (see 01-dual-openwrt-routing and the UCI template).
- Tailscale for the fallback path and for PC/router administration
  (router is reached via the PC hop: `ssh router` from the PC).
- LAN routing fix: pve advertises `192.168.1.0/24` over Tailscale and the
  PC accepts routes, so without intervention PC replies to LAN devices
  route into `tailscale0`. Policy rule priority 5200
  (`to 192.168.1.0/24 lookup main`, installed by `~/lan-route-fix.sh` +
  `lan-route-main.service` on the PC) keeps LAN replies on Wi-Fi. Do not
  "fix" this by disabling accept-routes (homelab subnets ride Tailscale)
  or by removing pve's LAN advertisement (remote devices may rely on it).

## Security boundaries

- Web UI port 47990 is never exposed to WAN, in ufw or the router pinhole.
- IPv6 streaming ports are open from `::/0` at both router and ufw because
  the phone's source address is not stable; the paired-client certificate
  is the authentication boundary. Anyone can reach `serverinfo`; only
  paired clients can launch.
- Root commands on the PC go through `pkexec` (owner approves the dialog).
  The tmux-sudo route used on 2026-12-13/14 was a temporary exception with
  the owner typing the password himself while remote — not standing policy.
- No PINs, passwords, tokens, or certificate material in this repo.
  Sunshine credentials/state live only in `~/.config/sunshine/` on the PC.

## Client input/display limits (official Moonlight Android)

- Keyboard: **repeated three-finger tapping** opens the on-screen
  keyboard; a single three-finger tap does not trigger it on the
  owner's realme P1 5G (owner-confirmed 2026-12-14 22:35 +06).
- No pinch zoom/pan (iOS-only). For small Godot UI text, stream at
  720p instead of zooming. The Artemis fork advertises pan/zoom and
  easy soft-keyboard switching but is untested here; as a separate
  client it needs its own exactly-one paired record (runbook §5/§6).

## Open items

- [ ] If IPv6 is ever retried: first confirm exactly one enabled paired
      record per client cert (runbook §5), pair via split-screen web-UI
      PIN entry against the running service — never `sunshine -0`
      instance swaps — then record the A/B verdict.
- [ ] If IPv6 is kept: DDNS/AAAA updating for prefix rotation, since the
      address saved in Moonlight embeds the current prefix. (The router
      pinhole itself already survives rotation via suffix matching.)
- [ ] Remove `min_log_level = debug` from sunshine.conf at a quiet moment
      (requires Sunshine restart; do not restart mid-stream).
- [ ] Convert the older SSH pinhole `Allow-SSH-Alt-IPv6-PC` (hardcodes the
      full current prefix) to the same `::c77` suffix-match form.

## Files

- [runbook.md](runbook.md) — step-by-step procedures, pairing protocol,
  diagnostics, rollback.
- [experiments/001-ipv6-remote-streaming.md](experiments/001-ipv6-remote-streaming.md)
  — dated experiment log, problems and fixes (2026-12-13/14).
- [config/](config/) — sunshine.conf keys, ufw scripts, OpenWrt UCI
  pinhole snippet.
