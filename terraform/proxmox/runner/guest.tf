# One independent directory per approved dashboard VMID. Never load the HCP root.
terraform {
  backend "local" {}
}

variable "guest" {
  type = object({
    kind    = string
    id      = number
    name    = string
    address = string
    gateway = string
    dns     = list(string)
    bridge  = string
    vlan    = number
    node    = string
    storage = string
    media   = string
    cores   = number
    memory  = number
    disk    = number
    key     = string
  })
  validation {
    condition = (
      can(regex("^nc-[a-z][a-z0-9-]{0,36}[a-z0-9]$", var.guest.name)) &&
      contains(["vm", "lxc"], var.guest.kind) &&
      var.guest.id >= 100 && can(cidrnetmask(var.guest.address)) &&
      var.guest.cores >= 1 && var.guest.cores <= 4 &&
      contains([2048, 4096, 8192], var.guest.memory) &&
      var.guest.disk >= (var.guest.kind == "vm" ? 24 : 8) && var.guest.disk <= 64 &&
      (var.guest.kind == "vm" || startswith(var.guest.key, "ssh-ed25519 "))
    )
    error_message = "Invalid dashboard guest settings."
  }
}

resource "proxmox_virtual_environment_container" "guest" {
  count         = var.guest.kind == "lxc" ? 1 : 0
  vm_id         = var.guest.id
  node_name     = var.guest.node
  unprivileged  = true
  started       = true
  start_on_boot = true
  tags          = ["terraform", "nash-cloud"]
  cpu {
    cores = var.guest.cores
    limit = var.guest.cores
  }
  memory {
    dedicated = var.guest.memory
    swap      = 0
  }
  disk {
    datastore_id = var.guest.storage
    size         = var.guest.disk
    replicate    = false
  }
  operating_system {
    template_file_id = var.guest.media
    type             = "debian"
  }
  network_interface {
    name    = "eth0"
    bridge  = var.guest.bridge
    vlan_id = var.guest.vlan
  }
  initialization {
    hostname = var.guest.name
    dns {
      servers = var.guest.dns
    }
    ip_config {
      ipv4 {
        address = var.guest.address
        gateway = var.guest.gateway
      }
    }
    user_account {
      keys = [var.guest.key]
    }
  }
  lifecycle {
    prevent_destroy = true
    ignore_changes  = [tags, started]
  }
}

resource "proxmox_virtual_environment_vm" "guest" {
  count         = var.guest.kind == "vm" ? 1 : 0
  vm_id         = var.guest.id
  name          = var.guest.name
  node_name     = var.guest.node
  started       = true
  on_boot       = true
  tags          = ["terraform", "nash-cloud"]
  bios          = "ovmf"
  machine       = "q35"
  scsi_hardware = "virtio-scsi-single"
  boot_order    = ["scsi0", "ide2"]
  cpu {
    cores = var.guest.cores
    limit = var.guest.cores
    type  = "x86-64-v2-AES"
  }
  memory {
    dedicated = var.guest.memory
    floating  = 0
  }
  efi_disk {
    datastore_id      = var.guest.storage
    file_format       = "raw"
    type              = "4m"
    pre_enrolled_keys = true
  }
  disk {
    interface    = "scsi0"
    datastore_id = var.guest.storage
    size         = var.guest.disk
    replicate    = false
    backup       = true
  }
  cdrom {
    interface = "ide2"
    file_id   = var.guest.media
  }
  network_device {
    bridge  = var.guest.bridge
    vlan_id = var.guest.vlan
    model   = "virtio"
  }
  operating_system {
    type = "l26"
  }
  lifecycle {
    prevent_destroy = true
    ignore_changes  = [tags, started]
  }
}
