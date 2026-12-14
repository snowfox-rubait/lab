#!/bin/bash
# Template — matches live ~/sunshine-ipv6-ufw.sh on the PC (verified 2026-12-14).
# Sunshine IPv6 test rules (2026-12-14). Streaming ports only; web UI 47990
# stays LAN/Tailscale-only. WAN exposure is gated by the router IPv6 pinhole;
# without that pinhole these ports are reachable from the LAN only.
# Rollback:
#   ufw delete allow from ::/0 to any port 47984,47989,48010 proto tcp
#   ufw delete allow from ::/0 to any port 47998,47999,48000,48002,48010 proto udp
set -e
ufw allow from ::/0 to any port 47984,47989,48010 proto tcp comment "Sunshine IPv6 test"
ufw allow from ::/0 to any port 47998,47999,48000,48002,48010 proto udp comment "Sunshine IPv6 test"
ufw status verbose
