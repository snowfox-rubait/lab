#!/bin/sh
# Read-only drift check of the `bots` zone on the core OpenWrt VM (VM 100).
# Renders the desired state from iac/firewall_bots.py, stages it in /tmp on the
# router, runs the converge script with CHECK_ONLY=1 (changes nothing) and
# removes the staged files again.
#   usage: iac/bots-fw-check.sh [ssh-host]      default ssh-host: openwrt-vm
#   exit:  0 = converged, 3 = firewall drift, 4 = network/dhcp drift, other = error
set -eu
HOST="${1:-openwrt-vm}"
DIR="$(cd "$(dirname "$0")" && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"; ssh -o BatchMode=yes "$HOST" "rm -f /tmp/apply-bots-fw.sh /tmp/bots-want-net.uci /tmp/bots-want-fw.uci /tmp/bots-have.uci" 2>/dev/null || true' EXIT

(cd "$DIR" && python3 - "$TMP" <<'PYEOF'
import sys
import firewall_bots as f
problems = f.check_rule_order()
if problems:
    sys.exit("desired state violates invariants: " + "; ".join(problems))
out = sys.argv[1]
open(out + "/apply.sh", "w").write(f.render_apply_script())
open(out + "/net.uci", "w").write(f.render_want_net())
open(out + "/fw.uci", "w").write(f.render_want_fw())
PYEOF
)
ssh -o BatchMode=yes "$HOST" 'cat > /tmp/apply-bots-fw.sh' < "$TMP/apply.sh"
ssh -o BatchMode=yes "$HOST" 'cat > /tmp/bots-want-net.uci' < "$TMP/net.uci"
ssh -o BatchMode=yes "$HOST" 'cat > /tmp/bots-want-fw.uci' < "$TMP/fw.uci"
rc=0
ssh -o BatchMode=yes "$HOST" 'CHECK_ONLY=1 sh /tmp/apply-bots-fw.sh' || rc=$?
exit "$rc"
