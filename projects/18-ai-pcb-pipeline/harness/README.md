# `make check` harness — AI PCB pipeline, Phase 0 (Project 18)

## What this is

A `make check` harness for a KiCad board repo. It runs five checks and
prints a PASS / FAIL / N/A table. It is the gate Phase 0 exists to
validate: before trusting any agent-produced board, prove the harness
catches known-bad boards.

## Files

| File | Purpose |
|------|---------|
| `Makefile` | `check`, `erc`, `drc`, `bom`, `spice`, `review`, `summarize`, `clean`, `help` |
| `scripts/bom_check.py` | Validates the BOM CSV: every part needs a reference, value, footprint with a library, and a datasheet link; denylists 0201/01005 footprints unless excepted |
| `scripts/review_check.py` | Validates the review *record*: ticked "I read the supplied datasheets" box, pin table with a datasheet page per pin, all critical pins covered, explicit verdict |
| `scripts/spice_check.py` | Runs `sim/*.cir` through ngspice, or accepts a justified N/A from `sim/NA.md` |
| `scripts/summarize.py` | Prints the table; exits 1 on any FAIL or unjustified N/A |
| `review-record.template.md` | Blank review record |
| `bom-exceptions.example.md` | Format for `bom-exceptions.md` |

## Install into a board repo

Copy `Makefile` and `scripts/` next to the `.kicad_sch` / `.kicad_pcb`,
then run `make check`. The Makefile auto-detects the first
`.kicad_sch`; use `BOARD=<stem>` for a specific one
(e.g. `BOARD=broken-board`).

## Required files in the board repo

- `<board>.kicad_sch`, `<board>.kicad_pcb`
- `review/review-record.md` — copy from `review-record.template.md`
- `review/critical-pins.txt` — one pin or net name per line
- `bom-exceptions.md` — may be empty; one `REF: reason` per line
- `sim/*.cir` testbenches, **or** `sim/NA.md` with a written
  justification for why simulation does not apply

## Status semantics

Every check writes `check-results/<check>.status`: line 1 is PASS,
FAIL, or N/A; line 2 is a detail, required for N/A. `make check`
runs every check even when one fails; only `summarize` decides the
exit code. Checks always rerun — a stale PASS after editing the
review record, critical-pins, `sim/`, or `bom-exceptions.md` would be
worse than a slow run.

- **ERC/DRC** run with `--severity-all` and
  `--exit-code-violations`. Exit 0 is PASS, exit 5 is FAIL
  (violations), any other exit is FAIL (tool error).
- **BOM** exports one row per part (no `--group-by`) and fails on
  missing reference/value/footprint, missing datasheet link, duplicate
  reference, footprint with no library, or a denylisted footprint
  without an exception.
- **Review** validates the record, not the design. A complete record
  with `Verdict: FAIL` is a board FAIL — the review found a defect.
  A missing or incomplete record is also FAIL: an unrecorded review
  is not a review.
- **SPICE**: no `.cir` and no `sim/NA.md` is FAIL (an unjustified
  skip, not a pass). An `NA.md` with no justification is FAIL.

## Validation limits

- Drafted against KiCad 8/9-era `kicad-cli` documentation. Confirm the
  flags on the PC with `kicad-cli sch erc --help`,
  `kicad-cli pcb drc --help`, and `kicad-cli sch export bom --help`
  before trusting a run.
- The Python checkers were tested here against synthetic inputs and
  against the deliberate-failure board's real BOM, review record, and
  `sim/NA.md`. ERC/DRC could not run here (`kicad-cli` absent).
- The deliberate-failure board next to this harness
  (`../deliberate-failure-board/`, see its `EXPECTED.md`) is the
  fixture that proves the harness catches known faults. Run it first.
