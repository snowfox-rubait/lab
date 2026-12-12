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

1. The harness lives in this project under [`harness/`](harness/):
   `Makefile` + `scripts/` (`bom_check.py`, `review_check.py`,
   `spice_check.py`, `summarize.py`). Copy the Makefile and `scripts/`
   into a board repo (next to the `.kicad_sch` / `.kicad_pcb`) and run
   `make check`. It runs `kicad-cli` ERC + DRC, ngspice, BOM check
   against real part numbers/stock/footprints, and validates the
   datasheet-review record.
2. Verify the harness catches a deliberately broken board. The fixture
   is [`experiments/000-deliberate-failure-board/`](experiments/000-deliberate-failure-board/)
   — a hand-written MP2307 buck with three deliberate failures (see its
   `EXPECTED.md` for the expected `make check` table and the PC
   validation procedure):
   - an unconnected power pin (C3 pin 2, no no-connect marker) — ERC must catch it;
   - a wrong footprint (C1 on 0201, no BOM exception) — BOM check must catch it;
   - **a plausible pin swap: feedback and enable swapped on the regulator** — ERC/DRC will mostly *not* catch this (the netlist is connected, just wrong). The fresh-session datasheet review (§4) must catch it. If the review misses the swap, the review procedure has failed — that is not a pass.
3. Record the harness commands and the deliberate-failure result in the experiment log.
4. Only then run EXP-001.

> **Status:** the harness and fixture are drafted and validated only
> against a scratch checker here (no KiCad available in the drafting
> environment). They have **not** yet been run against real KiCad on
> the PC — see `experiments/000-deliberate-failure-board/EXPECTED.md`.
> Do not treat a `make check` run as evidence until that validation
> is done and recorded.

`make check` must fail the run on any ERC error, DRC error, ngspice failure, or BOM mismatch. A warning-only failure mode is not acceptable — the agent will learn to ignore warnings.

Every check in the harness reports one status: **PASS**, **FAIL**, or **N/A**. N/A is allowed only with a written justification in the experiment log. A missing SPICE model is N/A, not a failure: Gordian outputs a KiCad schematic, not a SPICE testbench, and many buck-controller ICs have no ngspice model. In that case the log must declare `ngspice: N/A` with the reason (e.g. "no ngspice model for `<part>`") and state what was not simulated. An unjustified N/A fails the run exactly like a FAIL — otherwise the harness either can never pass, or ends up skipping the check without anyone noticing.

---

## 3. EXP-001 — Gordian buck test

1. Complete §11 (sandboxing + router-jar verification) before the first Gordian run. A board repo for the test gets its gitleaks hook (§12) before its first commit.
2. Build Gordian from source at the pinned commit (`fb5364ba3b75c1c2fef9000aa0aace42828ff9dd` — see README §2). Record the exact commit and the Konnect version in the experiment log.
3. Copy [`config/gordian-config.example.toml`](config/gordian-config.example.toml) to `~/.config/gordian/config.toml` and fill in the LLM model/key locally. Never commit the filled-in file.
4. Run, from a scratch board directory:
   ```bash
   gordian agent --project ./buck-test "a 3.3V buck converter from 12V, 2A"
   ```
5. Open the result in KiCad. Review against datasheets (§4), run `make check`, record every failure the harness catches and every failure it misses.
6. Pass criteria: ERC/DRC clean **and** fresh-session datasheet review clean (every pin cited to a datasheet page) **and** BOM check clean **and** every `make check` item PASS or N/A with a written justification.

---

## 4. Datasheet review (fresh session)

1. Start a fresh Claude session with no design context.
2. Give it only the netlist/schematic and the datasheets for every IC.
3. Ask it to verify every IC pin against its datasheet: pin number, pin name, electrical type, required passives, absolute maximums. **Every pin verified must cite the datasheet page it was checked against.** The review is still an LLM: a citation is what makes its claims checkable.
4. The review session must read the supplied PDFs. If a pin or requirement is not in the supplied datasheet, it must say so — it must not answer from memory. A claim with no source in the supplied files is an unverified claim, not a pass.
5. Personally spot-check the critical pins on EXP-001: VIN, EN, FB, SW, GND. The human spot-check is part of the pass criteria, not optional.
6. Any mismatch is a design failure, even if ERC/DRC passed. Record mismatches in the experiment log; do not let the same session that designed the board review it.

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

---

## 11. Sandboxing Gordian

Gordian is built from a repo with 2 stars and no releases, and it runs a vendored prebuilt binary (`vendor/freerouting.jar`) under an agent that executes tools. It does not run unsandboxed on the workstation.

1. **Verify the router jar before the first run.** Read `vendor/freerouting.version` from the pinned checkout (not from `main` — the version may differ), download the official Freerouting jar of that same version from the Freerouting releases, and compare SHA-256 hashes:
   ```bash
   sha256sum vendor/freerouting.jar
   sha256sum /path/to/official-freerouting-<version>.jar
   ```
   The hashes must match. Record the version and both hashes in the experiment log. A mismatch means stop — do not run Gordian.
2. **Sandbox the run.** Use bubblewrap, firejail, or Podman: only the project directory is writable, the rest of the home directory is not visible or is read-only, and network is limited to the LLM endpoint as far as the chosen tool allows. Record the exact tool and command in the experiment log.
3. **If full egress restriction is not achievable** with the chosen tool, record that as a limitation in the log — do not silently run unsandboxed. The sandbox may be tightened later; the log must say what the actual exposure was.
4. Gordian still needs its config (`~/.config/gordian/config.toml`, which holds the LLM API key). Give the sandbox read access to that one file, nothing else under `~/.config`.

## 12. Secrets scan

The lab repo is public, and so is every board repo. "Never commit the filled-in config" cannot depend on remembering.

1. Install gitleaks on the workstation.
2. Before the first commit in every board repo, add a pre-commit hook that runs `gitleaks protect --staged`. A commit containing a secret must fail at the hook, not after pushing.
3. Record in the experiment log that the hook is installed for that board repo. A board repo without the hook does not get its first commit.
4. If gitleaks flags something, treat it as a real secret until proven otherwise: rotate it, remove it from history if it was ever committed, and record the incident in the log.
