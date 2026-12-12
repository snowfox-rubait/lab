#!/usr/bin/env bash
# Project 16 - install / upgrade dlbot inside LXC 255. Idempotent. Run as root AFTER provision.sh:
#   cd /root/dlbot-src && DLBOT_TOKEN=<bot token> bash deploy/install.sh     # token only needed once
# Re-running upgrades the code and units and keeps /etc/dlbot (config, secrets, profiles) untouched.
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"
ETC=/etc/dlbot
VPY=/opt/dlbot/venv/bin/python
SECRETS=$ETC/secrets.env

echo "[1/7] python venv (root-owned: the service user cannot modify what it executes)"
python3 -m venv /opt/dlbot/venv
/opt/dlbot/venv/bin/pip install --disable-pip-version-check -q --upgrade pip
/opt/dlbot/venv/bin/pip install --disable-pip-version-check -q --upgrade "$SRC/bot"
# same-version local installs can be skipped by pip, so always refresh the package itself
/opt/dlbot/venv/bin/pip install --disable-pip-version-check -q --force-reinstall --no-deps "$SRC/bot"
install -d -m 755 /opt/dlbot/scripts
if [ -d "$SRC/scripts" ]; then
  for f in "$SRC"/scripts/*.py; do
    [ -f "$f" ] && install -m 755 -o root -g root "$f" "/opt/dlbot/scripts/$(basename "$f")"
  done
fi

echo "[2/7] config files (existing ones are never overwritten)"
install -d -m 750 -o root -g dl $ETC $ETC/profiles
[ -f $ETC/config.toml ] || install -m 640 -o root -g dl "$SRC/config/config.example.toml" $ETC/config.toml
# VPN credentials placeholder (0600, root). Fill it in before starting the torrent stack.
[ -f $ETC/gluetun.env ] || install -m 600 -o root -g root "$SRC/config/gluetun.env.example" $ETC/gluetun.env
for f in rules scripts; do
  if [ ! -f "$ETC/$f.toml" ]; then
    printf '# see config/%s.example.toml in the project repo\n' "$f" > "$ETC/$f.toml"
    chown root:dl "$ETC/$f.toml"; chmod 640 "$ETC/$f.toml"
  fi
done
if ! grep -q '^\[script\."sub\.py"\]' "$ETC/scripts.toml"; then
  cat >> "$ETC/scripts.toml" <<'EOF'

[script."sub.py"]
path = "/opt/dlbot/scripts/sub.py"
needs_url = true
args = []
user_args = true
timeout_minutes = 360
send_files = ["transcripts/*.txt", "transcripts.zip"]
EOF
  chown root:dl "$ETC/scripts.toml"; chmod 640 "$ETC/scripts.toml"
fi
if ! grep -q '^\[script\."movetopc\.py"\]' "$ETC/scripts.toml"; then
  cat >> "$ETC/scripts.toml" <<'EOF'

[script."movetopc.py"]
path = "/opt/dlbot/scripts/movetopc.py"
needs_url = false
args = []
user_args = true
timeout_minutes = 360
send_files = ["movetopc-report.txt"]
EOF
  chown root:dl "$ETC/scripts.toml"; chmod 640 "$ETC/scripts.toml"
fi
for s in drive.py mega.py; do
  if ! grep -q "^\[script\.\"$s\"\]" "$ETC/scripts.toml"; then
    cat >> "$ETC/scripts.toml" <<EOF

[script."$s"]
path = "/opt/dlbot/scripts/$s"
needs_url = true
args = []
timeout_minutes = 180
EOF
    chown root:dl "$ETC/scripts.toml"; chmod 640 "$ETC/scripts.toml"
  fi
done

echo "[3/7] secrets (generated here, never leave this machine)"
rand() { "$VPY" -c "import secrets; print(secrets.token_hex($1))"; }
if [ ! -f $SECRETS ]; then
  umask 077
  {
    echo "DLBOT_TOKEN=${DLBOT_TOKEN:-}"
    echo "DLBOT_DB_KEY=$("$VPY" -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
    echo "DLBOT_ARIA2_SECRET=$(rand 24)"
    echo "DLBOT_TORRENT_ARIA2_SECRET=$(rand 24)"
    echo "DLBOT_HUB_HMAC=$(rand 32)"
  } > $SECRETS
  chown root:root $SECRETS; chmod 600 $SECRETS
elif [ -n "${DLBOT_TOKEN:-}" ]; then
  sed -i "s|^DLBOT_TOKEN=.*|DLBOT_TOKEN=${DLBOT_TOKEN}|" $SECRETS
fi
RPC=$(grep '^DLBOT_ARIA2_SECRET=' $SECRETS | cut -d= -f2-)
sed "s|@RPC_SECRET@|${RPC}|" "$SRC/deploy/aria2.conf.tmpl" > $ETC/aria2.conf
chown root:dl $ETC/aria2.conf; chmod 640 $ETC/aria2.conf

echo "[4/7] pinned updater (root-owned, takes no arguments)"
install -m 755 -o root -g root "$SRC/deploy/dlbot-update.sh" /usr/local/sbin/dlbot-update
install -m 750 -o root -g root "$SRC/deploy/dlbot-claim.sh" /usr/local/sbin/dlbot-claim
touch /var/log/dlbot-update.log; chmod 644 /var/log/dlbot-update.log

echo "[5/7] torrent stack files (copied only; started later, needs VPN credentials)"
install -d -m 755 /opt/dlbot/torrent/aria2
install -m 644 "$SRC/deploy/torrent/compose.yaml" /opt/dlbot/torrent/compose.yaml
install -m 644 "$SRC/deploy/torrent/aria2/Dockerfile" /opt/dlbot/torrent/aria2/Dockerfile
install -m 755 "$SRC/deploy/torrent/aria2/entrypoint.sh" /opt/dlbot/torrent/aria2/entrypoint.sh
install -d -m 750 -o dl -g dl /var/lib/dlbot/torrent

echo "[6/7] systemd units"
install -m 644 "$SRC"/deploy/systemd/*.service "$SRC"/deploy/systemd/*.path "$SRC"/deploy/systemd/*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now aria2-direct.service dlbot-update.path dlbot-update.timer

echo "[7/7] bot service"
if grep -q '^DLBOT_TOKEN=.\+' $SECRETS; then
  systemctl enable dlbot.service
  systemctl restart dlbot.service
  sleep 4
  systemctl --no-pager --full status dlbot.service | head -14 || true
else
  echo "DLBOT_TOKEN is empty in $SECRETS -> dlbot NOT started. Put the token there, then: systemctl enable --now dlbot"
fi
echo "install OK"
