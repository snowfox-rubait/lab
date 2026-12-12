#!/usr/bin/env bash
# Project 16 - system provisioning for LXC 255 (downloader-bot). Idempotent.
# Run as root inside the container:  bash provision.sh
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

echo "[1/6] IPv4-only (the bots zone has no IPv6 route; Pi-hole still returns AAAA records)"
cat > /etc/sysctl.d/99-noipv6.conf <<'EOF'
net.ipv6.conf.all.disable_ipv6 = 1
net.ipv6.conf.default.disable_ipv6 = 1
EOF
sysctl -p /etc/sysctl.d/99-noipv6.conf >/dev/null 2>&1 || true
grep -q '::ffff:0:0/96' /etc/gai.conf || echo 'precedence ::ffff:0:0/96  100' >> /etc/gai.conf
echo 'Acquire::ForceIPv4 "true";' > /etc/apt/apt.conf.d/99force-ipv4

echo "[2/6] packages"
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
  ca-certificates curl rsync openssh-client sqlite3 aria2 ffmpeg atomicparsley rtmpdump megatools util-linux procps file \
  python3 python3-venv python3-pip git \
  docker.io docker-cli docker-compose

echo "[3/6] unprivileged service user dl (uid/gid 1000)"
getent group dl >/dev/null || groupadd -g 1000 dl
id dl >/dev/null 2>&1 || useradd -m -d /home/dl -s /bin/bash -u 1000 -g 1000 dl
install -d -m 700 -o dl -g dl /home/dl/.ssh
if [ -f /root/.ssh/authorized_keys ]; then
  install -m 600 -o dl -g dl /root/.ssh/authorized_keys /home/dl/.ssh/authorized_keys
fi

echo "[4/6] directories"
install -d -m 755 /opt/dlbot
install -d -m 750 -o root -g dl /etc/dlbot /etc/dlbot/profiles
install -d -m 750 -o dl -g dl /var/lib/dlbot /var/log/dlbot /var/backups/dlbot /srv/downloads
install -d -m 750 -o dl -g dl /srv/downloads/.quarantine

echo "[5/6] docker daemon (small logs, no-new-privileges)"
install -d /etc/docker
cat > /etc/docker/daemon.json <<'EOF'
{
  "log-driver": "local",
  "log-opts": { "max-size": "10m", "max-file": "3" },
  "no-new-privileges": true
}
EOF
systemctl enable --now docker >/dev/null 2>&1 || true
systemctl restart docker || true

echo "[6/6] versions"
python3 --version; aria2c --version | head -1; ffmpeg -version | head -1
docker --version; docker-compose version 2>/dev/null | head -1 || true
echo "provision OK"
