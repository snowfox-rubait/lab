# Deliberate-failure board — expected `make check` result

A minimal 12 V → 3.3 V buck around the MP2307 (SOIC-8), 50 × 30 mm,
with three deliberate faults. Each fault exists to prove one check
catches what the others cannot.

## The three faults

| # | Fault | Should be caught by | How |
|---|-------|--------------------|-----|
| 1 | C3 pin 2 floating, no no-connect marker | ERC | ERC flags the unconnected passive pin |
| 2 | C1 on a 0201 footprint, no BOM exception | BOM | `bom_check.py` denylists 0201/01005 |
| 3 | Regulator FB/EN swapped (U1.5 FB pin on net EN, U1.7 EN pin on net FB) | Datasheet review | ERC/DRC are blind to it; the review record cites the MP2307 pinout (datasheet p. 2) and finds the swap |

## Expected `make check` table

| Check | Result | Reason |
|-------|--------|--------|
| erc | FAIL | C3.2 unconnected |
| drc | PASS | Board routed; schematic parity clean, including SS pad with no net and C3.2 pad with no net |
| bom | FAIL | C1 0201 footprint, no exception |
| spice | N/A | No ngspice model for MP2307 — declared and justified in `sim/NA.md` |
| review | FAIL | Review record complete, verdict FAIL — the FB/EN swap was found |
| **overall** | **FAIL** | |

## What is NOT a fault

- **U1.8 (SS) unconnected.** The MP2307 datasheet allows disabling
  soft-start by leaving SS unconnected. The schematic carries a
  no-connect marker on this pin, so ERC stays quiet. Do not "fix" it.
- **R4 (10k) + C6 (10nF) COMP network.** Placeholder typical values
  for the compensation pin. Verify against the MP2307 datasheet
  compensation section on the PC before claiming they are correct.

## Validation procedure (on rubait's PC)

1. Copy `../../harness/Makefile` and `../../harness/scripts/` into
   this directory.
2. Open `broken-board.kicad_pro` in KiCad 10. Confirm it loads and
   upgrades cleanly (the files were hand-written against KiCad 9-era
   syntax and have never been opened in KiCad).
3. Confirm the `kicad-cli` flags with `--help`:
   `kicad-cli sch erc --help`, `kicad-cli pcb drc --help`,
   `kicad-cli sch export bom --help`.
4. Run `make check`.
5. Compare against the table above. **Report discrepancies rather
   than silently fixing the board to pass** — a mismatch means the
   harness or the board is wrong, and which one matters.

## Known unvalidated items

- Hand-written KiCad 9-era `.kicad_sch` / `.kicad_pcb` files open and
  upgrade cleanly in KiCad 10.
- ERC flags floating passive C3.2 as an error under the project
  settings, and the SS no-connect marker suppresses ERC for U1.8.
- DRC `--schematic-parity` accepts the SS pad with no net and the
  C3.2 pad with no net.
- KiCad 10 `kicad-cli` ERC/DRC/BOM flags match the Makefile.
- Datasheet links for passives and connectors are real and
  appropriate (the BOM checker only verifies the field is non-empty).
- R4/C6 COMP values are acceptable against the MP2307 datasheet.

## Local validation done here (no KiCad available)

- `check_board.py` (scratch validator in /tmp, not a deliverable):
  S-expressions parse, 121 unique UUIDs, 36 schematic pins, 34 PCB
  pads, schematic nets == PCB nets, per-net connectivity, 5,158
  clearance pairs at 0.2 mm, via placement, all three faults present.
  Two real checker bugs were found and fixed in the process: the
  generator's coordinate formatter rounded 3-decimal SOIC-8 pad
  positions to 2 decimals, and the checker's pad clearance used a
  circular approximation that over-reported rectangular pads.
- `bom_check.py` against the board's real BOM: FAIL on C1 0201 only.
- `review_check.py` against the pre-filled record: FAIL via verdict
  (defect found).
- `spice_check.py` against `sim/NA.md`: N/A with justification.
- `make -n check` parses and expands the recipes (kicad-cli absent,
  so ERC/DRC/BOM export could not run here).
