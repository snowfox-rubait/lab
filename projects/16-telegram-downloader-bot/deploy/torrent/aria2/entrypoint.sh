#!/bin/sh
# Render the config from the environment so the RPC secret never appears in `ps` or `docker inspect` args.
set -eu
: "${RPC_SECRET:?RPC_SECRET is required}"
touch /session/aria2.session
umask 077
cat > /tmp/aria2.conf <<EOF
enable-rpc=true
rpc-listen-port=6801
rpc-listen-all=true
rpc-secret=${RPC_SECRET}
dir=/srv/downloads
input-file=/session/aria2.session
save-session=/session/aria2.session
save-session-interval=30
continue=true
file-allocation=none
disable-ipv6=true
console-log-level=warn
enable-dht=true
enable-dht6=false
bt-enable-lpd=false
enable-peer-exchange=true
follow-torrent=true
seed-ratio=1.0
seed-time=30
bt-stop-timeout=1200
max-overall-upload-limit=1M
bt-max-peers=60
EOF
exec aria2c --conf-path=/tmp/aria2.conf
