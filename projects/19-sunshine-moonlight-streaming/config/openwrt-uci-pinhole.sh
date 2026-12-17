#!/bin/sh
# OpenWrt IPv6 pinhole for Sunshine (template).
# Run ON the router (reached via the PC hop: `ssh router` from the PC).
# Applied 2026-12-14; see experiments/001-ipv6-remote-streaming.md.
#
# dest_ip uses a masked suffix match: only the host part (::c77, the
# stable DHCPv6 lease) must match; the first 64 bits are ignored, so the
# rule survives ISP prefix rotation. nft renders it as:
#   ip6 daddr & ::ffff:ffff:ffff:ffff == ::c77
# Web UI port 47990 is deliberately NOT included — never WAN-expose it.
set -eu

# Back up once; do not overwrite the original backup on re-runs.
[ -f /etc/config/firewall.bak-sunshine-ipv6 ] || \
    cp /etc/config/firewall /etc/config/firewall.bak-sunshine-ipv6

uci set firewall.sunshine_ipv6_tcp=rule
uci set firewall.sunshine_ipv6_tcp.name='Allow-Sunshine-IPv6-TCP'
uci set firewall.sunshine_ipv6_tcp.src='wan'
uci set firewall.sunshine_ipv6_tcp.dest='lan'
uci set firewall.sunshine_ipv6_tcp.proto='tcp'
uci set firewall.sunshine_ipv6_tcp.family='ipv6'
uci set firewall.sunshine_ipv6_tcp.dest_ip='::c77/::ffff:ffff:ffff:ffff'
uci set firewall.sunshine_ipv6_tcp.dest_port='47984 47989 48010'
uci set firewall.sunshine_ipv6_tcp.target='ACCEPT'

uci set firewall.sunshine_ipv6_udp=rule
uci set firewall.sunshine_ipv6_udp.name='Allow-Sunshine-IPv6-UDP'
uci set firewall.sunshine_ipv6_udp.src='wan'
uci set firewall.sunshine_ipv6_udp.dest='lan'
uci set firewall.sunshine_ipv6_udp.proto='udp'
uci set firewall.sunshine_ipv6_udp.family='ipv6'
uci set firewall.sunshine_ipv6_udp.dest_ip='::c77/::ffff:ffff:ffff:ffff'
uci set firewall.sunshine_ipv6_udp.dest_port='47998 47999 48000 48002 48010'
uci set firewall.sunshine_ipv6_udp.target='ACCEPT'

uci commit firewall
/etc/init.d/firewall reload

# Verify both rules are live in nft (counters start at 0):
nft list chain inet fw4 forward_wan | grep Sunshine

# Rollback:
#   uci delete firewall.sunshine_ipv6_tcp
#   uci delete firewall.sunshine_ipv6_udp
#   uci commit firewall
#   /etc/init.d/firewall reload
#
# Note: the older Allow-SSH-Alt-IPv6-PC rule hardcodes the full current
# prefix and breaks on rotation; converting it to this suffix-match form
# is an open item.
