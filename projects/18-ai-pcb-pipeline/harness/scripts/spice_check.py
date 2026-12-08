#!/usr/bin/env python3
"""SPICE check for the AI PCB pipeline harness.

  - sim/*.cir present -> run ngspice in batch. PASS only on a clean run
    (exit 0 and no error lines in the output).
  - no .cir, but sim/NA.md present and non-empty -> N/A. The file's
    first non-empty line is the justification (e.g. "no ngspice model
    for MP2307 — power stage not simulated") and is recorded as the
    status detail. An N/A with no justification is not a thing: the
    file must exist and say why.
  - neither -> FAIL. A missing simulation with no written justification
    is a skipped check, not a pass.

Usage:
  spice_check.py --sim-dir sim --ngspice ngspice --status check-results/spice.status

Exit code is always 0: the result is the status file.
"""

import argparse
import subprocess
import sys
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim-dir", default="sim")
    ap.add_argument("--ngspice", default="ngspice")
    ap.add_argument("--status", required=True)
    args = ap.parse_args()

    sim_dir = Path(args.sim_dir)
    circuits = sorted(sim_dir.glob("*.cir")) if sim_dir.is_dir() else []

    if circuits:
        failures = []
        for cir in circuits:
            out = sim_dir / f"{cir.stem}.out.log"
            try:
                proc = subprocess.run(
                    [args.ngspice, "-b", str(cir)],
                    capture_output=True, text=True)
            except FileNotFoundError:
                failures.append(f"{cir.name}: ngspice not found "
                                f"({args.ngspice})")
                continue
            combined = proc.stdout + proc.stderr
            out.write_text(combined, encoding="utf-8")
            error_lines = [l for l in combined.splitlines()
                           if "error" in l.lower()]
            if proc.returncode != 0 or error_lines:
                failures.append(
                    f"{cir.name}: ngspice exit {proc.returncode}"
                    + (f" ({error_lines[0].strip()})" if error_lines else ""))
        if failures:
            detail = "; ".join(failures)
            print(f"SPICE FAIL: {detail}")
            status = f"FAIL\n{detail}\n"
        else:
            print(f"SPICE PASS: {len(circuits)} testbench(es) ran clean")
            status = "PASS\n"
    else:
        na_file = sim_dir / "NA.md"
        reason = ""
        if na_file.is_file():
            reason = next((l.strip() for l in na_file.read_text(encoding="utf-8")
                           .splitlines() if l.strip()), "")
        if reason:
            print(f"SPICE N/A: {reason}")
            status = f"N/A\n{reason}\n"
        else:
            detail = ("no sim/*.cir testbench and no sim/NA.md justification — "
                      "a missing simulation without a written reason fails the run")
            print(f"SPICE FAIL: {detail}")
            status = f"FAIL\n{detail}\n"

    Path(args.status).parent.mkdir(parents=True, exist_ok=True)
    with open(args.status, "w", encoding="utf-8") as f:
        f.write(status)
    return 0


if __name__ == "__main__":
    sys.exit(main())
