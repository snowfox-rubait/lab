#!/bin/bash
# Template — matches live ~/sunshine-ufw.sh on the PC (verified 2026-12-14).
# Sunshine/Moonlight firewall rules, scoped to LAN + Tailscale only.
# NOT open to the internet (PC has a public IPv6 address).
set -x
ufw allow from 192.168.1.0/24 to any port 47984,47989,47990,48010 proto tcp comment "Sunshine LAN"
ufw allow from 192.168.1.0/24 to any port 47998,47999,48000,48002,48010 proto udp comment "Sunshine LAN"
ufw allow from 100.64.0.0/10 to any port 47984,47989,47990,48010 proto tcp comment "Sunshine Tailscale"
ufw allow from 100.64.0.0/10 to any port 47998,47999,48000,48002,48010 proto udp comment "Sunshine Tailscale"
ufw status verbose
