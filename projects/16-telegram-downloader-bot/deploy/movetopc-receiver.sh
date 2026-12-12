#!/usr/bin/env bash
# Restricted SSH receiver for /movetopc. Install on the owner's PC as
# ~/.local/bin/movetopc-receiver (0755) and bind it to the downloader bot's
# dedicated key in ~/.ssh/authorized_keys, e.g.:
#
#   from="127.0.0.1",restrict,command="/home/test/.local/bin/movetopc-receiver" ssh-ed25519 AAAA... dlbot-movetopc
#
# Source is 127.0.0.1 because the PC reverse-tunnels its sshd into the LXC
# (Wi-Fi AP isolation blocks direct bots->PC LAN SSH). The key can do exactly three things, all confined to $TARGET:
#   movetopc-df                 -> print available bytes on the target filesystem
#   movetopc-manifest <dirname> -> print "sha256 size relpath" lines for that folder
#   rsync --server ...          -> rrsync write-only into $TARGET
# Everything else is refused. There is no shell.
set -eu

TARGET="${MOVETOPC_TARGET:-$HOME/Downloads/downloaderBot}"
mkdir -p "$TARGET"

cmd="${SSH_ORIGINAL_COMMAND:-}"

case "$cmd" in
  movetopc-df)
    df -B1 --output=avail "$TARGET" | tail -n 1 | tr -d ' '
    ;;
  movetopc-manifest\ *)
    dirname="${cmd#movetopc-manifest }"
    case "$dirname" in
      *[!A-Za-z0-9._-]*|.*|*..*|"")
        echo "bad dirname" >&2
        exit 1
        ;;
    esac
    dir="$TARGET/$dirname"
    if [ ! -d "$dir" ]; then
      exit 0
    fi
    if [ -L "$dir" ]; then
      echo "symlink refused" >&2
      exit 1
    fi
    cd "$dir"
    # Refuse symlinks/non-regular files rather than hashing through them.
    if find . -type l -print -quit | grep -q .; then
      echo "symlink in target refused" >&2
      exit 1
    fi
    find . -type f -print0 | sort -z | while IFS= read -r -d '' file; do
      rel="${file#./}"
      size="$(stat -c %s -- "$file")"
      hash="$(sha256sum -- "$file" | cut -d' ' -f1)"
      printf '%s %s %s\n' "$hash" "$size" "$rel"
    done
    ;;
  rsync\ --server\ *)
    exec rrsync -wo "$TARGET"
    ;;
  *)
    echo "movetopc receiver: command refused" >&2
    exit 1
    ;;
esac
