# AGENTS.md

Guidance for AI agents working in this monorepo. Each project has its own
entry points. Run Terraform from `terraform/proxmox/` and Ansible from the
documented project directory.

## Layout

- `terraform/` — Proxmox guest provisioning and hardware with HCP state.
  It also owns backup jobs, HA resources/rules, the PBS storage connection,
  and ISO/template media. Do not restore these owners in Ansible.
  Real guest definitions and credentials remain ignored local deployment files.
  Ansible configures existing guest software. Never restore guest creation,
  startup, resizing, or boot-setting writes to application playbooks.
- `proxmox/` — Host and guest software, guarded LXC updates, logging, and
  private web services. Deep agent docs: `proxmox/AGENTS.md`.
- `pbs/` — Proxmox Backup Server setup (`pbs/README.md`).
- `minecraft/` — Existing Minecraft guest configuration + modpack update script. Agent docs:
  `minecraft/AGENTS.md`. If a modpack misbehaves in a way that isn't an
  obvious single-mod config bug (e.g. a client crash tied to a corrupted
  network sync packet), prefer recreating the server from the modpack's
  official server pack (`pack_source: manual` in `servers.yml`, deployed via
  `minecraft/update-script/apply-manual-pack.sh` — supports both CurseForge
  server-pack zips and Modrinth `.mrpack` files) over continuing to debug the
  CurseForge/Modrinth auto-fetched mod set — see `minecraft/AGENTS.md` for the
  procedure. External access is `<name>.mc.wbreiler.com` via a per-server DNS
  SRV record (Cloudflare, managed by hand, not part of this repo) plus a
  router port-forward — see `minecraft/AGENTS.md` for the current port table.
- `truenas/` — Desired-state config for TrueNAS host `erebus`. **Read
  `truenas/AGENTS.md` before touching it** — it has strict safety rules
  (read-only discovery, explicit approval for anything destructive, never
  touch pools/network/SSH/the Ansible account).
- `arista/` — Core switch (192.168.1.222). It is the L3 gateway for every
  homelab VLAN: a bad change here takes down storage, IPMI, and the Proxmox
  cluster at once. Config changes require explicit user approval; management
  access is in-band (Vlan1 SVI), so never touch Vlan1, Et1 (uplink), or the
  admin account without a confirmed out-of-band path.
- `desktop/` — Windows 11 gaming PC (`gaming-pc`) over WinRM
  (`desktop/README.md`).
- `kuma/` — Retired deployment, retained as reference code. Its legacy LXC
  bootstrap and PBS writes must not manage the Terraform-owned cluster.
- `mac/` — Local macOS fresh-install provisioning plus the separate remote
  Intel development-host playbooks (`mac/AGENTS.md`). VM 108 was retired on
  2026-10-29. Remote Intel support remains reusable for an explicitly selected host.

Always `cd` into the documented project directory before running Ansible so its
local configuration and relative paths apply. Most projects have their own
`ansible.cfg`; Minecraft's is under `minecraft/ansible/`, while `mac/` has no
inventory or `ansible.cfg` and is run from `mac/` through its Makefile or
`ansible-playbook main.yml`.

## Subagents

Bounded subagent use is allowed for repo-wide reviews and implementation when
the work can be split into independent project or validation scopes. Give each
subagent an explicit file/directory boundary, preserve the safety rules in this
file and any deeper `AGENTS.md`, and have the coordinating agent review and
validate all combined changes. Subagents do not broaden authorization: they
must not run live infrastructure changes, destructive operations, network
installs, commits, or pushes unless the user has separately authorized that
exact action.

## Hard rules

1. **Never commit secrets or machine-specific configuration.** Real
   `inventory.yml`, local data-bearing `group_vars/*.yml`,
   `host_vars/*.yml`, `vault.yml`, repo-local `.vault_pass` files, and
   `proxmox/files/gallery-dl-cookies.txt` are gitignored. Their sanitized
   templates use the `*.yml.example` suffix and remain tracked. Reusable
   Ansible implementation files—playbooks, roles, tasks, handlers, defaults,
   and requirements—remain tracked as ordinary `.yml`. Check `git status`
   before every commit. `kuma/` stores its vault password outside the repository
   at `~/.config/ansible/vault-passwords/kuma`.
2. **Always commit completed changes, but never push.** Create a separate,
   scoped commit for each top-level project directory changed (`terraform/`, `proxmox/`,
   `pbs/`, `minecraft/`, `truenas/`, `arista/`, `kuma/`, `desktop/`, or
   `mac/`). Keep root-level policy or documentation changes in their own
   commit. The user pushes.
3. **Allocate VMIDs sequentially.** Before adding a Minecraft server, check
   both live cluster state and the ignored `minecraft/ansible/servers.yml`, then
   use the next unused sequential VMID. Do not reserve or skip IDs without a
   current, documented conflict.
4. **LXCs are unprivileged** unless they NFS-mount. Preserve existing privilege
   modes during adoption. The retired `gallery_dl` role used a privileged LXC.
5. **Pinned versions**: third-party artifacts in `proxmox/` roles are
   version-pinned and checksum-verified. Bump version + checksum together.
   `lxc_app_updates` can select compatible stable releases and save exact pins
   after backup and health checks. Preserve its age, version, and retry guards.
6. **Secrets stay out of logs and argv**: use `no_log: true` and interactive
   prompts (`expect`) for passwords, as existing roles do.

## Validation

```bash
ansible-lint                                   # must pass in proxmox/ before claiming done
ansible-playbook site.yml --syntax-check       # use the project's documented entry point
ansible-playbook ... --check --diff            # dry-run
```

Commit style: `role_name: brief description` (see `proxmox/AGENTS.md`).

## Documentation maintenance

Use Git history to find changed behavior, then inspect the owning playbook,
role, script, and tracked example. Update affected README and agent guidance
together. Dated audits and validation reports remain historical evidence.
Do not present their versions, counts, addresses, or successful checks as a
fresh live assessment. Never copy ignored inventories or credentials into docs.

For shared storage and media, see [Erebus storage](terraform/README.md#erebus-storage).
Recent workflows have dedicated guides: `terraform/README.md`,
`proxmox/docs/local-services.md`, `proxmox/files/nexdeck/README.md`, and
`truenas/files/cloud-backup/SETUP.md`. Prefer links over duplicate procedures.

## Recorded environment

Verify live state before infrastructure changes. These addresses are references.

- Cluster `cluster-nash`: prometheus (10.10.30.3) and atlas (10.10.30.9) —
  PVE 9 / Debian trixie.
- PBS: mnemosyne (10.10.20.2), local-ZFS-backed `mneme` datastore (`MainStore` is a role default).
- TrueNAS: erebus (10.10.10.7, SSH port 2747), key auth via the configured SSH agent.
- SSH public-key selectors: `~/.ssh/cluster.pub` (PVE/PBS),
  `~/.ssh/lxc.pub` (LXCs). Private keys remain in the configured SSH agent.
- The Mac profiles configure 1Password when its socket exists. Otherwise they
  preserve the default or forwarded agent. Never start an empty replacement agent.
- Proxmox, PBS, Minecraft, and Kuma explicitly use
  `StrictHostKeyChecking=accept-new` (trust on first use); Arista, desktop, and
  TrueNAS keep host-key checking enabled. If a host is legitimately
  reinstalled, remove its old key with `ssh-keygen -R <host>` — do not weaken
  host-key checking to `no`.

## Persistent SSH sessions

Before long infrastructure work, establish or reuse an SSH control socket for
each required host. Keep one socket path across SSH, Ansible, and helper scripts
so they share the authenticated connection. Do not ask for another 1Password
unlock until checking whether an existing master still works.

1. Inspect `ssh -G user@host` for `controlpath` and check that master with
   `ssh -O check user@host`. Use `-S` when selecting a different socket path.
2. If no master exists, create it once with `ssh -MNf
   -S ~/.ssh/sockets/%r@%h:%p -o ControlMaster=auto
   -o ControlPersist=24h -o ServerAliveInterval=30 -o ServerAliveCountMax=4
   user@host`. Add the appropriate public-key selector with `-i` when needed.
   Preserve the host-key policy and use this same `-S` path in later commands
   if it differs from `ssh -G` or the Ansible connection configuration.
   Use a TTY for the initial authentication when the SSH agent requires one.
3. Verify reuse with `ssh -o BatchMode=yes -o IdentityAgent=none user@host true`.
   Keep the socket directory private (`0700`). Do not replace a working master
   or let an Ansible-specific path silently create a second connection.
4. During an unattended Mac session, use a task-owned `caffeinate -i` guard.
   Release only that guard when finished. Leave reusable masters available.
   Network loss or a host reboot can still require new authentication.

When access fails, check the socket and connection first. Send a requested
webhook notification only when user action is actually required. Never print
the webhook URL or weaken SSH or 1Password security to avoid an unlock.
