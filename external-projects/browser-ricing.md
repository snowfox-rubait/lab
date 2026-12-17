# browser-ricing (Firefox Neovim)

- **Status:** Live
- **Source:** https://github.com/snowfox-rubait/browser-ricing
- **Hosted / runs:** Runs in Firefox/Zen on the Omarchy workstation; source on GitHub.
- **Stack:** JavaScript (Manifest V2 extension), userChrome CSS, native-messaging Neovim bridge, Hyprland
- **License:** MIT

## What it is

Vim-style modal browsing for Firefox/Zen: a browser extension plus userChrome styling and a native bridge to Neovim, with leader keys, transient pickers, and Super+N launcher integration. The repo also holds `firefox-audit/`, the frozen Phase 1 capability research the product was built from.

## Notes

Went public 2026-12-17 with flagship treatment (license, metadata, CONTRIBUTING, seeded issues, static CI). Honest status: extension is MV2 with MV3 migration tracked as issue #3; acceptance criteria are only partially asserted (~8/50), documented in the repo STATUS.md. Fifth flagship alongside SimpleArch, JADMan, Cookie Master, and task-idea.
