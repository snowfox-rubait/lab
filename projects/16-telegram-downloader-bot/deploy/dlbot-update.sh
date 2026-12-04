#!/bin/sh
# FIXED updater for the download tools. Installed root-owned at /usr/local/sbin/dlbot-update.
# Triggered weekly by dlbot-update.timer and by /update (which only drops update.request).
# It takes no arguments and reads nothing from the request file.
set -eu
LOG=/var/log/dlbot-update.log
REQ=/var/lib/dlbot/update.request
trap 'rm -f "$REQ"' EXIT
exec >>"$LOG" 2>&1
echo "== $(date -Is) update start"
/opt/dlbot/venv/bin/pip install --disable-pip-version-check -q -U "yt-dlp[default,curl-cffi,deno]" gallery-dl "requests[socks]"
echo "yt-dlp $(/opt/dlbot/venv/bin/yt-dlp --version) | gallery-dl $(/opt/dlbot/venv/bin/gallery-dl --version)"
echo "== $(date -Is) update done"
