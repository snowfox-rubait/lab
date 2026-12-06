#!/bin/sh
# Install/update native Kiwix (kiwix-serve) inside Proxmox LXC 270.
# Run as root inside the container. Idempotent: safe to re-run for updates.
set -eu

KIWIX_TOOLS_URL="${KIWIX_TOOLS_URL:-https://download.kiwix.org/release/kiwix-tools/kiwix-tools_linux-x86_64.tar.gz}"
KIWIX_USER="kiwix"
KIWIX_GROUP="kiwix"
KIWIX_ROOT="/srv/kiwix"
KIWIX_ZIM_DIR="/srv/kiwix/zim"
KIWIX_LIBRARY="/srv/kiwix/library.xml"
KIWIX_SHARE_DIR="/usr/local/share/kiwix"
TMP_DIR="$(mktemp -d /tmp/kiwix-tools.XXXXXX)"
trap 'rm -rf "$TMP_DIR"' EXIT INT TERM

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends ca-certificates curl tar gzip

if ! getent group "$KIWIX_GROUP" >/dev/null; then
  groupadd --system "$KIWIX_GROUP"
fi
if ! id "$KIWIX_USER" >/dev/null 2>&1; then
  useradd --system --gid "$KIWIX_GROUP" --home-dir /var/lib/kiwix --shell /usr/sbin/nologin "$KIWIX_USER"
fi

install -d -o root -g "$KIWIX_GROUP" -m 0750 "$KIWIX_ROOT" "$KIWIX_ZIM_DIR"
install -d -o "$KIWIX_USER" -g "$KIWIX_GROUP" -m 0750 /var/lib/kiwix /var/cache/kiwix
install -d -o root -g root -m 0755 "$KIWIX_SHARE_DIR"

curl -fL --retry 3 --retry-delay 2 -o "$TMP_DIR/kiwix-tools.tar.gz" "$KIWIX_TOOLS_URL"
sha256sum "$TMP_DIR/kiwix-tools.tar.gz" > "$KIWIX_SHARE_DIR/kiwix-tools.tar.gz.sha256"
mkdir -p "$TMP_DIR/src"
tar -xzf "$TMP_DIR/kiwix-tools.tar.gz" -C "$TMP_DIR/src"

for bin in kiwix-serve kiwix-manage kiwix-search; do
  found="$(find "$TMP_DIR/src" -type f -name "$bin" | head -n 1)"
  if [ -n "$found" ]; then
    install -o root -g root -m 0755 "$found" "/usr/local/bin/$bin"
  fi
done

if [ ! -x /usr/local/bin/kiwix-serve ]; then
  echo "kiwix-serve was not found in $KIWIX_TOOLS_URL" >&2
  exit 1
fi

/usr/local/bin/kiwix-serve --version > "$KIWIX_SHARE_DIR/kiwix-serve.version" 2>&1 || true

if [ ! -f "$KIWIX_LIBRARY" ]; then
  printf '<library version="20110515"></library>\n' > "$KIWIX_LIBRARY"
fi
chown root:"$KIWIX_GROUP" "$KIWIX_LIBRARY"
chmod 0640 "$KIWIX_LIBRARY"
chown root:"$KIWIX_GROUP" "$KIWIX_ROOT" "$KIWIX_ZIM_DIR"
chmod 0750 "$KIWIX_ROOT" "$KIWIX_ZIM_DIR"

cat > /etc/systemd/system/kiwix.service <<'EOF'
[Unit]
Description=Kiwix offline knowledge archive (kiwix-serve)
Documentation=https://github.com/kiwix/kiwix-tools
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=kiwix
Group=kiwix
ExecStart=/usr/local/bin/kiwix-serve --port=8080 --library /srv/kiwix/library.xml --threads=2 --ipConnectionLimit=20
Restart=on-failure
RestartSec=5s

StateDirectory=kiwix
CacheDirectory=kiwix
WorkingDirectory=/var/lib/kiwix

NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
LockPersonality=true
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
ReadOnlyPaths=/srv/kiwix
ReadWritePaths=/var/lib/kiwix /var/cache/kiwix

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable kiwix.service
systemctl restart kiwix.service

# Give the daemon a short window to bind before declaring success.
for i in 1 2 3 4 5 6 7 8 9 10; do
  if curl -fsS http://127.0.0.1:8080/ >/dev/null 2>&1; then
    echo "kiwix-serve is responding on http://127.0.0.1:8080/"
    exit 0
  fi
  sleep 1
done

echo "kiwix-serve did not respond on http://127.0.0.1:8080/" >&2
systemctl status kiwix.service --no-pager >&2 || true
exit 1
