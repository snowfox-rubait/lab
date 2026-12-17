# DeskGo (OpenPort)

- **Status:** Concept, halted at Phase 1
- **Source:** https://github.com/snowfox-rubait/deskgo
- **Hosted / runs:** Concept documentation on GitHub; no hardware built yet
- **Stack:** Modular ARM thin-client hardware concept, Sunshine/Moonlight streaming
- **License:** MIT

## What it is

Modular, repairable, open-source thin-client hardware that streams
video/audio from a desktop PC to a portable ARM device and forwards
keyboard/mouse/touchpad input back. The desktop does all computation;
the client only hardware-decodes and displays. Three tiers
(75Hz / 120Hz / 240Hz+), Framework-inspired modularity, transparent BOM.

Roadmap: Phase 1 software prototype on existing hardware, Phase 2
Orange Pi 5, Phase 3 full hardware, Phase 4 open-source release.

## Notes

Concept-phase and halted at Phase 1 — no ARM dev board yet. Analysis
verdict is conditional: the modular/repairable hardware concept
survives, the unmeasured near-zero-latency claim does not. Adopt
Sunshine/Moonlight for streaming, build only the hardware, measure
latency first on the existing PC + phone setup (lab project 19).
Made public 2026-12-17.
