variable "mc_router" {
  description = "Local mc-router deployment. Null leaves the router guest out of the plan."
  type = object({
    vm_id             = number
    runtime_tags      = optional(list(string), ["minecraft", "terraform"])
    runtime_on_boot   = optional(bool)
    runtime_memory_mb = optional(number, 512)
    runtime_disk_gb   = optional(number, 4)
    node_name         = string
    datastore_id      = string
    template_file_id  = string
    ipv4_address      = string
    gateway           = string
    ssh_source        = string
    ssh_public_key    = string
    started           = optional(bool, false)
    arvoris_egress    = optional(set(string), [])
    apt_proxy_ipv4    = optional(string)
    routes            = map(string)
  })
  default = null

  validation {
    condition = var.mc_router == null ? true : (
      var.mc_router.runtime_memory_mb >= 128 && var.mc_router.runtime_memory_mb <= 524288 &&
      var.mc_router.runtime_memory_mb % 128 == 0 &&
      var.mc_router.runtime_disk_gb >= 4 && var.mc_router.runtime_disk_gb <= 16384 &&
      floor(var.mc_router.runtime_disk_gb) == var.mc_router.runtime_disk_gb
    )
    error_message = "Use whole 128 MiB memory increments and a disk of at least 4 GiB."
  }

  validation {
    condition = var.mc_router == null ? true : (
      can(cidrnetmask(var.mc_router.ipv4_address)) &&
      can(cidrnetmask("${var.mc_router.gateway}/32")) &&
      try(cidrnetmask(var.mc_router.ssh_source) == "255.255.255.255", false) &&
      alltrue([for source in var.mc_router.arvoris_egress : try(cidrnetmask(source) != "0.0.0.0", false)]) &&
      (var.mc_router.apt_proxy_ipv4 == null ? true : try(cidrhost("${var.mc_router.apt_proxy_ipv4}/32", 0) == var.mc_router.apt_proxy_ipv4, false)) &&
      length(var.mc_router.routes) > 0 &&
      length(distinct(values(var.mc_router.routes))) == length(var.mc_router.routes) &&
      alltrue([for name, ip in var.mc_router.routes : (
        can(regex("^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$", name)) &&
        can(cidrnetmask("${ip}/32")) &&
        try(cidrhost("${ip}/32", 0) == ip, false) && ip != split("/", var.mc_router.ipv4_address)[0]
      )])
    )
    error_message = "Use IPv4 guest and APT proxy settings, a single SSH source, specific Arvoris IPv4 CIDRs, and DNS names mapped to distinct guest addresses other than mc-router itself."
  }
}

resource "proxmox_virtual_environment_container" "mc_router" {
  count = var.mc_router == null ? 0 : 1

  node_name     = var.mc_router.node_name
  vm_id         = var.mc_router.vm_id
  description   = "Minecraft Java hostname router."
  unprivileged  = true
  started       = var.mc_router.started
  start_on_boot = coalesce(var.mc_router.runtime_on_boot, var.mc_router.started)
  tags          = var.mc_router.runtime_tags

  cpu {
    cores = 1
    limit = 1
  }

  memory {
    dedicated = var.mc_router.runtime_memory_mb
    swap      = 0
  }

  disk {
    datastore_id = var.mc_router.datastore_id
    size         = var.mc_router.runtime_disk_gb
    replicate    = false
  }

  operating_system {
    template_file_id = var.mc_router.template_file_id
    type             = "debian"
  }

  initialization {
    hostname = "mc-router"

    ip_config {
      ipv4 {
        address = var.mc_router.ipv4_address
        gateway = var.mc_router.gateway
      }
    }

    user_account {
      keys = [var.mc_router.ssh_public_key]
    }
  }

  network_interface {
    name     = "eth0"
    bridge   = "vmbr0"
    vlan_id  = 40
    firewall = true
  }

  lifecycle {
    prevent_destroy = true
    ignore_changes  = [tags]
  }
}

resource "proxmox_virtual_environment_firewall_options" "mc_router" {
  count = length(proxmox_virtual_environment_container.mc_router)

  node_name     = proxmox_virtual_environment_container.mc_router[count.index].node_name
  container_id  = proxmox_virtual_environment_container.mc_router[count.index].vm_id
  enabled       = true
  input_policy  = "DROP"
  output_policy = "DROP"
  dhcp          = false
  ndp           = false
  radv          = false
  ipfilter      = true
  macfilter     = true

  lifecycle {
    prevent_destroy = true
  }
}

resource "proxmox_virtual_environment_firewall_rules" "mc_router" {
  count = length(proxmox_virtual_environment_container.mc_router)

  node_name    = proxmox_virtual_environment_container.mc_router[count.index].node_name
  container_id = proxmox_virtual_environment_container.mc_router[count.index].vm_id

  rule {
    type    = "in"
    action  = "ACCEPT"
    enabled = true
    proto   = "tcp"
    source  = var.mc_router.ssh_source
    dport   = "22"
    comment = "Ansible controller"
  }

  dynamic "rule" {
    for_each = sort(tolist(var.mc_router.arvoris_egress))
    content {
      type    = "in"
      action  = "ACCEPT"
      enabled = true
      proto   = "tcp"
      source  = rule.value
      dport   = "25565"
      comment = "Arvoris origin traffic"
    }
  }

  dynamic "rule" {
    for_each = var.mc_router.routes
    content {
      type    = "out"
      action  = "ACCEPT"
      enabled = true
      proto   = "tcp"
      dest    = "${rule.value}/32"
      dport   = "25565"
      comment = rule.key
    }
  }

  dynamic "rule" {
    for_each = var.mc_router.apt_proxy_ipv4 == null ? [] : [var.mc_router.apt_proxy_ipv4]
    content {
      type    = "out"
      action  = "ACCEPT"
      enabled = true
      proto   = "tcp"
      dest    = "${rule.value}/32"
      dport   = "3143"
      comment = "Debian-only APT proxy"
    }
  }

  lifecycle {
    prevent_destroy = true
  }
}
