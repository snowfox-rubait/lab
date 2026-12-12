#!/usr/bin/env python3
"""Datasheet-review record check for the AI PCB pipeline harness.

This validates the review RECORD, not the design. A review is only
worth anything if its claims are checkable, so the record must:
  - exist, with the "I read the supplied datasheets" box ticked,
  - have a pin table (| Pin | Net | Datasheet page | Verified |)
    in which every row has a non-empty datasheet page and Verified=yes,
  - cover every critical pin listed in the critical-pins file,
  - carry an explicit verdict: PASS (design clean) or FAIL (defects found).

The verdict carries the design result into `make check`: a record that
finds a defect is a FAIL for the board — as it should be. A record that
is missing, incomplete, or has no verdict is also FAIL, because an
unrecorded review is not a review.

Usage:
  review_check.py --record review/review-record.md \
      --critical review/critical-pins.txt --status check-results/review.status

Exit code is always 0: the result is the status file.
"""

import argparse
import re
import sys

PIN_TABLE_HEADER = re.compile(
    r"\|\s*Pin\s*\|\s*Net\s*\|\s*Datasheet page\s*\|\s*Verified\s*\|",
    re.IGNORECASE,
)
VERDICT = re.compile(r"Verdict:\s*(PASS|FAIL)", re.IGNORECASE)
READ_BOX = re.compile(r"\[x\]\s*I read the supplied datasheets", re.IGNORECASE)


def parse_pin_table(text):
    """Return (rows, problems). A row is (pin, net, page, verified)."""
    rows = []
    problems = []
    lines = text.splitlines()
    in_table = False
    for line in lines:
        if PIN_TABLE_HEADER.search(line):
            in_table = True
            continue
        if not in_table:
            continue
        line = line.strip()
        if not line.startswith("|"):
            if rows:
                break  # table ended
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 4:
            continue
        if set(cells[0]) <= set("-: "):
            continue  # separator row
        pin, net, page, verified = cells[:4]
        rows.append((pin, net, page, verified))
    return rows, problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--record", required=True)
    ap.add_argument("--critical", required=True)
    ap.add_argument("--status", required=True)
    args = ap.parse_args()

    problems = []
    verdict = None

    try:
        with open(args.record, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        problems.append(f"review record not found: {args.record}")
        text = ""

    if text:
        if not READ_BOX.search(text):
            problems.append(
                "the 'I read the supplied datasheets' box is not ticked")
        rows, _ = parse_pin_table(text)
        if not rows:
            problems.append("no pin table found "
                            "(expected | Pin | Net | Datasheet page | Verified |)")
        for pin, net, page, verified in rows:
            if not page:
                problems.append(f"pin {pin}: no datasheet page cited")
            if verified.strip().lower() not in ("yes", "y", "true", "x"):
                problems.append(f"pin {pin}: not marked verified")
        try:
            with open(args.critical, encoding="utf-8") as f:
                critical = [l.strip() for l in f
                            if l.strip() and not l.strip().startswith("#")]
        except FileNotFoundError:
            problems.append(f"critical-pins file not found: {args.critical}")
            critical = []
        covered = set()
        for pin, net, _, _ in rows:
            covered.add(pin)
            # Pin cells look like "U1.1 (EN)": the critical-pins file
            # lists pin names (EN, FB, SW, GND), so match those too.
            m = re.search(r"\(([^)]+)\)", pin)
            if m:
                covered.add(m.group(1).strip())
            covered.add(pin.split()[0])
            # A critical entry may also be a net name (e.g. VIN is the
            # net on U1.2 IN), so the Net column counts as coverage too.
            covered.add(net)
        for pin in critical:
            if pin not in covered:
                problems.append(
                    f"critical pin {pin} is not in the pin table")
        m = VERDICT.search(text)
        if not m:
            problems.append("no explicit verdict (Verdict: PASS or FAIL) "
                            "in the record")
        else:
            verdict = m.group(1).upper()

    if problems:
        detail = "; ".join(problems)
        print(f"REVIEW FAIL: {detail}")
        status = f"FAIL\n{detail}\n"
    elif verdict == "FAIL":
        detail = ("review completed and found design defects "
                  "(see the record) — the board fails")
        print(f"REVIEW FAIL: {detail}")
        status = f"FAIL\n{detail}\n"
    else:
        print("REVIEW PASS: record complete, all pins cited, "
              "critical pins covered, verdict PASS")
        status = "PASS\n"

    with open(args.status, "w", encoding="utf-8") as f:
        f.write(status)
    return 0


if __name__ == "__main__":
    sys.exit(main())
