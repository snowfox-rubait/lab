"""Tests for iac/firewall_bots.py (bots zone on OpenWrt VM 100).

Run from the lab root:  python -m pytest -q iac/tests
No pyinfra, no router access needed.
"""
import copy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import firewall_bots as fb  # noqa: E402

GOLDEN = HERE / "golden_bots_uci_show.txt"


def names(sections):
    return [s[1] for s in sections]


def test_render_matches_live_golden_snapshot():
    """Golden = `uci show` of the live router (captured 2026-12-02). Regenerate it
    from the router when the live config is changed on purpose."""
    assert fb.render_want_all() == GOLDEN.read_text()


def test_rule_order_invariant_holds():
    assert fb.check_rule_order() == []


def test_reject_rule_is_after_every_bots_accept_rule():
    order = names(fb.FIREWALL_SECTIONS)
    reject = order.index(fb.REJECT_RULE)
    for sec in fb.FIREWALL_SECTIONS:
        o = dict(sec[3])
        if sec[2] == "rule" and o.get("src") == "bots" and sec[1] != fb.REJECT_RULE:
            assert order.index(sec[1]) < reject, sec[1]


def test_hub_pinhole_is_above_reject_and_targets_safe_internal():
    order = names(fb.FIREWALL_SECTIONS)
    assert order.index("pinhole_bots_hub") < order.index(fb.REJECT_RULE)
    hub = dict(next(s for s in fb.FIREWALL_SECTIONS if s[1] == "pinhole_bots_hub")[3])
    assert hub["dest"] == "safe_internal"
    assert (hub["src_ip"], hub["dest_ip"], hub["dest_port"], hub["proto"]) == (
        "10.60.60.10", "10.10.10.10", "443", "tcp")


def test_detects_accept_rule_placed_after_reject():
    secs = copy.deepcopy(fb.FIREWALL_SECTIONS)
    hub = next(s for s in secs if s[1] == "pinhole_bots_hub")
    secs.remove(hub)
    secs.append(hub)  # what a naive `uci add` does: lands under the reject
    problems = fb.check_rule_order(secs)
    assert any("pinhole_bots_hub" in p and "never match" in p for p in problems)


@pytest.mark.parametrize("victim", ["fwd_bots_lan", "fwd_bots_wan"])
def test_detects_removed_forwarding(victim):
    secs = [s for s in copy.deepcopy(fb.FIREWALL_SECTIONS) if s[1] != victim]
    assert any("forwarding" in p for p in fb.check_rule_order(secs))


def test_detects_missing_reject_and_wrong_hub_zone():
    secs = [s for s in fb.FIREWALL_SECTIONS if s[1] != fb.REJECT_RULE]
    assert fb.check_rule_order(secs) == ["reject_bots_private is missing"]
    secs = copy.deepcopy(fb.FIREWALL_SECTIONS)
    hub = next(s for s in secs if s[1] == "pinhole_bots_hub")
    hub[3][[k for k, _ in hub[3]].index("dest")] = ("dest", "safe")
    assert any("safe_internal" in p for p in fb.check_rule_order(secs))


def test_reject_rule_covers_all_private_ranges():
    rej = dict(next(s for s in fb.FIREWALL_SECTIONS if s[1] == fb.REJECT_RULE)[3])
    assert set(rej["dest_ip"]) == {
        "192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12", "169.254.0.0/16", "100.64.0.0/10"}
    assert rej["target"] == "REJECT"


def test_bots_zone_is_default_deny():
    zone = dict(next(s for s in fb.FIREWALL_SECTIONS if s[2] == "zone")[3])
    assert (zone["input"], zone["forward"], zone["output"]) == ("REJECT", "REJECT", "ACCEPT")


def test_apply_script_recreates_sections_in_canonical_order():
    script = fb.render_apply_script()
    positions = [script.index("uci set firewall.%s=" % n) for n in fb.fw_section_names()]
    assert positions == sorted(positions)
    # every section is deleted before the first one is recreated
    first_set = script.index("uci set firewall.%s=" % fb.fw_section_names()[0])
    for n in fb.fw_section_names():
        assert script.index("uci -q delete firewall.%s" % n) < first_set


def test_apply_script_safety_steps_happen_in_order():
    s = fb.render_apply_script()
    assert s.index("cp /etc/config/firewall") < s.index("uci -q delete firewall.")
    assert s.index("post-apply mismatch") < s.index("fw4 check")
    assert s.index("fw4 check") < s.index("uci commit firewall")
    assert s.index("uci commit firewall") < s.index("/etc/init.d/firewall reload")
    assert "uci revert firewall" in s and "CHECK_ONLY" in s


def test_apply_script_never_rewrites_existing_interface_and_has_no_secrets():
    s = fb.render_apply_script()
    assert "uci -q delete network" not in s and "uci -q delete dhcp" not in s
    for needle in ("password", "token", "secret", "private key"):
        assert needle not in s.lower(), needle


@pytest.mark.skipif(shutil.which("sh") is None, reason="sh not available")
def test_apply_script_is_valid_posix_sh(tmp_path):
    f = tmp_path / "apply.sh"
    f.write_text(fb.render_apply_script())
    r = subprocess.run(["sh", "-n", str(f)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
