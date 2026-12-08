#!/usr/bin/env python3
"""BOM check for the AI PCB pipeline harness.

Reads the CSV from `kicad-cli sch export bom` (one row per part) and
fails the run on:
  - missing Reference / Value / Footprint,
  - missing Datasheet link (every part must point at its datasheet —
    the datasheet review checks against it),
  - a footprint on the denylist (hand-soldering sizes), unless the
    reference is listed in the exceptions file with a reason,
  - a duplicate reference,
  - a footprint with no library (no ':' in the name).

Usage:
  bom_check.py --bom check-results/bom.csv \
      --exceptions bom-exceptions.md --status check-results/bom.status

Exit code is always 0: the result is the status file, so `make check`
runs every check before `summarize` decides the run outcome.
"""

import argparse
import csv
import re
import sys

# Footprints no hand-soldered board may use without a written exception.
DENYLIST = [
    re.compile(r"0201", re.IGNORECASE),   # 0201 (0603 metric) or smaller
    re.compile(r"01005", re.IGNORECASE),
]

REQUIRED_COLUMNS = ("Reference", "Value", "Footprint")


def load_exceptions(path):
    """Lines of `REF: reason`. Blank lines and `#` comments ignored."""
    exceptions = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                ref, _, reason = line.partition(":")
                ref = ref.strip()
                reason = reason.strip()
                if ref and reason:
                    exceptions[ref] = reason
    except FileNotFoundError:
        pass
    return exceptions


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bom", required=True)
    ap.add_argument("--exceptions", default="bom-exceptions.md")
    ap.add_argument("--status", required=True)
    args = ap.parse_args()

    problems = []

    try:
        with open(args.bom, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            missing = [c for c in REQUIRED_COLUMNS if c not in (reader.fieldnames or [])]
            if missing:
                problems.append(f"BOM is missing columns: {', '.join(missing)}")
                rows = []
            else:
                rows = list(reader)
    except FileNotFoundError:
        problems.append(f"BOM file not found: {args.bom}")
        rows = []
    except csv.Error as e:
        problems.append(f"BOM is not readable CSV: {e}")
        rows = []

    exceptions = load_exceptions(args.exceptions)
    seen = set()
    for n, row in enumerate(rows, start=2):  # line 1 is the header
        ref = (row.get("Reference") or "").strip()
        value = (row.get("Value") or "").strip()
        footprint = (row.get("Footprint") or "").strip()
        datasheet = (row.get("Datasheet") or "").strip()

        if not ref:
            problems.append(f"line {n}: empty Reference")
            continue
        if ref in seen:
            problems.append(f"{ref}: duplicate reference")
        seen.add(ref)
        if not value:
            problems.append(f"{ref}: empty Value")
        if not footprint:
            problems.append(f"{ref}: empty Footprint")
            continue
        if ":" not in footprint:
            problems.append(f"{ref}: footprint has no library: {footprint}")
        for pattern in DENYLIST:
            if pattern.search(footprint):
                if ref in exceptions:
                    print(f"NOTE {ref}: denylisted footprint {footprint} "
                          f"allowed by exception: {exceptions[ref]}")
                else:
                    problems.append(
                        f"{ref}: denylisted footprint {footprint} "
                        f"(no exception in {args.exceptions})")
                break
        if not datasheet:
            problems.append(f"{ref}: no Datasheet link")

    if problems:
        detail = "; ".join(problems)
        print(f"BOM FAIL: {detail}")
        status = f"FAIL\n{detail}\n"
    else:
        print(f"BOM PASS: {len(rows)} parts, no denylisted footprints, "
              f"all datasheets linked")
        status = "PASS\n"

    with open(args.status, "w", encoding="utf-8") as f:
        f.write(status)
    return 0


if __name__ == "__main__":
    sys.exit(main())
