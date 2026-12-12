#!/bin/sh
# homelab-alert-check.sh - Proxmox host checks -> signed events to the n8n hub receiver
# (Project 09 "Hub: Homelab Alerts", POST http://10.10.10.25:5678/webhook/homelab-notify).
# Secret: HOMELAB_HMAC in /etc/homelab-alert.env (0600, root). Never commit the secret.
# Dedupe state: /var/lib/homelab-alert/state (issue-key -> last-sent epoch).
set -u
# Cron's default PATH (/usr/bin:/bin) excludes /usr/sbin, where qm/pct/pvesm/
# smartctl live; without this every guest check failed as "not found" and was
# reported as guest-down (false alerts 2026-12-12/13). Set PATH explicitly so
# the script does not depend on the caller's environment.
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export PATH
ENV_FILE=/etc/homelab-alert.env
STATE_DIR=/var/lib/homelab-alert
STATE_FILE=$STATE_DIR/state
URL=http://10.10.10.25:5678/webhook/homelab-notify
[ -r "$ENV_FILE" ] || exit 0
. "$ENV_FILE"
[ -n "${HOMELAB_HMAC:-}" ] || exit 0
mkdir -p "$STATE_DIR"; touch "$STATE_FILE"
NOW=$(date +%s)

send_event() { # kind text
  body=$(printf '{"source":"proxmox","kind":"%s","text":"%s","ts":%s}' "$1" "$2" "$NOW")
  sig=$(printf '%s' "$body" | openssl dgst -sha256 -hmac "$HOMELAB_HMAC" | awk '{print $NF}')
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 -X POST "$URL" -H 'Content-Type: application/json' \
    -H "X-Signature: sha256=$sig" --data-binary "$body") || code=000
  [ "$code" = 200 ]
}
# alert KEY REPEAT_SECONDS KIND TEXT
alert() {
  key=$1; repeat=$2; kind=$3; text=$4
  last=$(awk -v k="$key" '$1==k{print $2}' "$STATE_FILE" | tail -n 1)
  if [ -z "${last:-}" ] || [ $((NOW - last)) -ge "$repeat" ]; then
    if send_event "$kind" "$text"; then
      grep -v "^$key " "$STATE_FILE" > "$STATE_FILE.tmp" 2>/dev/null || true
      echo "$key $NOW" >> "$STATE_FILE.tmp"
      mv "$STATE_FILE.tmp" "$STATE_FILE"
    fi
  fi
}

if [ "${1:-}" = "--test" ]; then
  send_event test "TEST alert from homelab-alert-check.sh on $(hostname) (labelled test, not a natural incident)."
  exit 0
fi

# Failed systemd units on the host
failed=$(systemctl --failed --no-legend --plain 2>/dev/null | awk '{print $1}' | tr '\n' ' ')
[ -n "$(echo "$failed" | tr -d ' ')" ] && alert failed-units 21600 failed-units "Failed systemd units on Proxmox host: $failed"

# Critical guests running. Distinguish "guest confirmed not running"
# (status: stopped/paused/...) from "status check itself failed" (command
# missing, config unreadable, pmxcfs error): the latter must not be reported
# as guest-down. Sets globals DOWN and ERR (space-separated guest labels).
check_guests() {
  DOWN=""; ERR=""
  out=$(qm status 100 2>&1)
  case "$out" in
    "status: running") ;;
    "status: "*) DOWN="$DOWN VM100" ;;
    *) ERR="$ERR VM100" ;;
  esac
  for id in 200 201 202 205 210 220 240 245 255 270; do
    out=$(pct status "$id" 2>&1)
    case "$out" in
      "status: running") ;;
      "status: "*) DOWN="$DOWN LXC$id" ;;
      *) ERR="$ERR LXC$id" ;;
    esac
  done
}
check_guests
if [ -n "$DOWN$ERR" ]; then sleep 10; check_guests; fi
[ -n "$DOWN" ] && alert guest-down 21600 guest-down "Critical guests not running:$DOWN"
# Reuse the guest-down kind (n8n receiver allowlist) with a separate dedupe
# key and explicit wording, so a broken check is visible but not mistaken
# for confirmed-down guests.
[ -n "$ERR" ] && alert guest-check-failed 21600 guest-down "Guest status CHECK FAILED (guests not confirmed down, check qm/pct on host):$ERR"

# local-lvm usage
usage=$(pvesm status 2>/dev/null | awk '$1=="local-lvm"{gsub(/%/,"",$7); print int($7)}')
[ -n "${usage:-}" ] && [ "$usage" -ge 85 ] && alert storage-high 86400 storage-high "local-lvm thin pool at ${usage}% (threshold 85%)."

# SMART degradation beyond the recorded baseline (baseline file set at install)
if command -v smartctl >/dev/null 2>&1; then
  pending=$(smartctl -A /dev/sda 2>/dev/null | awk '$2=="Current_Pending_Sector"{print $10}')
  uncorr=$(smartctl -A /dev/sda 2>/dev/null | awk '$2=="Offline_Uncorrectable"{print $10}')
  base_p=$(cat "$STATE_DIR/smart-baseline-pending" 2>/dev/null || echo "${pending:-0}")
  base_u=$(cat "$STATE_DIR/smart-baseline-uncorrectable" 2>/dev/null || echo "${uncorr:-0}")
  if [ -n "${pending:-}" ] && { [ "$pending" -gt "$base_p" ] || [ "${uncorr:-0}" -gt "$base_u" ]; }; then
    alert disk-health 86400 disk-health "SMART worsening on /dev/sda: pending sectors $pending (baseline $base_p), offline uncorrectable ${uncorr:-?} (baseline $base_u)."
  fi
fi

# Backup staleness for Vaultwarden (220) and db-central (210): newest vzdump older than 8 days
for id in 220 210; do
  newest=$(ls -t /var/lib/vz/dump/vzdump-lxc-$id-*.tar.* 2>/dev/null | head -n 1)
  if [ -z "$newest" ]; then
    alert "backup-stale-$id" 86400 backup-stale "No vzdump backup found on host for LXC $id."
  else
    age=$(( (NOW - $(stat -c %Y "$newest")) / 86400 ))
    [ "$age" -ge 8 ] && alert "backup-stale-$id" 86400 backup-stale "Newest vzdump for LXC $id is ${age} days old."
  fi
done
exit 0
