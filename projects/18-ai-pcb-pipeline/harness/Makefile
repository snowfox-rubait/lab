# make check — AI PCB pipeline harness (Phase 0, Project 18)
#
# Copy this Makefile plus scripts/ into a board repo (next to the
# .kicad_sch / .kicad_pcb), then run `make check`.
#
# Every check writes check-results/<check>.status:
#   line 1: PASS | FAIL | N/A
#   line 2: detail — REQUIRED for N/A (the justification)
# `make check` runs every check even when one fails, then `summarize`
# prints the table and exits non-zero on any FAIL or unjustified N/A.
# A warning-only failure mode is not acceptable: ERC/DRC run with
# --severity-all, so any violation fails the check.
#
# Checks ALWAYS rerun: the status files are outputs, not build
# artifacts to cache. A stale PASS after editing the review record,
# critical-pins, sim/ or bom-exceptions would be worse than a slow run.
#
# Tools (confirm flags on the PC — KiCad 10 flags may differ from the
# KiCad 8/9 docs this was drafted against):
#   kicad-cli sch erc --help
#   kicad-cli pcb drc --help
#   kicad-cli sch export bom --help

KICAD_CLI ?= kicad-cli
NGSPICE   ?= ngspice
PYTHON    ?= python3

SCH ?= $(if $(BOARD),$(BOARD).kicad_sch,$(firstword $(wildcard *.kicad_sch)))
PCB := $(SCH:.kicad_sch=.kicad_pcb)

RESULTS := check-results
ERC_JSON := $(RESULTS)/erc.json
DRC_JSON := $(RESULTS)/drc.json
BOM_CSV  := $(RESULTS)/bom.csv

.PHONY: all check check-board erc drc bom spice review summarize clean help

all: check

check-board:
	@test -n "$(SCH)" || { echo "No .kicad_sch found — run from a board repo or set BOARD=<stem>"; exit 1; }

check: check-board summarize

help:
	@echo "Targets: check (default), erc, drc, bom, spice, review, summarize, clean"
	@echo "Board detected: $(basename $(SCH))  (override with BOARD=<stem>, e.g. BOARD=broken-board)"

# --- ERC -------------------------------------------------------------------
erc:
	@mkdir -p $(RESULTS)
	@set +e; \
	$(KICAD_CLI) sch erc --format json --output $(ERC_JSON) \
	    --severity-all --exit-code-violations $(SCH) \
	    > $(RESULTS)/erc.log 2>&1; \
	code=$$?; \
	if [ $$code -eq 0 ]; then \
	    printf 'PASS\n' > $(RESULTS)/erc.status; \
	elif [ $$code -eq 5 ]; then \
	    printf 'FAIL\nERC violations — see $(ERC_JSON)\n' > $(RESULTS)/erc.status; \
	else \
	    printf 'FAIL\nkicad-cli erc failed (exit %s) — see $(RESULTS)/erc.log\n' "$$code" > $(RESULTS)/erc.status; \
	fi; \
	true

# --- DRC -------------------------------------------------------------------
drc:
	@mkdir -p $(RESULTS)
	@set +e; \
	$(KICAD_CLI) pcb drc --format json --output $(DRC_JSON) \
	    --severity-all --refill-zones --schematic-parity \
	    --exit-code-violations $(PCB) \
	    > $(RESULTS)/drc.log 2>&1; \
	code=$$?; \
	if [ $$code -eq 0 ]; then \
	    printf 'PASS\n' > $(RESULTS)/drc.status; \
	elif [ $$code -eq 5 ]; then \
	    printf 'FAIL\nDRC violations — see $(DRC_JSON)\n' > $(RESULTS)/drc.status; \
	else \
	    printf 'FAIL\nkicad-cli drc failed (exit %s) — see $(RESULTS)/drc.log\n' "$$code" > $(RESULTS)/drc.status; \
	fi; \
	true

# --- BOM -------------------------------------------------------------------
# One row per part (no --group-by): the checker validates every
# reference, footprint, and datasheet link individually.
bom:
	@mkdir -p $(RESULTS)
	@set +e; \
	$(KICAD_CLI) sch export bom \
	    --fields "Reference,Value,Footprint,MPN,Datasheet" \
	    --output $(BOM_CSV) $(SCH) \
	    > $(RESULTS)/bom-export.log 2>&1; \
	code=$$?; \
	if [ $$code -ne 0 ]; then \
	    printf 'FAIL\nBOM export failed (exit %s) — see $(RESULTS)/bom-export.log\n' "$$code" > $(RESULTS)/bom.status; \
	else \
	    $(PYTHON) scripts/bom_check.py --bom $(BOM_CSV) \
	        --exceptions bom-exceptions.md \
	        --status $(RESULTS)/bom.status; \
	fi; \
	true

# --- SPICE -----------------------------------------------------------------
# sim/*.cir present  -> run ngspice in batch, PASS on clean run.
# no .cir, sim/NA.md present -> N/A, with the file's first line as reason.
# neither -> FAIL (an unjustified skip, not a pass).
spice:
	@mkdir -p $(RESULTS)
	@$(PYTHON) scripts/spice_check.py --sim-dir sim \
	    --ngspice "$(NGSPICE)" --status $(RESULTS)/spice.status; \
	true

# --- Datasheet review -------------------------------------------------------
# Validates the review RECORD (format + citations + critical pins),
# not the design itself. The record's verdict carries the design result:
# a record that finds a defect is a FAIL for the board — as it should be.
# (A missing record produces a FAIL status, not a make error.)
review:
	@mkdir -p $(RESULTS)
	@$(PYTHON) scripts/review_check.py \
	    --record review/review-record.md \
	    --critical review/critical-pins.txt \
	    --status $(RESULTS)/review.status; \
	true

# --- Summary ----------------------------------------------------------------
summarize: erc drc bom spice review
	@$(PYTHON) scripts/summarize.py --results-dir $(RESULTS)

clean:
	@rm -rf $(RESULTS)
