# ==============================================================================
# Declarative Proxmox LXC Definition: LXC 270 (kiwix)
# Zone: vmbr1 (Safe Internal)
# IP: 10.10.10.27 / FQDN: kiwix.lab (kiwix.snowfox.live)
# ==============================================================================

resource "proxmox_virtual_environment_container" "kiwix" {
  node_name     = var.node_name
  vm_id         = 270
  description   = "Kiwix Offline Knowledge Archive (Project 17) - Native kiwix-serve in LXC - Terraform Managed"
  unprivileged  = true
  started       = true
  start_on_boot = true

  startup {
    order = 6
  }

  initialization {
    hostname = "kiwix"

    dns {
      servers = ["192.168.1.135", "1.1.1.1"]
    }

    ip_config {
      ipv4 {
        address = "10.10.10.27/24"
        gateway = "10.10.10.1"
      }
    }

    user_account {
      keys = [trimspace(var.ssh_public_keys)]
    }
  }

  cpu {
    cores = 1
  }

  memory {
    dedicated = 512
    swap      = 512
  }

  disk {
    datastore_id = "local-lvm"
    size         = 17 # grown from 12 on 2026-12-12 for iFixit ZIM import (pct resize 270 rootfs +5G)
  }

  network_interface {
    name    = "eth0"
    bridge  = "vmbr1"
    enabled = true
  }

  operating_system {
    template_file_id = var.debian_template
    type             = "debian"
  }

  features {
    nesting = true
  }

  lifecycle {
    prevent_destroy = true
    ignore_changes = [
      operating_system[0].template_file_id,
      initialization[0].user_account,
      unprivileged,
    ]
  }
}

