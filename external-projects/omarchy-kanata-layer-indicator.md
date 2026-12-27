# omarchy-kanata-layer-indicator

- **Status:** Live
- **Source:** https://github.com/snowfox-rubait/omarchy-kanata-layer-indicator
- **Hosted / runs:** Runs on the Omarchy workstation (Quickshell bar); source on GitHub.
- **Stack:** Quickshell/QML, Kanata TCP server, Omarchy
- **License:** MIT

## What it is

Omarchy bar widget showing the active Kanata layer (`BASE` / `R1` / `R2` /
`R3` / armed leaders), fed by Kanata's TCP layer-change events on
`127.0.0.1:5829`. Clicking it restarts `kanata.service` through a scoped
polkit rule. Extracted from [keyboardDesign](keyboard-design.md) /
dotfiles on 2026-12-27 so the plugin has its own home; the live plugin
directory is a clone of this repo.
