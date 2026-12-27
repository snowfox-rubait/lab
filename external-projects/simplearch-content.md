# simplearch-content

- **Status:** Live
- **Source:** https://github.com/snowfox-rubait/simplearch-content
- **Live:** https://simplearch.live (as compiled content)
- **Hosted / runs:** Content-only repo on GitHub; checked out at build time by [SimpleArch](simplearch.md) and compiled into the site. Merging to `main` triggers a rebuild and redeploy, so `main` here is production content.
- **Stack:** JSON catalog, static guide (HTML/CSS/JS), GitHub Actions validation
- **License:** MIT

## What it is

The content behind SimpleArch, split from the app repo on 2026-12-22:
the package catalog (42 categories), the pre-install archinstall guide,
and the contributor package template. Two contribution paths — packages,
categories and guide here; selector UI, script generation and deploy in
the [simplearch](simplearch.md) app repo. A validator gates merges
(duplicate package/software names and URLs fail).
