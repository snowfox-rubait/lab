# SimpleArch

- **Status:** Live
- **Source:** https://github.com/snowfox-rubait/simplearch
- **Live:** https://simplearch.live
- **Hosted / runs:** Cloudflare Pages + Pages Functions + KV; GitHub Actions auto-deploy on merge to main; rate-limited script-generation API with server-side generation and 12-character crypto slugs.
- **Stack:** Next.js, TypeScript, Cloudflare Pages/Functions/KV
- **License:** MIT

## What it is

Arch Linux onboarding platform: a visual archinstall guide plus a post-install web selector that generates one safe setup script (GPU drivers, packages, services, dotfiles) across 42 categories. Not a distro — it turns a bare Arch install into a complete daily-driver OS.

## Notes

Canonical domain simplearch.live (2026-12-17); simplearch.snowfox.live 301-redirects there. One of the four flagship projects. Package catalog, guide and contributor template live in [simplearch-content](simplearch-content.md) since the 2026-12-22 content split; this repo is the app (UI, script generation, deploy).
