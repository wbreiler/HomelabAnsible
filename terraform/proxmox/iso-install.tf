variable "iso_installations" {
  description = "New, automatically installed server VMs. Source filenames must exist in the pinned ISO library."
  type = map(object({
    vm_id               = number
    node_name           = string
    runtime_node_name   = optional(string)
    runtime_migrate     = optional(bool, true)
    runtime_boot_order  = optional(list(string))
    runtime_tags        = optional(list(string), ["terraform", "iso-install"])
    runtime_on_boot     = optional(bool)
    runtime_disk_gb     = optional(number)
    runtime_cpu_type    = optional(string, "x86-64-v2-AES")
    datastore_id        = string
    os                  = string
    boot_method         = optional(string, "iso")
    firmware            = optional(string, "bios")
    secure_boot         = optional(bool, false)
    iso_filename        = string
    bridge              = string
    vlan_id             = number
    ipv4_address        = string
    gateway             = string
    dns_servers         = list(string)
    ssh_public_key_file = string
    username            = optional(string, "ansible")
    cores               = optional(number, 2)
    memory_mb           = optional(number, 2048)
    disk_gb             = optional(number, 24)
    cache_disk_gb       = optional(number)
    on_boot             = optional(bool, true)
    backup              = optional(bool, true)
  }))
  default = {}

  validation {
    condition = alltrue([for vm in values(var.iso_installations) :
      vm.runtime_boot_order == null ? true : try(
        sort(vm.runtime_boot_order) == sort(["scsi0", vm.boot_method == "pxe" ? "net0" : "ide2"]), false
      )
    ])
    error_message = "Runtime boot order must preserve scsi0 and the original PXE (net0) or ISO (ide2) device exactly once."
  }

  validation {
    condition = alltrue([for name, vm in var.iso_installations :
      can(regex("^[a-z][a-z0-9-]{0,61}[a-z0-9]$", name)) &&
      contains(["debian", "ubuntu", "fedora"], vm.os) &&
      contains(["bios", "uefi"], vm.firmware) &&
      contains(["host", "x86-64-v2-AES"], vm.runtime_cpu_type) &&
      contains(["iso", "pxe"], vm.boot_method) &&
      (vm.boot_method != "pxe" || (vm.firmware == "uefi" && var.pxe_server != null)) &&
      (vm.boot_method != "pxe" || vm.os != "ubuntu" || vm.memory_mb >= 8192) &&
      (!vm.secure_boot || vm.firmware == "uefi") &&
      can(cidrnetmask(vm.ipv4_address)) &&
      can(regex("^[a-z_][a-z0-9_-]{0,31}$", vm.username)) && vm.username != "root" &&
      can(regex("^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521)) [A-Za-z0-9+/]+=*( [^\\r\\n]*)?$", trimspace(file(pathexpand(vm.ssh_public_key_file))))) &&
      vm.vlan_id >= 0 && vm.vlan_id <= 4094 &&
      (vm.cache_disk_gb == null ? true : vm.os == "debian" && vm.cache_disk_gb >= 1 && floor(vm.cache_disk_gb) == vm.cache_disk_gb) &&
      (vm.runtime_disk_gb == null ? true : (
        vm.runtime_disk_gb >= vm.disk_gb && vm.runtime_disk_gb <= 16384 && floor(vm.runtime_disk_gb) == vm.runtime_disk_gb
      )) &&
      vm.vm_id >= 100 && vm.cores >= 1 && vm.memory_mb >= 2048 && vm.disk_gb >= 24 &&
      try(contains(var.iso_library.nodes, vm.node_name), false) &&
      (vm.runtime_node_name == null ? true : vm.boot_method == "pxe" && contains(var.iso_library.nodes, vm.runtime_node_name)) &&
      can(var.iso_library.files[vm.iso_filename])
    ])
    error_message = "Use valid hostnames, a non-root user, a public SSH key file, IPv4 CIDRs, supported OS families, bios/uefi firmware (UEFI required for Secure Boot), bounded server resources, and a node/image in the pinned ISO library. An optional cache disk requires Debian and a positive whole size in GiB."
  }

  validation {
    condition = (
      length(distinct([for vm in var.iso_installations : vm.vm_id])) == length(var.iso_installations) &&
      length(distinct([for vm in var.iso_installations : split("/", vm.ipv4_address)[0]])) == length(var.iso_installations)
    )
    error_message = "Installation VMs must have distinct VMIDs and IP addresses."
  }
}

resource "terraform_data" "install_identity" {
  for_each         = var.iso_installations
  input            = { vm_id = each.value.vm_id, node_name = each.value.node_name, firmware = each.value.firmware, secure_boot = each.value.secure_boot }
  triggers_replace = [each.value.vm_id, each.value.node_name, each.value.firmware, each.value.secure_boot]
}

locals {
  install_specs = {
    # Runtime settings and cache hardware must not re-arm a verified installation.
    for name, vm in var.iso_installations : name => merge({
      for key, value in vm : key => value if key != "cache_disk_gb" && !startswith(key, "runtime_")
      }, {
      name          = name
      uuid          = terraform_data.install_identity[name].id
      public_key    = trimspace(file(pathexpand(vm.ssh_public_key_file)))
      source_url    = "${try(trimsuffix(var.iso_library.base_url, "/"), "")}/${vm.iso_filename}"
      source_sha256 = try(var.iso_library.files[vm.iso_filename], "")
      output_iso    = "${abspath(path.module)}/artifacts/iso-install/${terraform_data.install_identity[name].id}/autoinstall.iso"
    })
  }
  install_media_specs = {
    for name, spec in local.install_specs : name => {
      for key, value in spec : key => value if contains([
        "name", "os", "uuid", "username", "public_key", "ipv4_address", "gateway", "dns_servers",
        "source_url", "source_sha256", "iso_filename", "output_iso",
      ], key)
    } if spec.boot_method == "iso"
  }
}

resource "terraform_data" "install_media" {
  for_each = local.install_media_specs
  input    = each.value
  # Existing boot media is immutable. Builder updates apply to newly declared VMs.
  triggers_replace = [each.value]

  # Local file locations change across controllers. Preserve content and identity triggers.
  lifecycle {
    ignore_changes = [
      input.output_iso,
      triggers_replace[0].output_iso,
    ]
  }

  provisioner "local-exec" {
    interpreter = ["python3", "${path.module}/scripts/iso_install.py"]
    command     = "build"
    environment = {
      ISO_INSTALL_SPEC = jsonencode(self.input)
    }
  }
}

resource "proxmox_virtual_environment_file" "install_media" {
  for_each     = { for name, spec in local.install_specs : name => spec if spec.boot_method == "iso" }
  content_type = "iso"
  datastore_id = var.iso_library.datastore_id
  node_name    = each.value.node_name
  overwrite    = false

  source_file {
    path      = terraform_data.install_media[each.key].output.output_iso
    file_name = "tf-install-${each.value.os}-${each.value.uuid}.iso"
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "proxmox_virtual_environment_vm" "iso_installation" {
  for_each            = local.install_specs
  name                = each.key
  node_name           = coalesce(var.iso_installations[each.key].runtime_node_name, each.value.node_name)
  migrate             = var.iso_installations[each.key].runtime_node_name != null && var.iso_installations[each.key].runtime_migrate
  vm_id               = each.value.vm_id
  bios                = each.value.firmware == "uefi" ? "ovmf" : "seabios"
  machine             = each.value.firmware == "uefi" ? "q35" : "pc"
  description         = "Automatic ${each.value.os} ${upper(each.value.boot_method)} installation. Provisioning owned by Terraform."
  started             = true
  on_boot             = coalesce(var.iso_installations[each.key].runtime_on_boot, each.value.on_boot)
  boot_order          = coalesce(var.iso_installations[each.key].runtime_boot_order, ["scsi0", each.value.boot_method == "pxe" ? "net0" : "ide2"])
  scsi_hardware       = "virtio-scsi-single"
  stop_on_destroy     = true
  reboot_after_update = false
  tags                = var.iso_installations[each.key].runtime_tags

  cpu {
    cores = each.value.cores
    limit = each.value.cores
    type  = var.iso_installations[each.key].runtime_cpu_type
  }
  memory {
    dedicated = each.value.memory_mb
    floating  = each.value.memory_mb
  }
  dynamic "efi_disk" {
    for_each = each.value.firmware == "uefi" ? [true] : []
    content {
      datastore_id      = each.value.datastore_id
      file_format       = "raw"
      type              = "4m"
      pre_enrolled_keys = each.value.secure_boot
    }
  }
  disk {
    datastore_id = each.value.datastore_id
    interface    = "scsi0"
    size         = coalesce(var.iso_installations[each.key].runtime_disk_gb, each.value.disk_gb)
    backup       = each.value.backup
    replicate    = false
    discard      = "on"
  }
  dynamic "disk" {
    for_each = var.iso_installations[each.key].cache_disk_gb[*]
    content {
      datastore_id = each.value.datastore_id
      interface    = "scsi1"
      serial       = "lancache-data"
      size         = disk.value
      backup       = false
      replicate    = false
      iothread     = true
      discard      = "on"
      ssd          = true
    }
  }
  dynamic "cdrom" {
    for_each = each.value.boot_method == "iso" ? [true] : []
    content {
      file_id   = proxmox_virtual_environment_file.install_media[each.key].id
      interface = "ide2"
    }
  }
  network_device {
    bridge  = each.value.bridge
    vlan_id = each.value.vlan_id == 0 ? null : each.value.vlan_id
    model   = "virtio"
  }
  operating_system {
    type = "l26"
  }
  smbios {
    uuid = each.value.uuid
  }
  serial_device {}
  dynamic "rng" {
    for_each = each.value.boot_method == "pxe" ? [true] : []
    content {
      # OVMF network drivers need entropy before the guest OS starts.
      source = "/dev/urandom"
    }
  }
  agent {
    enabled = true
    wait_for_ip {
      disabled = true
    }
  }
  depends_on = [terraform_data.pxe_media]
  lifecycle {
    prevent_destroy      = true
    ignore_changes       = [tags]
    replace_triggered_by = [terraform_data.install_identity[each.key]]
  }
}

resource "terraform_data" "installation_ready" {
  for_each         = local.install_specs
  input            = jsondecode(each.value.boot_method == "pxe" ? jsonencode(merge(each.value, { pxe_server = var.pxe_server })) : jsonencode({ for k, v in each.value : k => v if k != "boot_method" }))
  triggers_replace = [proxmox_virtual_environment_vm.iso_installation[each.key].id, jsondecode(each.value.boot_method == "pxe" ? jsonencode(merge(each.value, { pxe_server = var.pxe_server })) : jsonencode({ for k, v in each.value : k => v if k != "boot_method" }))]

  # Local file locations change across controllers. Preserve content and identity triggers.
  lifecycle {
    ignore_changes = [
      input.output_iso,
      input.ssh_public_key_file,
      input.pxe_server.ssh_public_key_file,
      triggers_replace[1].output_iso,
      triggers_replace[1].ssh_public_key_file,
      triggers_replace[1].pxe_server.ssh_public_key_file,
    ]
  }

  provisioner "local-exec" {
    interpreter = ["python3", "${path.module}/scripts/${each.value.boot_method == "pxe" ? "pxe_install" : "iso_install"}.py"]
    command     = "wait"
    environment = {
      ISO_INSTALL_SPEC = jsonencode(self.input)
    }
  }
}

output "installed_vms" {
  description = "VMs whose automatic installation and SSH verification completed."
  value = {
    for name, vm in var.iso_installations : name => {
      vm_id        = vm.vm_id
      node_name    = proxmox_virtual_environment_vm.iso_installation[name].node_name
      ipv4_address = vm.ipv4_address
      os           = vm.os
      firmware     = vm.firmware
      secure_boot  = vm.secure_boot
    }
  }
  depends_on = [terraform_data.installation_ready]
}
