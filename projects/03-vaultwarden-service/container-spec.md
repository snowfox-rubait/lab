# Vaultwarden Container Specification (live, 2026-12-22)

The container in LXC 220 is managed by hand with `docker run` (no compose
file). This document is the rebuild recipe. Secret values are **not** stored
here: `DATABASE_URL` and the TLS material live only on the server.

## Image

- `vaultwarden/server` **pinned by digest**, never floating `latest`:
  `vaultwarden/server@sha256:56a42f2a8c00a9cdc4ba9e4bcbbe752799d2fa602544b380aa487ca1013ff950`
  (version 1.38.0, built 2026-12-20)
- Update procedure: snapshot LXC 210 + 220, `docker pull`, recreate with the
  new digest, verify `/alive` and `/api/config`, delete the old container and
  image so a stale open-signup config can never be restarted by accident.

## Run specification

```bash
docker run -d --name vaultwarden --restart unless-stopped \
  -p 10.20.20.11:8443:80 -p 127.0.0.1:8443:80 \
  -v /vw-data:/data \
  --cap-drop ALL --security-opt no-new-privileges:true \
  --read-only --tmpfs /tmp --pids-limit 512 \
  --log-opt max-size=10m --log-opt max-file=3 \
  -e SIGNUPS_ALLOWED=false \
  -e INVITATIONS_ALLOWED=false \
  -e SENDS_ALLOWED=false \
  -e SHOW_PASSWORD_HINT=false \
  -e DOMAIN=https://vault.snowfox.live \
  -e WEBSOCKET_ENABLED=true \
  -e ROCKET_ADDRESS=0.0.0.0 -e ROCKET_PORT=80 \
  -e ROCKET_TLS='{certs="/data/ssl/server.crt",key="/data/ssl/server.key"}' \
  -e ATTACHMENT_SIZE_LIMIT=10240 \
  -e USER_ATTACHMENT_LIMIT=102400 \
  -e USER_SEND_LIMIT=51200 \
  -e DATABASE_URL='<secret, server-side only>' \
  vaultwarden/server@sha256:<pinned digest>
```

Notes:

- No port 3012 publish: Vaultwarden serves WebSockets on the main HTTPS port
  since 1.37.x; nginx proxies `/notifications/hub` to 8443.
- No `ADMIN_TOKEN` is set, so `/admin` is disabled in the app as well as
  allowlisted in nginx.
- The web vault still renders a "Create account" link; registration is
  blocked at the app, at nginx (`403` on `/api/accounts/register`), and at
  Cloudflare (WAF block rule on the same path).

## Data directory permissions

- `/vw-data` `0700`, `/vw-data/attachments` `0700`, `/vw-data/rsa_key.pem`
  `0600`, `/vw-data/ssl/server.key` `0600`.

## Source restriction (DOCKER-USER)

Only nginx-public (`10.20.20.10`) and localhost may reach 8443; everything
else in the public zone is dropped. Installed as
`/usr/local/sbin/vaultwarden-firewall.sh` +
`vaultwarden-firewall.service` (copies in `services/`). The
`ESTABLISHED,RELATED` return rule must stay first, otherwise reply packets
match the DROP rule and connections time out.
