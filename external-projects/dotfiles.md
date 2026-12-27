# dotfiles

- **Status:** Live
- **Source:** https://github.com/snowfox-rubait/dotfiles
- **Hosted / runs:** The Omarchy workstation; clone lives at `~/Work/dotfiles`, source on GitHub.
- **Stack:** Omarchy, Hyprland (Lua), Kanata, bash
- **License:** MIT

## What it is

Manually changed Omarchy configs only — anything identical to the Omarchy
default template is deliberately not tracked, because Omarchy recreates it
on install/refresh. Hand-edited files are symlinked into `$HOME`
stow-style via `link.sh`, so live edits are repo edits and `git status`
is the drift detector; app-written files (`shell.json`, `fcitx5/config`,
`git/config`) stay copies because atomic-rename rewrites would replace a
symlink. No plugins are vendored — each custom Omarchy plugin has its own
repo and `link.sh` clones/links them on restore. A private overlay repo
holds the few configs that are not safe to publish; secrets live in
neither repo.
