#!/bin/sh
# Print a fresh one-time ownership claim code for the bot. Installed as /usr/local/sbin/dlbot-claim (root only).
# The code is single-use and expires (telegram.claim_ttl_minutes, default 15). Only its hash is stored.
# Send it to the bot in a PRIVATE chat:  /claim <code>
set -eu
set -a; . /etc/dlbot/secrets.env; set +a
exec runuser -u dl --preserve-environment -- /opt/dlbot/venv/bin/python -m dlbot claim-code
