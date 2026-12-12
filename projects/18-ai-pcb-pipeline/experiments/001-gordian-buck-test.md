---
id: EXP-001
title: "Gordian buck-converter test (3.3V from 12V, 2A)"
date: 2026-12-08
status: PENDING   # Options: PENDING | IN_PROGRESS | SUCCEEDED | FAILED
project: "18-ai-pcb-pipeline"
tags:
  - lab
  - pcb
  - ai-pipeline
---

# EXP-001: Gordian buck-converter test (3.3V from 12V, 2A)

## 🎯 Objective
Establish whether Gordian can produce a correct first draft of a trivial board — a 3.3V buck converter from 12V at 2A — that survives the project's own verification. This is the gate for the whole pipeline: if Gordian cannot do this board, it is not trusted with a real one.

## 🔬 Hypothesis
Gordian (pinned commit `fb5364ba3b75c1c2fef9000aa0aace42828ff9dd`) produces a schematic and routed PCB that pass ERC/DRC, a fresh-session datasheet review, and a BOM check — or, if it fails, the `make check` harness catches every failure. A pass here does not prove Gordian is good; it only earns it the first real board (ESP32 + USB-C power + one sensor).

## ⚙️ Execution Plan / Commands
```bash
# Phase 0 first: build the make check harness (kicad-cli ERC/DRC,
# ngspice, BOM check) and verify it catches a deliberately broken board.
# Deliberate failures: unconnected power pin (ERC must catch),
# wrong footprint (DRC/BOM must catch), and FB/EN swapped on the
# regulator (ERC/DRC will mostly NOT catch — the fresh-session
# datasheet review must catch it; if it misses the swap, the review
# procedure has failed, not the board).
# Record the harness commands and the deliberate-failure result below.
# Every check reports PASS, FAIL, or N/A with a written justification.
# A missing ngspice model is N/A, declared in the log with what was
# not simulated — never a silent skip, never a failure.

# Before the first Gordian run (runbook §11): read
# vendor/freerouting.version from the pinned checkout, download the
# official Freerouting jar of that version, compare SHA-256 hashes
# (mismatch = stop), and run Gordian sandboxed (bubblewrap, firejail,
# or Podman; only the project directory writable; network limited to
# the LLM endpoint as far as the tool allows). Record the tool, the
# exact command, the Freerouting version, and both hashes.
# Board repo gets its gitleaks pre-commit hook (runbook §12) before
# its first commit.

# Then, from a scratch board directory:
kicad-cli version
cargo --version        # expect Rust >= 1.85
java -version          # expect Java 25 (Freerouting)
# Build Gordian from source at the pinned commit; copy
# config/gordian-config.example.toml to ~/.config/gordian/config.toml
# and fill in the LLM model/key locally (never commit it).
gordian agent --project ./buck-test "a 3.3V buck converter from 12V, 2A"
# Open the result in KiCad, run make check, then the fresh-session
# datasheet review (runbook §4) and the BOM check.
# Datasheet review: every pin cited to a datasheet page, reviewer
# reads the supplied PDFs (no answering from memory), and the human
# spot-checks VIN, EN, FB, SW, GND personally.
```

Record in Observations: Gordian commit, Konnect version (if used), KiCad version, Java version, LLM model, sandbox tool + command, Freerouting version + both jar hashes, and the per-check status of every `make check` item.

## 📊 Observations & Metrics
*Not run yet. Record here: ERC/DRC output, ngspice result (or `ngspice: N/A` with reason + what was not simulated), datasheet-review mismatches (if any) with page citations, BOM issues, and every failure the harness caught vs missed.*

## 🐛 Issues Encountered & Resolution
*None yet.*

## 🏆 Outcome & Next Actions
- [ ] Phase 0: `make check` harness built and verified against a deliberately broken board (unconnected power pin, wrong footprint, FB/EN pin swap — the swap caught by datasheet review, not ERC/DRC)
- [ ] Gordian built from the pinned commit; versions recorded
- [ ] Freerouting jar hash verified against the official release; sandbox tool + command recorded
- [ ] Gitleaks pre-commit hook installed in the test board repo before its first commit
- [ ] Buck test run; ERC/DRC + datasheet review (page citations, VIN/EN/FB/SW/GND spot-checked) + BOM check results recorded, with every `make check` item PASS or justified N/A
- [ ] Verdict: SUCCEEDED (earn the first real board) or FAILED (record which kill criterion fired — see README §5)
- [ ] If SUCCEEDED: first real board is ESP32 + USB-C power + one sensor, with Wokwi wired in via netlist-generated `diagram.json`
