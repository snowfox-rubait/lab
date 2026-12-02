# ==============================================================================
# Declarative Proxmox LXC Definition: LXC 255 (downloader-bot)
# Zone: vmbr6 (Management Bots, OpenWrt zone `bots`, wired 2026-12-02)
# IP: 10.60.60.10 / GW: 10.60.60.1 (OpenWrt VM 100, eth6)
# Project 16: Telegram Media & Content Downloader Bot
#
# Notes:
#  - UNPRIVILEGED. Docker (gluetun + torrent aria2) runs inside it, so
#    nesting + keyctl are needed.
#  - NOT managed here (keyctl is root@pam-only; provider ~> 0.60 has no
#    device_passthrough). Applied once on the Proxmox host after creation:
#        pct set 255 --features nesting=1,keyctl=1
#        pct set 255 --dev0 /dev/net/tun,mode=0666
#  - Downloads live on a separate 16G volume mounted at /srv/downloads, excluded
#    from vzdump (backup = false). Swap it for the future HDD bind mount later.
# ==============================================================================

resource "proxmox_virtual_environment_container" "downloader_bot" {
  node_name     = var.node_name
  vm_id         = 255
  description   = "Telegram Downloader Bot (Project 16) - gluetun + aria2 + yt-dlp - Terraform Managed"
  unprivileged  = true
  started       = true
  start_on_boot = true

  # boot order after router, DB and DNS (set on host with pct set 255 --startup order=7,up=0)
  startup {
    order    = 7
    up_delay = 0
  }

  initialization {
    hostname = "downloader-bot"

    dns {
      servers = ["192.168.1.135", "1.1.1.3"]
    }

    ip_config {
      ipv4 {
        address = "10.60.60.10/24"
        gateway = "10.60.60.1"
      }
    }

    user_account {
      keys = [trimspace(var.ssh_public_keys)]
    }
  }

  cpu {
    cores = 2
  }

  memory {
    dedicated = 1536
    swap      = 512
  }

  disk {
    datastore_id = "local-lvm"
    size         = 8
  }

  mount_point {
    volume = "local-lvm"
    size   = "16G"
    path   = "/srv/downloads"
    backup = false
  }

  network_interface {
    name    = "eth0"
    bridge  = "vmbr6"
    enabled = true
  }

  operating_system {
    template_file_id = var.debian_template
    type             = "debian"
  }

  # keyctl (needed by Docker) can only be set by root@pam, not by the Terraform
  # credential. It is applied once on the host (see header) and `features` is
  # ignored below so Terraform does not try to revert it.
  features {
    nesting = true
  }

  lifecycle {
    prevent_destroy = true
    ignore_changes = [
      features,
      operating_system[0].template_file_id,
      initialization[0].user_account,
      unprivileged,
    ]
  }
}
