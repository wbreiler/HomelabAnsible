mock_provider "proxmox" {}

variables {
  iso_installations    = {}
  pbs_storage_password = "mock-pbs-password"
}

run "disabled_when_unconfigured" {
  variables {
    mc_router = null
  }

  command = plan

  assert {
    condition = (
      length(proxmox_virtual_environment_container.mc_router) == 0 &&
      length(proxmox_virtual_environment_firewall_options.mc_router) == 0 &&
      length(proxmox_virtual_environment_firewall_rules.mc_router) == 0
    )
    error_message = "The router and its firewall must be opt-in."
  }
}

run "staged_five_backends" {
  command = plan

  variables {
    mc_router = jsondecode(file("mc-router.auto.tfvars.json.example")).mc_router
  }

  assert {
    condition = (
      proxmox_virtual_environment_container.mc_router[0].unprivileged &&
      !proxmox_virtual_environment_container.mc_router[0].started &&
      proxmox_virtual_environment_container.mc_router[0].network_interface[0].firewall &&
      proxmox_virtual_environment_firewall_options.mc_router[0].input_policy == "DROP" &&
      proxmox_virtual_environment_firewall_options.mc_router[0].output_policy == "DROP"
    )
    error_message = "Staging must create a stopped, isolated, unprivileged guest."
  }

  assert {
    condition = (
      length(proxmox_virtual_environment_firewall_rules.mc_router[0].rule) == 6 &&
      toset([for rule in proxmox_virtual_environment_firewall_rules.mc_router[0].rule : rule.source if rule.type == "in" && rule.dport == "22"]) ==
      toset(["192.0.2.20/32"]) &&
      toset([for rule in proxmox_virtual_environment_firewall_rules.mc_router[0].rule : rule.dest if rule.type == "out" && rule.dport == "25565"]) ==
      toset([for ip in values(var.mc_router.routes) : "${ip}/32"])
    )
    error_message = "Staging must allow one SSH source and egress to exactly the five Minecraft backends."
  }
}

run "approved_arvoris_sources" {
  command = plan

  variables {
    mc_router = merge(jsondecode(file("mc-router.auto.tfvars.json.example")).mc_router, {
      arvoris_egress = ["203.0.113.10/32", "203.0.113.20/32"]
    })
  }

  assert {
    condition = toset([
      for rule in proxmox_virtual_environment_firewall_rules.mc_router[0].rule : rule.source
      if rule.type == "in" && rule.dport == "25565" && rule.proto == "tcp"
    ]) == toset(["203.0.113.10/32", "203.0.113.20/32"])
    error_message = "Minecraft ingress must be restricted to the explicitly approved sources."
  }
}

run "reject_unrestricted_arvoris_source" {
  command = plan

  variables {
    mc_router = merge(jsondecode(file("mc-router.auto.tfvars.json.example")).mc_router, {
      arvoris_egress = ["0.0.0.0/0"]
    })
  }

  expect_failures = [var.mc_router]
}

run "allow_one_restricted_apt_proxy" {
  command = plan

  variables {
    mc_router = merge(jsondecode(file("mc-router.auto.tfvars.json.example")).mc_router, {
      apt_proxy_ipv4 = "192.0.2.30"
    })
  }

  assert {
    condition = (
      proxmox_virtual_environment_firewall_options.mc_router[0].output_policy == "DROP" &&
      [for rule in proxmox_virtual_environment_firewall_rules.mc_router[0].rule : "${rule.dest}:${rule.dport}"
        if rule.type == "out" && rule.dport != "25565" && rule.action == "ACCEPT" && rule.enabled && rule.proto == "tcp"
      ] == ["192.0.2.30/32:3143"]
    )
    error_message = "Allow one Debian-only proxy while keeping outbound policy DROP."
  }
}

run "router_boot_independent_of_power" {
  command = plan
  variables {
    mc_router = merge(jsondecode(file("mc-router.auto.tfvars.json.example")).mc_router, {
      started           = true
      runtime_on_boot   = false
      runtime_disk_gb   = 8
      runtime_tags      = ["demo", "terraform"]
      runtime_memory_mb = 1024
    })
  }
  assert {
    condition = (
      proxmox_virtual_environment_container.mc_router[0].started &&
      proxmox_virtual_environment_container.mc_router[0].tags == tolist(["demo", "terraform"]) &&
      !proxmox_virtual_environment_container.mc_router[0].start_on_boot &&
      proxmox_virtual_environment_container.mc_router[0].disk[0].size == 8 &&
      proxmox_virtual_environment_container.mc_router[0].memory[0].dedicated == 1024 &&
      proxmox_virtual_environment_container.mc_router[0].network_interface[0].firewall
    )
    error_message = "Hardware and boot policy must preserve current power and firewall settings."
  }
}
