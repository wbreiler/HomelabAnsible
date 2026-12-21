mock_provider "proxmox" {}

run "no_automatic_vms_by_default" {
  command = plan
  variables {
    iso_installations    = {}
    pbs_storage_password = "mock-pbs-password"
  }
  assert {
    condition = (
      length(proxmox_virtual_environment_vm.iso_installation) == 0 &&
      length(proxmox_virtual_environment_file.install_media) == 0
    )
    error_message = "The automatic installer must not create VMs or media until configured."
  }
}

run "automatic_vm_is_bounded_and_disk_first" {
  command = plan
  variables {
    pbs_storage_password = "mock-pbs-password"
    iso_library = {
      base_url = "http://iso.example"
      nodes    = ["test-node"]
      files    = { "debian-test.iso" = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
    }
    iso_installations = {
      automated-test = {
        vm_id               = 999
        node_name           = "test-node"
        datastore_id        = "test-storage"
        os                  = "debian"
        iso_filename        = "debian-test.iso"
        bridge              = "vmbr0"
        vlan_id             = 40
        ipv4_address        = "192.0.2.4/24"
        gateway             = "192.0.2.1"
        dns_servers         = ["192.0.2.1"]
        ssh_public_key_file = "tests/install.pub"
        on_boot             = false
        backup              = false
      }
    }
  }
  assert {
    condition = (
      length(proxmox_virtual_environment_vm.iso_installation) == 1 &&
      length(terraform_data.install_identity) == 1 &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].bios == "seabios" &&
      length(proxmox_virtual_environment_vm.iso_installation["automated-test"].efi_disk) == 0 &&
      !proxmox_virtual_environment_vm.iso_installation["automated-test"].on_boot &&
      length(proxmox_virtual_environment_vm.iso_installation["automated-test"].disk) == 1 &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].disk[0].size == 24 &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].boot_order[0] == "scsi0" &&
      !proxmox_virtual_environment_file.install_media["automated-test"].overwrite
    )
    error_message = "The installer must use a new disk-first VM and refuse to overwrite cached media."
  }
}

run "uefi_has_persistent_vars_and_no_secure_boot_keys" {
  command = plan
  variables {
    pbs_storage_password = "mock-pbs-password"
    iso_library = {
      base_url = "http://iso.example"
      nodes    = ["test-node"]
      files    = { "debian-test.iso" = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
    }
    iso_installations = {
      automated-test = {
        vm_id               = 999
        node_name           = "test-node"
        datastore_id        = "test-storage"
        os                  = "debian"
        firmware            = "uefi"
        iso_filename        = "debian-test.iso"
        bridge              = "vmbr0"
        vlan_id             = 40
        ipv4_address        = "192.0.2.4/24"
        gateway             = "192.0.2.1"
        dns_servers         = ["192.0.2.1"]
        ssh_public_key_file = "tests/install.pub"
        on_boot             = false
        backup              = false
      }
    }
  }
  assert {
    condition = (
      proxmox_virtual_environment_vm.iso_installation["automated-test"].bios == "ovmf" &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].machine == "q35" &&
      length(proxmox_virtual_environment_vm.iso_installation["automated-test"].efi_disk) == 1 &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].efi_disk[0].datastore_id == "test-storage" &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].efi_disk[0].type == "4m" &&
      !proxmox_virtual_environment_vm.iso_installation["automated-test"].efi_disk[0].pre_enrolled_keys &&
      terraform_data.install_identity["automated-test"].input.firmware == "uefi"
    )
    error_message = "UEFI needs OVMF, q35, persistent 4m EFI variables, and explicit Secure Boot policy."
  }
}

run "secure_boot_enrolls_keys_and_sets_creation_policy" {
  command = plan
  variables {
    pbs_storage_password = "mock-pbs-password"
    iso_library = {
      base_url = "http://iso.example"
      nodes    = ["test-node"]
      files    = { "debian-test.iso" = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
    }
    iso_installations = {
      automated-test = {
        vm_id               = 999
        node_name           = "test-node"
        datastore_id        = "test-storage"
        os                  = "debian"
        firmware            = "uefi"
        secure_boot         = true
        iso_filename        = "debian-test.iso"
        bridge              = "vmbr0"
        vlan_id             = 40
        ipv4_address        = "192.0.2.4/24"
        gateway             = "192.0.2.1"
        dns_servers         = ["192.0.2.1"]
        ssh_public_key_file = "tests/install.pub"
        on_boot             = false
        backup              = false
      }
    }
  }
  assert {
    condition = (
      proxmox_virtual_environment_vm.iso_installation["automated-test"].bios == "ovmf" &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].machine == "q35" &&
      length(proxmox_virtual_environment_vm.iso_installation["automated-test"].efi_disk) == 1 &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].efi_disk[0].datastore_id == "test-storage" &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].efi_disk[0].type == "4m" &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].efi_disk[0].pre_enrolled_keys &&
      terraform_data.install_identity["automated-test"].input.firmware == "uefi" &&
      terraform_data.install_identity["automated-test"].input.secure_boot
    )
    error_message = "UEFI needs OVMF, q35, persistent 4m EFI variables, and explicit Secure Boot policy."
  }
}

run "secure_boot_rejects_bios" {
  command = plan
  variables {
    pbs_storage_password = "mock-pbs-password"
    iso_library = {
      base_url = "http://iso.example"
      nodes    = ["test-node"]
      files    = { "debian-test.iso" = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
    }
    iso_installations = {
      automated-test = {
        vm_id               = 999
        node_name           = "test-node"
        datastore_id        = "test-storage"
        os                  = "debian"
        firmware            = "bios"
        secure_boot         = true
        iso_filename        = "debian-test.iso"
        bridge              = "vmbr0"
        vlan_id             = 40
        ipv4_address        = "192.0.2.4/24"
        gateway             = "192.0.2.1"
        dns_servers         = ["192.0.2.1"]
        ssh_public_key_file = "tests/install.pub"
        on_boot             = false
        backup              = false
      }
    }
  }
  expect_failures = [var.iso_installations]
}

run "pxe_has_no_cdrom_or_uploaded_private_iso" {
  command = plan
  variables {
    pxe_server           = { host = "192.0.2.10", http_url = "http://192.0.2.10", ssh_public_key_file = "tests/install.pub" }
    pbs_storage_password = "mock-pbs-password"
    iso_library = {
      base_url = "http://iso.example"
      nodes    = ["test-node", "second-node"]
      files    = { "debian-test.iso" = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
    }
    iso_installations = {
      automated-test = {
        vm_id               = 999
        node_name           = "test-node"
        datastore_id        = "test-storage"
        os                  = "debian"
        boot_method         = "pxe"
        cache_disk_gb       = 768
        runtime_node_name   = "second-node"
        runtime_cpu_type    = "host"
        firmware            = "uefi"
        secure_boot         = true
        iso_filename        = "debian-test.iso"
        bridge              = "vmbr0"
        vlan_id             = 0
        ipv4_address        = "192.0.2.4/24"
        gateway             = "192.0.2.1"
        dns_servers         = ["192.0.2.1"]
        ssh_public_key_file = "tests/install.pub"
        on_boot             = false
        backup              = false
      }
    }
  }
  assert {
    condition = (
      length(proxmox_virtual_environment_file.install_media) == 0 &&
      length(terraform_data.install_media) == 0 &&
      length(terraform_data.pxe_media) == 1 &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].node_name == "second-node" &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].migrate &&
      local.install_specs["automated-test"].node_name == "test-node" &&
      !contains(keys(local.install_specs["automated-test"]), "runtime_node_name") &&
      !contains(keys(local.install_specs["automated-test"]), "runtime_cpu_type") &&
      !contains(keys(local.install_specs["automated-test"]), "runtime_migrate") &&
      !contains(keys(local.install_specs["automated-test"]), "runtime_boot_order") &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].cpu[0].type == "host" &&
      length([for disk in proxmox_virtual_environment_vm.iso_installation["automated-test"].disk : disk
        if disk.interface == "scsi1" && disk.size == 768 && !disk.backup && !disk.replicate && disk.serial == "lancache-data"
      ]) == 1 &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].network_device[0].vlan_id == null &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].rng[0].source == "/dev/urandom" &&
      length(proxmox_virtual_environment_vm.iso_installation["automated-test"].cdrom) == 0 &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].boot_order == tolist(["scsi0", "net0"]) &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].efi_disk[0].pre_enrolled_keys
    )
    error_message = "PXE VMs must boot disk then network, keep Secure Boot, and create no CD-ROM or private ISO."
  }
}

run "reorder_installed_pxe_vm" {
  command = plan
  variables {
    pxe_server           = { host = "192.0.2.10", http_url = "http://192.0.2.10", ssh_public_key_file = "tests/install.pub" }
    pbs_storage_password = "mock-pbs-password"
    iso_library = {
      base_url = "http://iso.example"
      nodes    = ["test-node", "second-node"]
      files    = { "debian-test.iso" = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
    }
    iso_installations = {
      automated-test = {
        vm_id               = 999
        node_name           = "test-node"
        datastore_id        = "test-storage"
        os                  = "debian"
        boot_method         = "pxe"
        cache_disk_gb       = 768
        runtime_node_name   = "second-node"
        runtime_tags        = ["demo", "terraform"]
        runtime_boot_order  = ["net0", "scsi0"]
        runtime_disk_gb     = 48
        runtime_on_boot     = true
        runtime_cpu_type    = "host"
        firmware            = "uefi"
        secure_boot         = true
        iso_filename        = "debian-test.iso"
        bridge              = "vmbr0"
        vlan_id             = 0
        ipv4_address        = "192.0.2.4/24"
        gateway             = "192.0.2.1"
        dns_servers         = ["192.0.2.1"]
        ssh_public_key_file = "tests/install.pub"
        on_boot             = false
        backup              = false
      }
    }
  }
  assert {
    condition = (
      proxmox_virtual_environment_vm.iso_installation["automated-test"].boot_order == tolist(["net0", "scsi0"]) &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].on_boot &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].disk[0].size == 48 &&
      !local.install_specs["automated-test"].on_boot &&
      local.install_specs["automated-test"].disk_gb == 24 &&
      proxmox_virtual_environment_vm.iso_installation["automated-test"].tags == tolist(["demo", "terraform"]) &&
      !anytrue([for key in keys(local.install_specs["automated-test"]) : startswith(key, "runtime_")])
    )
    error_message = "Runtime boot priority must affect only the VM and stay outside installer and PXE inputs."
  }
}

run "reject_pxe_device_on_iso_vm" {
  command = plan
  variables {
    pbs_storage_password = "mock-pbs-password"
    iso_library = {
      base_url = "http://iso.example"
      nodes    = ["test-node"]
      files    = { "debian-test.iso" = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
    }
    iso_installations = {
      automated-test = {
        vm_id               = 999
        runtime_boot_order  = ["net0", "scsi0"]
        runtime_disk_gb     = 48
        runtime_on_boot     = true
        node_name           = "test-node"
        datastore_id        = "test-storage"
        os                  = "debian"
        iso_filename        = "debian-test.iso"
        bridge              = "vmbr0"
        vlan_id             = 40
        ipv4_address        = "192.0.2.4/24"
        gateway             = "192.0.2.1"
        dns_servers         = ["192.0.2.1"]
        ssh_public_key_file = "tests/install.pub"
        on_boot             = false
        backup              = false
      }
    }
  }
  expect_failures = [var.iso_installations]
}
