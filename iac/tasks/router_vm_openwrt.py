"""
Task: Core Virtual Router (OpenWrt VM 100) - `bots` zone for Project 16
Targets: openwrt_vm (192.168.1.129), role "virtual_router"
Platform: OpenWrt 25.12.x (busybox ash, fw4)

Scope is deliberately limited to the `bots` network/zone/rules. The other zones
on this VM (safe_internal, public_ingress, ha_iot, database) are still manual.

Desired state and the rule-order invariant live in `iac/firewall_bots.py`
(unit-tested by `iac/tests/test_firewall_bots.py`). The staged script:
  * compares the live `bots` UCI sections with the desired state and exits
    without touching anything when they already match (idempotent),
  * on drift: backs up /etc/config/{firewall,network,dhcp}, recreates the bots
    firewall sections in canonical order, verifies, runs `fw4 check`, commits
    and reloads; any mismatch reverts the uncommitted change,
  * never rewrites an existing `network.bots` interface (reports drift only).

Dry check (changes nothing, exit 3 on drift): run the staged script with
CHECK_ONLY=1, see projects/16-telegram-downloader-bot/runbook.md.
"""

import sys
from io import StringIO
from pathlib import Path

from pyinfra.operations import files, server

try:
    _IAC_DIR = Path(__file__).resolve().parent.parent
except NameError:  # pyinfra may exec the file without __file__
    _IAC_DIR = Path.cwd() / "iac"
sys.path.insert(0, str(_IAC_DIR))

import firewall_bots as fb  # noqa: E402

_problems = fb.check_rule_order()
if _problems:
    raise SystemExit("Refusing to deploy bots firewall, invariant violated: " + "; ".join(_problems))

files.put(
    name="Stage desired bots network/dhcp state",
    src=StringIO(fb.render_want_net()),
    dest="/tmp/bots-want-net.uci",
    mode="644",
)

files.put(
    name="Stage desired bots firewall state",
    src=StringIO(fb.render_want_fw()),
    dest="/tmp/bots-want-fw.uci",
    mode="644",
)

files.put(
    name="Stage bots zone converge script",
    src=StringIO(fb.render_apply_script()),
    dest="/tmp/apply-bots-fw.sh",
    mode="755",
)

server.shell(
    name="Converge bots zone (idempotent, fw4 check, auto-revert on mismatch)",
    commands=["sh /tmp/apply-bots-fw.sh"],
)
