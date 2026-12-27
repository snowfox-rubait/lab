# omarchy-kanata-restart

- **Status:** Live
- **Source:** https://github.com/snowfox-rubait/omarchy-kanata-restart
- **Hosted / runs:** Runs on the Omarchy workstation (Quickshell bar); source on GitHub.
- **Stack:** Quickshell/QML, systemd, polkit, Omarchy
- **License:** MIT

## What it is

One-button Omarchy bar widget: a keyboard icon that restarts
`kanata.service` on click, nothing else. Authorization is a scoped
polkit rule allowing the user to restart only that one unit — no
password dialog per click, no sudo. Sits next to the
[layer indicator](omarchy-kanata-layer-indicator.md) in the bar.
