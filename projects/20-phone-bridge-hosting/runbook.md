# Runbook — Phone Bridge (LXC 275)

## Service control

```bash
pct exec 275 -- systemctl status phone-bridge
pct exec 275 -- systemctl restart phone-bridge
pct exec 275 -- journalctl -u phone-bridge -n 50
pct exec 275 -- curl -s http://127.0.0.1:8787/health
```

## Pairing a phone

```bash
pct exec 275 -- bash -c "cd /var/lib/phone-bridge && node /opt/android-phone-bridge/dist/cli.js pair --config bridge.config.json --json"
```

Enter the URL (`http://100.97.182.12:8787`) and code in the Phone
Bridge app. Codes expire quickly; regenerate as needed. Pairing,
accessibility, grants, unlock credential, and Shizuku authorization
are per-install and must be redone after any app reinstall.

## Allowlist changes

Peers are exact tailnet IPs in `trustTailnetPeers`
(`/var/lib/phone-bridge/bridge.config.json`, 0600). Edit, then restart
the service. Empty allowlist fails closed by design. Never widen to
ranges; never expose 8787 beyond the tailnet.

## Updates

```bash
pct exec 275 -- bash -c "cd /opt/android-phone-bridge && git pull && npm ci --ignore-scripts && npm run build"
pct exec 275 -- systemctl restart phone-bridge
```

Verify `/health` version after restart. App and server versions
should move together.

## Failure modes

- Phone disconnected: check Tailscale on phone and LXC
  (`pct exec 275 -- tailscale status`), then service health.
- ColorOS kills background apps: Shizuku/bridge app exemptions are
  phone-side; server side is unaffected.
- Unlock failures are app-side (ColorOS bouncer IDs), not server.
- LXC reboot: service and tailscaled are enabled; TUN device is in
  the LXC config (`--dev0`), survives reboot.
