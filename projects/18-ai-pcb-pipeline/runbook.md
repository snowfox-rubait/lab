# Project 18 Runbook: AI Circuit / PCB Pipeline

> **Scope:** workstation toolchain on the OmarchyOS PC. Nothing in this runbook touches Snowfox/Proxmox, and no step installs anything until Phase 0 is explicitly approved.
> **Status:** 🟡 Draft / Experiment. EXP-001 is PENDING.

---

## 1. Health checks (toolchain presence, no install)

```bash
kicad-cli version          # expect KiCad 10.x (10.0.8 current as of 2026-10-30)
cargo --version            # Gordian needs Rust >= 1.85
java -version              # Gordian's Freerouting needs Java 25 on PATH
ngspice --version
```

If any of these is missing, that is a Phase 0 finding to record — do not install mid-experiment without noting it in the experiment log.

---

## 2. Phase 0 — Build the `make check` harness first

Before any agent output is trusted:

1. Create the harness in a scratch board repo (not in this project): `kicad-cli` ERC + DRC, ngspice run, BOM check against real part numbers/stock/footprints.
2. Verify the harness catches a deliberately broken board (e.g. an unconnected power pin, a wrong footprint). A harness that passes everything is untested.
3. Record the harness commands and the deliberate-failure result in the experiment log.
4. Only then run EXP-001.

`make check` must fail the run on any ERC error, DRC error, ngspice failure, or BOM mismatch. A warning-only failure mode is not acceptable — the agent will learn to ignore warnings.

---

## 3. EXP-001 — Gordian buck test

1. Build Gordian from source at the pinned commit (`fb5364ba3b75c1c2fef9000aa0aace42828ff9dd` — see README §2). Record the exact commit and the Konnect version in the experiment log.
2. Copy [`config/gordian-config.example.toml`](config/gordian-config.example.toml) to `~/.config/gordian/config.toml` and fill in the LLM model/key locally. Never commit the filled-in file.
3. Run, from a scratch board directory:
   ```bash
   gordian agent --project ./buck-test "a 3.3V buck converter from 12V, 2A"
   ```
4. Open the result in KiCad. Review against datasheets (§4), run `make check`, record every failure the harness catches and every failure it misses.
5. Pass criteria: ERC/DRC clean **and** fresh-session datasheet review clean **and** BOM check clean.

---

## 4. Datasheet review (fresh session)

1. Start a fresh Claude session with no design context.
2. Give it only the netlist/schematic and the datasheets for every IC.
3. Ask it to verify every IC pin against its datasheet: pin number, pin name, electrical type, required passives, absolute maximums.
4. Any mismatch is a design failure, even if ERC/DRC passed. Record mismatches in the experiment log; do not let the same session that designed the board review it.

---

## 5. Refine with Konnect (interactive)

1. Install Konnect-EDA from its releases via KiCad 10 → Plugin and Content Manager → Install from File. Verify: PCB Editor → Tools → External Plugins → Konnect.
2. Record the installed Konnect version in the experiment log.
3. Use Konnect/Claude Code for steering and fixing after Gordian — placement tweaks, routing fixes, footprint swaps — re-running `make check` after each change.
4. If the Konnect plugin does not appear, check the KiCad version is 10 (Konnect-EDA is KiCad 10 only) before anything else.

---

## 6. Export & ordering

1. Export with `kicad-cli`: Gerbers, drill files, BOM, pick-and-place.
2. Human final check: layout + 3D view, footprints against datasheets, hand-solderable sizes (prefer 0805 or larger).
3. Order a small batch (5) from JLCPCB or PCBWay. Do not order a large batch on a first revision.
4. When the boards arrive, test against the spec and record the result in the experiment log — that physical test is the promotion evidence (§5 of the README), not the DRC report.

---

## 7. Wokwi (MCU boards only)

1. Generate `diagram.json` from the KiCad netlist. Do not hand-write it — a hand-written diagram can test a different circuit than the one being built.
2. Run `wokwi-cli --expect-text ...` so a firmware mismatch fails the run.
3. Wokwi needs an API token and runs simulations in the cloud; keep the token in local config only.

---

## 8. Per-board spec

Every board starts from [`config/spec-template.md`](config/spec-template.md): requirements, block diagram, voltage/current budget, key parts + datasheet links. No Gordian run without a written spec — the spec is what the datasheet review checks against.

---

## 9. Troubleshooting

- **Gordian build fails:** check Rust ≥ 1.85 first, then that the checkout is exactly the pinned commit. A different commit is a different tool.
- **Freerouting never starts / PCB stage hangs:** check Java 25 is on `PATH` (`java -version`). Gordian bundles `vendor/freerouting.jar` and drives it as a subprocess.
- **Konnect plugin missing:** confirm KiCad 10 and a restart after install; check the installed Konnect version matches a current release.
- **`make check` passes but the board is wrong:** that is a harness gap, not a pass. Add the missing check (usually a datasheet-review or BOM item) and record it — this is the most valuable kind of experiment-log entry.
- **Agent and harness disagree about a failure:** trust the harness and the datasheet, not the agent's explanation. Re-run the failing check in isolation and record the raw output.

---

## 10. Rollback

- There is nothing deployed to roll back: this project installs no service. Rollback is per-board-repo: `git revert` the bad agent commit in that board's repo.
- If a Gordian or Konnect upgrade changes behaviour mid-board, pin back to the recorded version/commit from the experiment log and note the change.
