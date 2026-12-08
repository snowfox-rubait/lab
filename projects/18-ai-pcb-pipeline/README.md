# 🔌 Project 18: AI Circuit / PCB Pipeline (`ai-pcb-pipeline`)

> **Project ID:** `18-ai-pcb-pipeline`
> **Target Node:** Main PC Workstation (OmarchyOS — Arch + Hyprland). This is a workstation toolchain project, **not** a Snowfox/Proxmox service: no LXC, no VM, no ingress, no public endpoint.
> **Status:** 🟡 Draft / Experiment — documentation only. No tools installed, no boards designed, no boards ordered.
> **Source notes:** `ai-pcb-pipeline-notes.md`, supplied 2026-12-08. Two corrections from verification on 2026-12-08 are baked into this draft (see §3).
> **Operations:** [`runbook.md`](runbook.md)
> **Experiments:** [EXP-001: Gordian buck-converter test](experiments/001-gordian-buck-test.md) *(PENDING)*

---

## 🎯 1. Overview & Goal

Describe a circuit, have an AI plan it, design it, test it, and output files ready for fabrication — with the agent drafting, automated checks verifying, and a human signing off. No tool does this fully hands-off yet, and this project assumes it never will: a passing ERC/DRC does **not** mean the board works.

### The pipeline

1. **Spec:** one `spec.md` per board — requirements, block diagram, voltage/current budget, key parts + datasheet links.
2. **First draft:** Gordian reads the spec, generates schematic + routed PCB.
3. **Refine:** open in KiCad; Claude Code + Konnect fix and adjust interactively.
4. **Verify:** one script (`make check`) runs ERC/DRC, ngspice, firmware sim, datasheet review, BOM check.
5. **Loop:** agent reads failures, fixes, re-runs until clean.
6. **Export:** `kicad-cli` makes Gerbers, drill, BOM, pick-and-place. Order a small batch (5) from JLCPCB or PCBWay.
7. **Git:** one repo per board, so mistakes can be diffed and reverted.

### Human stays responsible for

- Approving the spec and the parts.
- Final look at layout + 3D view.
- Anything high-speed / RF / mains / high-current — the agent pipeline is not trusted for these at all.
- Testing the physical board.

---

## 🛠️ 2. Toolchain (core setup)

| Tool | Role | Pinned / verified state (2026-12-08) |
| :--- | :--- | :--- |
| **KiCad 10** | EDA workstation / hub. Open formats, scriptable, `kicad-cli` for ERC/DRC/exports. Everything else plugs into it. | Real. 10.0.0 released 2026-03-20; 10.0.8 released 2026-10-30. |
| **Gordian** (`Gordian-EDA/agent`) | Autonomous agent: prompt → KiCad schematic + routed PCB. Open source (Apache-2.0), Rust. Deterministic schematic engine + PCB auto-layout (Freerouting, ground pour, DRC). LLM only plans. | **Pinned to commit `fb5364ba3b75c1c2fef9000aa0aace42828ff9dd`.** 0 releases. 2,364 commits since 2026-06-10, but 2 stars / 0 forks on 2026-12-08 — high churn, near-zero external validation. **No SPICE mentioned in its README.** Requires Rust ≥ 1.85, KiCad 10, Java 25 (Freerouting is a JVM router). Run: `gordian agent --project ./board "prompt"`. |
| **Konnect-EDA** (`Orchis-ai-LLC/Konnect-EDA`) | Interactive agent: native KiCad 10 plugin exposing 237 tools to Claude/Codex via MCP. Use for steering and fixing after Gordian. | **Correction vs source notes:** `mixelpixx/Konnect` is archived. The successor is **closed source, commercial, beta** — free for students/hobbyists/individual developers now and after 1.0, businesses need a commercial licence. 256 stars, 3 releases on 2026-12-08. KiCad 10 only. A closed binary is a reproducibility break in an otherwise open pipeline; record the installed version per experiment. |
| **Claude Code** | Driver for Konnect and the check loop. Runs `make check`, reads failures, fixes. | — |
| **ngspice** | Analog simulation (power supplies, filters, level shifting). Native on Linux, integrated with KiCad. Default SPICE choice. | — |
| **Freerouting** | Autorouter. Built into Gordian's PCB stage. | Requires Java 25 on `PATH` (see Gordian row). |
| **`kicad-cli`** | Headless ERC/DRC and manufacturing exports. Backbone of `make check`. | Ships with KiCad 10. |
| **Datasheet review (fresh Claude session)** | Verify every IC pin against its datasheet. Biggest-value check — hallucinated pinouts are the #1 cause of dead AI boards. Fresh session = only netlist + datasheets, no design context. | Procedure in [`runbook.md`](runbook.md#4-datasheet-review-fresh-session). |
| **BOM check** | Real part numbers, stock, correct footprints, hand-solderable sizes. AI may pick 0201 parts or footprints that don't match the datasheet. | Prefer 0805 or larger for hand soldering unless a part forces smaller. |
| **Wokwi CLI** (only if the board has an MCU) | Firmware simulation in CI. `wokwi-cli --expect-text ...` fails the run on mismatch. Needs API token; simulation runs in the cloud. Supports most Espressif chips. | **Caveat:** Wokwi tests against its own `diagram.json` wiring, not your KiCad board. Generate `diagram.json` from the KiCad netlist or it can test a different circuit than the one you build. |
| **Git** | Version control per board. Agents make mistakes. | One repo per board; this project holds only the toolchain. |

---

## 🔍 3. Consider / skip (from source notes, verified where stated)

**Consider, depends on use case:** ProtoFlow (turnkey prototype app, own editor + AI, KiCad import/export, founded 2026 — young, an alternative to the KiCad pipeline, not part of it); LTspice (only for Analog Devices switchers needing exact models; otherwise ngspice covers it); Quilter (commercial, physics/RL placement+routing, only once Freerouting struggles — needs a finished schematic); CELUS (architecture/component selection, commercial, details unverified); tscircuit / Atopile (circuits as code — LLMs generate code reliably, diffable; Atopile targets KiCad); Flux.ai (browser all-in-one, cloud-hosted projects); EasyEDA Pro + AI agent (tight JLCPCB/LCSC integration); Cadence / commercial agentic EDA (not a hobby budget).

**Skip:** SimulIDE (its own README says it is not an accurate circuit analysis simulator); random unvetted "AI PCB agent" GitHub repos (e.g. `assalas/pcb-designer-ai-agent`); Quilter/CELUS as a starting point (commercial, solve problems simple boards don't have).

**Open-source fallback for Konnect:** KiCAD MCP Server (`mixelpixx/KiCAD-MCP-Server`, MIT, actively maintained) — the project Konnect-EDA grew out of. KiCad 9 and 10, works through KiCad's Python API (SWIG), which KiCad 11 removes. If the closed Konnect binary becomes a problem, this is the first fallback to evaluate, not a second autonomous agent.

---

## ⚠️ 4. Known failure modes (what the AI gets wrong)

- Hallucinated pinouts (main cause of dead boards).
- Wrong or unassemblable footprints (e.g. 0201 instead of 0805).
- Mistakes DRC can't see: button on the wrong pin, LED that can never turn on, open power pin, antenna over copper.
- **Plausible pin swaps, e.g. feedback and enable swapped on the regulator.** ERC/DRC cannot see this at all — the netlist is connected, just wrong. Only the datasheet review can catch it, which is why the deliberate-failure test (§5) includes one.
- Weak on high-speed, RF, EMC, thermal, current-heavy layouts.
- A passing DRC does **not** mean the board works.

---

## 🚦 5. Gates: when this stops being an experiment

This project is **conditional accept** as an experiment. It is promoted to a trusted pipeline only if EXP-001 and the first real board meet all of these; it is demoted if any kill criterion fires.

**Phase 0 (first, before trusting any agent):** build the `make check` harness. No Gordian run counts until the harness itself is verified to catch a deliberately broken board.

**EXP-001 — Gordian buck test:** `3.3V buck from 12V, 2A`. Pass = ERC/DRC clean **and** fresh-session datasheet review clean (every pin cited to a datasheet page) **and** BOM check clean **and** every `make check` item reported as PASS or as N/A with a written justification in the log. A missing ngspice model is N/A, not a failure and not a silent skip: the log must declare it and state what was not simulated. See [`experiments/001-gordian-buck-test.md`](experiments/001-gordian-buck-test.md).

**First real project (only after EXP-001 passes):** something simple — ESP32 + USB-C power + one sensor. Wire in Wokwi (with netlist-generated `diagram.json`) once an MCU board is in play.

**Promotion to trusted pipeline:** EXP-001 passes, the first real board passes all checks, and one ordered 5-board batch is built and works as specified.

**Kill criteria (any one demotes the tool, not the project):**

- Pinout or footprint errors get past `make check` on the EXP-001 test → drop Gordian, keep Konnect/manual KiCad only.
- Konnect's closed binary blocks a reproducible install, or its licence changes for hobby use → evaluate KiCAD MCP Server as the replacement.
- Two agents have to be debugged at once to explain a board failure and the cause can't be attributed → simplify to one agent in the loop.

---

## 🔒 6. Secrets & supply chain

- Gordian's LLM API key lives in `~/.config/gordian/config.toml` on the workstation. **Never commit it.** See [`config/gordian-config.example.toml`](config/gordian-config.example.toml) for the shape; copy it, fill in the key locally, keep it out of git.
- Wokwi CLI needs an API token; same rule — local config only, never in a board repo.
- Gordian has no releases: it is built from source at the pinned commit above. Record the commit in every experiment log; a rebuild at a different commit is a different tool and invalidates comparisons.
- **Gordian is sandboxed; its vendored router is verified.** Before the first run, read `vendor/freerouting.version` from the pinned checkout, download the official Freerouting jar of that same version, and compare SHA-256 hashes. A mismatch means stop — do not run. Run Gordian under bubblewrap, firejail, or Podman with only the project directory writable and network limited to the LLM endpoint as far as the chosen tool allows; record the exact tool and command in the experiment log. If full egress restriction is not achievable with the chosen tool, record that as a limitation — do not silently run unsandboxed. Full procedure in [`runbook.md`](runbook.md#11-sandboxing-gordian).
- **Konnect is a closed binary running inside KiCad with access to your project files.** §6 above records its version for reproducibility; that is not trust. Treat it as untrusted code with file access: keep board work in its own directory, keep secrets out of the project tree, and prefer the open-source KiCAD MCP Server fallback (§3) if the closed binary ever becomes a problem.
- No board repo, spec, or experiment log may contain credentials, tokens, or API keys.
- **Secrets scanning backs up that rule.** This repo is public, and so is every board repo. Every board repo gets a gitleaks pre-commit hook (`gitleaks protect --staged`) before its first commit, so "never commit the filled-in config" does not depend on remembering. Procedure in [`runbook.md`](runbook.md#12-secrets-scan).

---

## 📁 7. Project layout

```text
projects/18-ai-pcb-pipeline/
├── README.md                  # this file: architecture, toolchain, gates
├── runbook.md                 # operations: harness, review, export, ordering
├── config/
│   ├── gordian-config.example.toml   # Gordian config shape (no secrets)
│   └── spec-template.md              # per-board spec.md template
├── harness/                   # Phase 0 `make check` harness (see runbook §2)
│   ├── Makefile
│   ├── README.md
│   ├── bom-exceptions.example.md
│   ├── review-record.template.md
│   └── scripts/               # bom/review/spice/summarize checkers
└── experiments/
    ├── 000-deliberate-failure-board/ # harness fixture (MP2307 buck, 3 faults)
    └── 001-gordian-buck-test.md      # EXP-001 (PENDING)
```

Per-board work lives in **one repo per board**, outside this project. This project holds only the shared toolchain, templates, and experiment logs.

---

## 🔬 8. Experiment log

- [EXP-001: Gordian buck-converter test (3.3V from 12V, 2A)](experiments/001-gordian-buck-test.md) — PENDING
