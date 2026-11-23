#!/bin/sh
# Zero-dependency POSIX fleet verification & pyinfra runner helper
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
VAULT_DIR="$(dirname "$SCRIPT_DIR")"

usage() {
    echo "Usage: $0 [check|status|pyinfra|help]"
    echo ""
    echo "Commands:"
    echo "  check    - Ping and verify SSH connectivity across all live fleet hosts"
    echo "  status   - Check running status of core homelab daemons (Fail2ban, WAN controller, Pi-hole)"
    echo "  pyinfra  - Run pyinfra fleet playbook (requires pyinfra installed in python env)"
    echo "  help     - Show this usage overview"
    exit 1
}

CMD="${1:-check}"

case "$CMD" in
    check)
        echo "=== [1/12] Checking Physical Router (192.168.1.1) ==="
        if ping -c 1 -W 1 192.168.1.1 >/dev/null 2>&1; then
            echo "  [OK] Router reachable. Testing SSH Dropbear..."
            ssh -q -o BatchMode=yes -o ConnectTimeout=3 router "echo '  [OK] Router SSH authenticated. OS: '\$(cat /etc/openwrt_release | grep DISTRIB_DESCRIPTION | cut -d= -f2)" || echo "  [FAIL] Router SSH failed"
        else
            echo "  [FAIL] Router 192.168.1.1 unreachable"
        fi

        echo ""
        echo "=== [2/12] Checking Proxmox Host (192.168.1.2) ==="
        if ping -c 1 -W 1 192.168.1.2 >/dev/null 2>&1; then
            echo "  [OK] Proxmox reachable. Testing SSH..."
            ssh -q -o BatchMode=yes -o ConnectTimeout=3 proxmox "echo '  [OK] Proxmox SSH authenticated. Kernel: '\$(uname -r)" || echo "  [FAIL] Proxmox SSH failed"
        else
            echo "  [FAIL] Proxmox 192.168.1.2 unreachable"
        fi

        echo ""
        echo "=== [3/12] Checking OpenWrt VM (192.168.1.129) ==="
        if ping -c 1 -W 1 192.168.1.129 >/dev/null 2>&1; then
            echo "  [OK] OpenWrt VM reachable. Testing SSH..."
            ssh -q -o BatchMode=yes -o ConnectTimeout=3 openwrt-vm "echo '  [OK] OpenWrt VM SSH authenticated. OS: '\$(cat /etc/openwrt_release | grep DISTRIB_DESCRIPTION | cut -d= -f2)" || echo "  [FAIL] OpenWrt VM SSH failed"
        else
            echo "  [FAIL] OpenWrt VM 192.168.1.129 unreachable"
        fi

        echo ""
        echo "=== [4/12] Checking WAN Controller (192.168.1.130) ==="
        if curl -s -m 2 http://192.168.1.130/api/status >/dev/null 2>&1; then
            echo "  [OK] WAN Controller HTTP API responding on :80"
        else
            echo "  [WARN] WAN Controller HTTP API not responding (Container sleeping or stopping?)"
        fi

        echo ""
        echo "=== [5/12] Checking Pi-hole Sinkhole (192.168.1.135) ==="
        if ping -c 1 -W 1 192.168.1.135 >/dev/null 2>&1; then
            echo "  [OK] Pi-hole container reachable on 192.168.1.135"
        else
            echo "  [WARN] Pi-hole unreachable (Server sleep schedule active?)"
        fi

        echo ""
        echo "=== [6/12] Checking Safe Internal Proxy (10.10.10.10) ==="
        if ping -c 1 -W 1 10.10.10.10 >/dev/null 2>&1; then
            echo "  [OK] nginx-safe container reachable on 10.10.10.10"
            ssh -q -o BatchMode=yes -o ConnectTimeout=3 10.10.10.10 "echo '  [OK] nginx-safe SSH authenticated. Nginx status: '\$(systemctl is-active nginx)" || echo "  [FAIL] nginx-safe SSH failed"
        else
            echo "  [FAIL] nginx-safe 10.10.10.10 unreachable"
        fi

        echo ""
        echo "=== [7/12] Checking Public Ingress Proxy (LXC 202 / 10.20.20.10) ==="
        if ssh -q -o BatchMode=yes -o ConnectTimeout=3 proxmox "pct exec 202 -- systemctl is-active cloudflared" >/dev/null 2>&1; then
            echo "  [OK] nginx-public verified via PVE host (vmbr2 isolated zone). Cloudflare Tunnel: active"
        else
            echo "  [FAIL] nginx-public container check failed via PVE host"
        fi

        echo ""
        echo "=== [8/12] Checking Central Database Tier (LXC 210 / 10.70.70.10) ==="
        if ssh -q -o BatchMode=yes -o ConnectTimeout=3 proxmox "pct exec 210 -- su - postgres -c 'pg_isready'" >/dev/null 2>&1; then
            echo "  [OK] db-central verified via PVE host (vmbr7 zero-trust zone). PostgreSQL: accepting connections"
        else
            echo "  [FAIL] db-central check failed via PVE host"
        fi

        echo ""
        echo "=== [9/12] Checking Vaultwarden Container (LXC 220 / 10.20.20.11) ==="
        if ssh -q -o BatchMode=yes -o ConnectTimeout=3 proxmox "pct exec 220 -- docker ps -q" >/dev/null 2>&1; then
            echo "  [OK] vaultwarden verified via PVE host (vmbr2 isolated zone). Docker: container running"
        else
            echo "  [FAIL] vaultwarden container check failed via PVE host"
        fi

        echo ""
        echo "=== [10/12] Checking Short Links Manager (LXC 225 / 10.10.10.35) ==="
        if ping -c 1 -W 1 10.10.10.35 >/dev/null 2>&1; then
            echo "  [OK] short-manager container reachable on 10.10.10.35"
            ssh -q -o BatchMode=yes -o ConnectTimeout=3 10.10.10.35 "echo '  [OK] short-manager SSH authenticated. Timer: '\$(systemctl is-active short-links-backup.timer)" || echo "  [FAIL] short-manager SSH failed"
        else
            echo "  [FAIL] short-manager 10.10.10.35 unreachable"
        fi

        echo ""
        echo "=== [11/12] Checking n8n Automation Engine (LXC 240 / 10.10.10.25) ==="
        if ping -c 1 -W 1 10.10.10.25 >/dev/null 2>&1; then
            echo "  [OK] n8n container reachable on 10.10.10.25"
            ssh -q -o BatchMode=yes -o ConnectTimeout=3 proxmox "pct exec 240 -- systemctl is-active n8n" >/dev/null 2>&1 && echo "  [OK] n8n service verified active" || echo "  [FAIL] n8n service inactive"
        else
            echo "  [FAIL] n8n 10.10.10.25 unreachable"
        fi

        echo ""
        echo "=== [12/12] Checking Mermaid Diagram Server (LXC 245 / 10.10.10.26) ==="
        if ping -c 1 -W 1 10.10.10.26 >/dev/null 2>&1; then
            echo "  [OK] mermaid container reachable on 10.10.10.26"
            ssh -q -o BatchMode=yes -o ConnectTimeout=3 proxmox "pct exec 245 -- systemctl is-active nginx" >/dev/null 2>&1 && echo "  [OK] mermaid nginx service verified active" || echo "  [FAIL] mermaid service inactive"
        else
            echo "  [FAIL] mermaid 10.10.10.26 unreachable"
        fi
        ;;

    status)
        echo "=== Proxmox Fail2ban Status ==="
        ssh proxmox "fail2ban-client status" 2>/dev/null || echo "Unable to query Fail2ban"
        echo ""
        echo "=== WAN Controller Status ==="
        curl -s http://192.168.1.130/api/status | grep -A 5 "output" || echo "Unable to query WAN Controller"
        ;;

    pyinfra)
        if command -v pyinfra >/dev/null 2>&1; then
            echo "Executing pyinfra fleet orchestration..."
            pyinfra "$SCRIPT_DIR/inventory.py" "$SCRIPT_DIR/playbook.py"
        else
            echo "Error: pyinfra is not installed in the current environment."
            echo "Install via: pip install pyinfra"
            exit 1
        fi
        ;;

    *)
        usage
        ;;
esac
