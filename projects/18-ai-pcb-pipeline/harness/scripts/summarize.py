#!/usr/bin/env python3
"""Aggregate check-results/*.status into the `make check` verdict.

Status file format:
  line 1: PASS | FAIL | N/A
  line 2: detail (required for N/A — the justification)

Prints a table and exits 0 only if every check is PASS, or N/A with a
justification. Any FAIL, or any N/A without a justification, fails
the run.
"""

import argparse
import json
import sys
from pathlib import Path

CHECKS = ("erc", "drc", "bom", "spice", "review")


def count_violations(path):
    """Best-effort violation count from a kicad-cli JSON report."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    total = len(data.get("violations") or [])
    total += len(data.get("unconnected") or [])
    return total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results-dir", default="check-results")
    args = ap.parse_args()

    results = Path(args.results_dir)
    failed = []
    print(f"{'CHECK':<8} {'STATUS':<6} DETAIL")
    for check in CHECKS:
        status_file = results / f"{check}.status"
        try:
            lines = status_file.read_text(encoding="utf-8").splitlines()
        except OSError:
            print(f"{check:<8} {'FAIL':<6} no status file — check did not run")
            failed.append(check)
            continue
        state = lines[0].strip().upper() if lines else ""
        detail = lines[1].strip() if len(lines) > 1 else ""
        extra = ""
        if check in ("erc", "drc"):
            n = count_violations(results / f"{check}.json")
            if n is not None:
                extra = f" ({n} violation(s) in {check}.json)"
        if state == "PASS":
            print(f"{check:<8} {'PASS':<6} {detail}{extra}")
        elif state == "N/A":
            if detail:
                print(f"{check:<8} {'N/A':<6} {detail}{extra}")
            else:
                print(f"{check:<8} {'FAIL':<6} N/A without justification")
                failed.append(check)
        else:
            print(f"{check:<8} {'FAIL':<6} {detail}{extra}")
            failed.append(check)

    if failed:
        print(f"\nmake check: FAIL ({', '.join(failed)})")
        return 1
    print("\nmake check: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
