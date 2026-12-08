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
# Record the harness commands and the deliberate-failure result below.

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
```

Record in Observations: Gordian commit, Konnect version (if used), KiCad version, Java version, LLM model.

## 📊 Observations & Metrics
*Not run yet. Record here: ERC/DRC output, ngspice result, datasheet-review mismatches (if any), BOM issues, and every failure the harness caught vs missed.*

## 🐛 Issues Encountered & Resolution
*None yet.*

## 🏆 Outcome & Next Actions
- [ ] Phase 0: `make check` harness built and verified against a deliberately broken board
- [ ] Gordian built from the pinned commit; versions recorded
- [ ] Buck test run; ERC/DRC + datasheet review + BOM check results recorded
- [ ] Verdict: SUCCEEDED (earn the first real board) or FAILED (record which kill criterion fired — see README §5)
- [ ] If SUCCEEDED: first real board is ESP32 + USB-C power + one sensor, with Wokwi wired in via netlist-generated `diagram.json`
