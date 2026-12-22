# 🌐 Vaultwarden Cloudflare Production Live Status

> **Access URL:** [https://vault.snowfox.live](https://vault.snowfox.live)  
> **Status:** 🟢 **LIVE & PRODUCTION VERIFIED**  
> **Date Activated:** 2026-10-24  
> **Managed via IaC:** `~/.cloudflare-terraform`

---

## 🛡️ Edge Security & Geo-Fencing Enforced

1. **Bangladesh Geo-Fencing (`ip.geoip.country ne "BD"`):**
   - Implemented via Cloudflare Custom WAF Ruleset (`homelab_geo_fence` in `waf.tf`).
   - Automatically drops all traffic originating from outside Bangladesh at the Cloudflare edge before reaching your local network.
2. **Encrypted QUIC Cloudflare Tunnel:**
   - Active systemd service running in **LXC 202** (`nginx-public` on `vmbr2`).
   - All inbound traffic terminates at `nginx-public` (`10.20.20.10:80`).
3. **Application & WebSocket Reverse Proxy:**
   - Proxies traffic cleanly to **LXC 220** (`vaultwarden` at `10.20.20.11:8443` HTTPS via internal Homelab Root CA).
4. **Admin Panel Lockdown (`/admin`):**
   - Verified returning `HTTP/2 404 Not Found` (stealth lockdown) from external network. Reachable strictly from local workstation (`192.168.1.197`).
5. **Backend Database Isolation & Multi-Tenancy:**
   - Vaultwarden queries the central PostgreSQL 17 cluster in **LXC 210** (`db-central` on `vmbr7` at `10.70.70.10:5432`) over internal mTLS.
   - Serving 7 accounts with 175 total ciphers (2026-12-22).
6. **Registration Lockdown & Storage Governance:**
   - `SIGNUPS_ALLOWED=false` enforced (re-verified 2026-12-22 after an audit
     found it live as `true`; invitations and Sends also disabled).
   - Cloudflare WAF block rule on `/api/accounts/register` for
     `vault.snowfox.live`, plus an nginx `403` on the same path and a login
     rate limit in nginx (free plan allows one Cloudflare rate-limit rule,
     already used by SimpleArch).
   - Zone settings: minimum TLS 1.2, Always Use HTTPS on (2026-12-22).
   - Storage limits enforced: 10 MB maximum attachment size, 100 MB per-user cumulative attachment quota, and 50 MB per-user Bitwarden Send transfer cap.
