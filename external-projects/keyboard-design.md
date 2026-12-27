# keyboardDesign

- **Status:** Live
- **Source:** https://github.com/snowfox-rubait/keyboardDesign
- **Hosted / runs:** Runs on the Omarchy workstation; source on GitHub.
- **Stack:** Kanata, Hyprland, XCompose/fcitx5, Bijoy Bangla
- **License:** MIT

## What it is

Kanata keyboard layers and a Bijoy Bangla typing setup for Hyprland/Omarchy. The keyboard is the interface.

Compose lives here too (2026-12-27/28): `Super` tap into `r2`, then `c`
emits the `menu` keycode and returns to `base`; Hyprland's
`kb_options = "compose:menu"` turns that into `Multi_key`, and fcitx5
serves the sequences from `~/.XCompose`, which is symlinked into this
repo (`xcompose/.XCompose`) so sequence edits show up in `git status`.
The full chain is documented in the repo's `kanata-setup.md`.

## Notes

The live `kanata.kbd` is symlinked from [dotfiles](dotfiles.md); this
repo holds a synced copy plus the layout documentation
(`KEYMAP_OVERVIEW.md`). The bar widgets that used to live here are their
own repos now: [omarchy-kanata-layer-indicator](omarchy-kanata-layer-indicator.md)
and [omarchy-kanata-restart](omarchy-kanata-restart.md).
