"""
Desired state of the `bots` zone on the core OpenWrt VM (VM 100, 192.168.1.129).

Pure data + renderers, no pyinfra import, so it can be unit-tested
(`iac/tests/test_firewall_bots.py`). The pyinfra task that applies it is
`iac/tasks/router_vm_openwrt.py`.

Why the order matters
---------------------
fw4 evaluates rules in the order they appear in /etc/config/firewall. The
catch-all `Reject-Bots-To-Private-Nets` rule MUST come after every rule that
accepts traffic from the `bots` zone. A rule appended later (the default for
`uci add`) silently ends up underneath the reject and never matches. The
applier therefore deletes and recreates all bots sections in this exact order.

Do NOT remove `fwd_bots_lan` / `fwd_bots_wan`. Two attempts to remove
`fwd_bots_lan` broke the container internet and were rolled back (see
projects/16-telegram-downloader-bot/HANDOFF.md). Redesign egress first.
"""
from __future__ import annotations

import shlex
from typing import Union

Value = Union[str, list]
# (package, section name, section type, ordered options)
Section = tuple  # (str, str, str, list[tuple[str, Value]])

# network + dhcp: created only when missing (never rewritten on a live gateway)
NETWORK_SECTIONS: list = [
    ("network", "bots", "interface", [
        ("device", "eth6"),
        ("proto", "static"),
        ("ipaddr", "10.60.60.1"),
        ("netmask", "255.255.255.0"),
    ]),
    ("dhcp", "bots", "dhcp", [
        ("interface", "bots"),
        ("ignore", "1"),
    ]),
]

ADMIN_HOSTS = ["192.168.1.2", "192.168.1.197"]  # Proxmox host, workstation
RFC1918_ETC = [
    "192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12",
    "169.254.0.0/16", "100.64.0.0/10",
]

# Firewall sections, in the exact order they must appear in the file.
FIREWALL_SECTIONS: list = [
    ("firewall", "zone_bots", "zone", [
        ("name", "bots"),
        ("network", ["bots"]),
        ("input", "REJECT"),
        ("output", "ACCEPT"),
        ("forward", "REJECT"),
    ]),
    ("firewall", "fwd_bots_wan", "forwarding", [
        ("src", "bots"),
        ("dest", "wan"),
    ]),
    ("firewall", "pinhole_bots_dns", "rule", [
        ("name", "Allow-Bots-DNS-To-Pihole"),
        ("src", "bots"),
        ("dest", "lan"),
        ("dest_ip", "192.168.1.135"),
        ("dest_port", "53"),
        ("proto", "tcp udp"),
        ("target", "ACCEPT"),
    ]),
    ("firewall", "pinhole_bots_ping", "rule", [
        ("name", "Allow-Bots-Ping-Gateway"),
        ("src", "bots"),
        ("proto", "icmp"),
        ("icmp_type", "echo-request"),
        ("target", "ACCEPT"),
    ]),
    ("firewall", "pinhole_admin_ssh_bots", "rule", [
        ("name", "Allow-Admin-SSH-To-Bots"),
        ("src", "lan"),
        ("src_ip", list(ADMIN_HOSTS)),
        ("dest", "bots"),
        ("dest_port", "22"),
        ("proto", "tcp"),
        ("target", "ACCEPT"),
    ]),
    ("firewall", "pinhole_admin_ping_bots", "rule", [
        ("name", "Allow-Admin-Ping-To-Bots"),
        ("src", "lan"),
        ("src_ip", list(ADMIN_HOSTS)),
        ("dest", "bots"),
        ("proto", "icmp"),
        ("icmp_type", "echo-request"),
        ("target", "ACCEPT"),
    ]),
    # Hub pinhole: downloader bot -> nginx-safe HTTPS only (n8n webhook).
    ("firewall", "pinhole_bots_hub", "rule", [
        ("name", "Allow-Bots-To-Nginx-Safe-HTTPS"),
        ("src", "bots"),
        ("src_ip", "10.60.60.10"),
        ("dest", "safe_internal"),
        ("dest_ip", "10.10.10.10"),
        ("dest_port", "443"),
        ("proto", "tcp"),
        ("target", "ACCEPT"),
    ]),
    # Catch-all: MUST stay after every ACCEPT rule whose src is `bots`.
    ("firewall", "reject_bots_private", "rule", [
        ("name", "Reject-Bots-To-Private-Nets"),
        ("src", "bots"),
        ("dest", "*"),
        ("dest_ip", list(RFC1918_ETC)),
        ("target", "REJECT"),
        ("proto", "all"),
    ]),
    # KEEP: removing it broke container internet twice.
    ("firewall", "fwd_bots_lan", "forwarding", [
        ("src", "bots"),
        ("dest", "lan"),
    ]),
]

REJECT_RULE = "reject_bots_private"


def _opt_lines(pkg: str, name: str, options: list) -> list:
    out = []
    for opt, val in options:
        if isinstance(val, list):
            quoted = " ".join("'%s'" % v for v in val)
        else:
            quoted = "'%s'" % val
        out.append("%s.%s.%s=%s" % (pkg, name, opt, quoted))
    return out


def render_uci_show(sections: list) -> str:
    """Render sections the way `uci show` prints them (one trailing newline)."""
    lines = []
    for pkg, name, typ, options in sections:
        lines.append("%s.%s=%s" % (pkg, name, typ))
        lines.extend(_opt_lines(pkg, name, options))
    return "\n".join(lines) + "\n"


def render_want_net() -> str:
    return render_uci_show(NETWORK_SECTIONS)


def render_want_fw() -> str:
    return render_uci_show(FIREWALL_SECTIONS)


def render_want_all() -> str:
    return render_want_net() + render_want_fw()


def render_uci_set_commands(sections: list) -> list:
    """`uci set` / `uci add_list` commands that create the sections in order."""
    cmds = []
    for pkg, name, typ, options in sections:
        cmds.append("uci set %s.%s=%s" % (pkg, name, typ))
        for opt, val in options:
            if isinstance(val, list):
                for item in val:
                    cmds.append("uci add_list %s.%s.%s=%s" % (pkg, name, opt, shlex.quote(item)))
            else:
                cmds.append("uci set %s.%s.%s=%s" % (pkg, name, opt, shlex.quote(val)))
    return cmds


def fw_section_names() -> list:
    return [name for _pkg, name, _typ, _opts in FIREWALL_SECTIONS]


def _opts(section: tuple) -> dict:
    return dict(section[3])


def check_rule_order(sections: list = None) -> list:
    """Return a list of human-readable problems (empty list = OK).

    Invariants:
      * the reject rule exists
      * every `rule` with src == bots and target ACCEPT comes BEFORE the reject rule
      * no `rule` with src == bots comes after the reject rule
      * both bots forwardings (wan, lan) are present
      * the bots zone exists with input/forward REJECT
      * the hub pinhole targets the `safe_internal` zone
    """
    sections = FIREWALL_SECTIONS if sections is None else sections
    problems = []
    names = [s[1] for s in sections]

    if REJECT_RULE not in names:
        return ["%s is missing" % REJECT_RULE]
    reject_idx = names.index(REJECT_RULE)

    for idx, section in enumerate(sections):
        _pkg, name, typ, _ = section
        o = _opts(section)
        if typ != "rule" or o.get("src") != "bots" or name == REJECT_RULE:
            continue
        if idx > reject_idx:
            problems.append("rule %s (src=bots) comes after %s and will never match" % (name, REJECT_RULE))
        elif o.get("target") != "ACCEPT":
            problems.append("rule %s has unexpected target %r" % (name, o.get("target")))

    fwds = {(_opts(s).get("src"), _opts(s).get("dest")) for s in sections if s[2] == "forwarding"}
    for need in (("bots", "wan"), ("bots", "lan")):
        if need not in fwds:
            problems.append("forwarding %s -> %s is missing (removing it breaks container egress)" % need)

    zones = [s for s in sections if s[2] == "zone" and _opts(s).get("name") == "bots"]
    if len(zones) != 1:
        problems.append("expected exactly one zone named bots, found %d" % len(zones))
    else:
        z = _opts(zones[0])
        if z.get("input") != "REJECT" or z.get("forward") != "REJECT":
            problems.append("bots zone must be input/forward REJECT")

    hub = [s for s in sections if s[1] == "pinhole_bots_hub"]
    if hub and _opts(hub[0]).get("dest") != "safe_internal":
        problems.append("hub pinhole dest zone must be safe_internal")

    return problems


def render_apply_script() -> str:
    """POSIX sh script for OpenWrt (busybox ash). Idempotent.

    Environment: CHECK_ONLY=1 -> report drift and exit 3, change nothing.
    Steps: compare -> (drift) backup -> recreate bots firewall sections in
    order -> verify -> `fw4 check` -> commit -> reload. Any mismatch reverts.
    network/dhcp `bots` sections are created only when absent; if present but
    different the script reports drift and does NOT touch them.
    """
    names = "|".join(fw_section_names())
    net_set = "\n".join("    " + c for c in render_uci_set_commands(NETWORK_SECTIONS))
    fw_del = "\n".join("uci -q delete firewall.%s" % n for n in fw_section_names())
    fw_set = "\n".join(render_uci_set_commands(FIREWALL_SECTIONS))
    return """#!/bin/sh
# Generated by iac/firewall_bots.py - converges the `bots` zone on OpenWrt VM 100.
# CHECK_ONLY=1 reports drift (exit 3) without changing anything.
WANT_NET=/tmp/bots-want-net.uci
WANT_FW=/tmp/bots-want-fw.uci
HAVE=/tmp/bots-have.uci

dump_net() {
  uci show network | grep -E '^network\\.bots[.=]'
  uci show dhcp | grep -E '^dhcp\\.bots[.=]'
}
dump_fw() {
  uci show firewall | grep -E '^firewall\\.(%(names)s)[.=]'
}
cleanup() { rm -f "$HAVE" "$WANT_NET" "$WANT_FW"; }
# The router has no diff binary; show set differences with grep instead.
showdiff() {
  echo "  live-only lines:"; grep -vxFf "$2" "$1" | sed 's/^/    - /'
  echo "  wanted-only lines:"; grep -vxFf "$1" "$2" | sed 's/^/    + /'
}

rc=0
dump_net > "$HAVE"
if cmp -s "$HAVE" "$WANT_NET"; then
  echo "bots network/dhcp: converged"
elif [ -z "$(uci -q get network.bots)" ]; then
  if [ "${CHECK_ONLY:-0}" = 1 ]; then echo "bots network/dhcp: MISSING"; rc=3
  else
    echo "bots network/dhcp: missing, creating"
%(net_set)s
    uci commit network; uci commit dhcp
    /etc/init.d/network reload
  fi
else
  echo "bots network/dhcp: DRIFT (exists but differs). Not touching a live interface; reconcile by hand:"
  showdiff "$HAVE" "$WANT_NET"
  rc=4
fi

dump_fw > "$HAVE"
if cmp -s "$HAVE" "$WANT_FW"; then
  echo "bots firewall: converged, no change"
  cleanup; exit $rc
fi
echo "bots firewall: DRIFT"
showdiff "$HAVE" "$WANT_FW"
if [ "${CHECK_ONLY:-0}" = 1 ]; then cleanup; exit 3; fi

BAK=/root/uci-bak-pre-bots-iac-$(date +%%Y%%m%%d%%H%%M%%S)
mkdir -p "$BAK" && cp /etc/config/firewall /etc/config/network /etc/config/dhcp "$BAK"/ || { echo "backup failed"; cleanup; exit 1; }
echo "backup: $BAK"

# Recreate all bots sections in the canonical order (appended in this order).
%(fw_del)s
%(fw_set)s

dump_fw > "$HAVE"
if ! cmp -s "$HAVE" "$WANT_FW"; then
  echo "post-apply mismatch, reverting"; uci revert firewall; cleanup; exit 1
fi
if ! fw4 check >/dev/null 2>&1; then
  echo "fw4 check FAILED, reverting"; uci revert firewall; cleanup; exit 1
fi
uci commit firewall && /etc/init.d/firewall reload
echo "bots firewall: applied"
cleanup
exit $rc
""" % {"names": names, "net_set": net_set, "fw_del": fw_del, "fw_set": fw_set}
