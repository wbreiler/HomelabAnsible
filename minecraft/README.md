# Minecraft server automation

This project configures existing Minecraft servers. Terraform provisions their
unprivileged Proxmox LXCs. It supports Modrinth, CurseForge, and manually supplied
official server packs.

## Layout

- `ansible/provision.yml` is a compatibility alias for `site.yml`. It configures
  existing guests and never creates, starts, or resizes them.
- `ansible/site.yml` configures existing guests from their `ansible_host` values;
  it does not create, move, resize, start, or stop LXCs or alter backup jobs.
- `ansible/ha.yml` is retired and refuses execution. Terraform owns HA policy.
- `update-script/update-modpack.sh` is deployed to automatically managed guests.
- `update-script/apply-manual-pack.sh` deploys official server-pack ZIP or
  Modrinth `.mrpack` files from the controller.
- `update-script/pack_archive.py` validates archives for both update scripts.
  Keep it beside either script when copying the tools outside this checkout.

Run Ansible commands from `minecraft/ansible/` so its `ansible.cfg`, inventory,
and relative paths apply.

## Local setup

```bash
cd minecraft/ansible
python3 -m pip install -r requirements.txt
ansible-galaxy collection install -r requirements.yml
cp group_vars/all.yml.example group_vars/all.yml
cp servers.yml.example servers.yml
cp vault.yml.example vault.yml
ansible-vault encrypt vault.yml
```

Customize the two ignored YAML files. `group_vars/all.yml` holds the APT cache
URL and GraalVM release settings. `servers.yml` holds unique VLAN 40 guest
addresses and desired server state. Put the CurseForge key and Hermes relay
URLs in the ignored encrypted `vault.yml`. Preserve the
CurseForge key literally because its `$2a$10$` prefix is shell-sensitive.

The controller needs Ansible, the Python requirements, the collection in
`requirements.yml`, and SSH access appropriate to the selected entry point.
Provision the guest and its SSH key through Terraform first. Ansible no longer
downloads templates or changes guest hardware and cluster backup jobs.

## Retired deployment: Cobbleverse

The user confirmed Cobbleverse is no longer live on 2026-10-24. Its
`cobbleverse-nash` definition (former VMID 114) was removed from the ignored
`ansible/servers.yml`. The tracked example contains no Cobbleverse definition.
Normal `provision.yml` and `site.yml` runs no longer select it. The retired
`ha.yml` entry point refuses all execution.
Do not restore its definition without an explicit new deployment request.

No guest, backup, world data, DNS record, or router forward was deleted.
External DNS and forwarding are outside this project's Ansible management.

## Stage an Arvoris origin

One `mc-router` guest serves the five Minecraft Java hostnames on one Arvoris
Free network. Arvoris allows 15 concurrent players across the network and
requires dashboard setup on the free plan. [Arvoris Free](https://arvor.is/free-minecraft-ddos-protection)

1. From `terraform/proxmox/`, start with the staged `mc-router.tfvars.json`
   or copy the example to that name. Fill in the next verified free VMID, reserved
   VLAN 40 address, actual SSH source `/32`, and guest SSH public key. Set the
   five `routes` to the existing guest IPv4 addresses from the ignored
   `minecraft/ansible/servers.yml`. Each backend uses TCP `25565`.
2. Keep `started` false and `arvoris_egress` empty for the creation plan.
   After deployment approval, rename the file to `mc-router.auto.tfvars.json`
   so later Terraform runs load it. Review a saved plan that creates only the
   router guest and its two firewall resources. After firewall creation,
   review a second plan that changes only the guest startup settings.
3. After the guest starts, run `ansible-playbook mc-router.yml --private-key
   ~/.ssh/lxc.pub` from `minecraft/ansible/`. It reads the same Terraform file
   and configures only the router guest. The controller downloads the pinned
   release so game egress can stay restricted to the five backend ports.
4. Test each hostname locally on the router with a Minecraft status probe.
   Verify that each route returns its expected backend and that an unknown
   hostname closes the connection. The playbook checks the local TCP listener.

Empty `arvoris_egress` keeps PVE game ingress closed and restricts the service
to local probes. Before public activation, confirm Arvoris's current origin
source CIDRs and how changes are announced. The pilot observed source addresses
that were absent from the published list. Use the confirmed ranges for both
the PVE firewall and `mc-router` PROXY protocol trust. The backend servers
continue to authenticate players and see the router's address for proxied
connections. [Arvoris egress documentation](https://papyrus-technologies.gitbook.io/arvoris-ddos-protection/troubleshooting/backend-not-found)

The dashboard origin, source-restricted WAN rule, and Cloudflare cutover are
separate changes. After approval, register each hostname with Arvoris, use
its assigned edge in DNS-only CNAME records, and retire the old SRV records
as part of the cutover. Verify a modded client join on each route before
retiring the old forwards.

### Allow Debian updates through the APT cache

1. Run `proxmox/mc-router-apt-proxy.yml` from `proxmox/` against the existing
   Apt-Cacher NG guest. Set `terraform_guest_name`, `apt_proxy_listen_ip`, and
   `apt_proxy_client_ip` to the cache hostname, cache IPv4 address, and router
   IPv4 address. The proxy listens on TCP 3143 and forwards Debian index and
   package requests to the local cache on TCP 3142.
2. Set `mc_router.apt_proxy_ipv4` in the ignored Terraform variables file.
   Review and apply a plan that adds only the cache address and TCP 3143 to
   the router's outbound allowlist. Keep the outbound policy at `DROP`.
3. Run `ansible-playbook mc-router.yml --tags inventory,apt_proxy` from
   `minecraft/ansible/`. Verify that APT refreshes all signed indexes, that
   the proxy rejects unrelated hosts and HTTPS tunnels, and that the game
   routes pass the status checks.

## Define servers

Start from `ansible/servers.yml.example`, which is the authoritative variable
example. Important fields include:

| Field | Purpose |
| --- | --- |
| `hostname`, `ansible_host`, `vmid`, `node` | Guest identity, existing address, and Proxmox placement |
| `cores`, `memory`, `disk` | Historical sizing reference. Terraform owns hardware |
| `pack_source` | `modrinth`, `curseforge`, or `manual` |
| `modpack_slug`, `curseforge_project_id` | Upstream pack identity |
| `mc_version`, `loader`, `loader_version` | Minecraft and loader selection |
| `instance_name`, `xms`, `xmx` | systemd instance and JVM heap |
| `server_properties`, `ops` | Managed server settings and operators |
| `ha_*` | Historical reference only. Terraform owns HA policy |
| `extra_modrinth_mods` | Extra Modrinth projects layered onto an automatic pack |
| `bluemap_*`, `dh_pregen_*`, `chunky_pregen_*` | Optional idle-only map/world generation |

Servers pause world ticks after 60 seconds without players and resume when a player joins.
Minecraft 1.21.2 and later use the native setting. The role installs a pinned
server-side Ready Player Fun backport for 1.20.1 Fabric/Forge and 1.21.1 NeoForge.
The Fabric build requires Fabric API. The service restores the backport after
each pack replacement. Other older versions require a compatible build or
`idle_pause_enabled: false`. Set this override for servers that need world ticks
for unattended farms or pre-generation.

Check live cluster state and the ignored `servers.yml`, then allocate the next
unused sequential VMID without arbitrary reservations or gaps. Provisioned
Minecraft LXCs are unprivileged and use `nesting=1`.

## Reconcile existing servers

```bash
cd minecraft/ansible
ansible-playbook site.yml --ask-vault-pass --private-key ~/.ssh/lxc.pub --check --diff
ansible-playbook site.yml --ask-vault-pass --private-key ~/.ssh/lxc.pub
ansible-playbook site.yml --ask-vault-pass --private-key ~/.ssh/lxc.pub -e server_filter=yabu-nash
```

`site.yml` validates that selected addresses are unique VLAN 40 addresses and
configures guests serially. Check mode is a dry run, not runtime verification.

## Configure Terraform-provisioned LXCs

```bash
cd minecraft/ansible
ansible-playbook provision.yml --ask-vault-pass --private-key ~/.ssh/lxc.pub
ansible-playbook provision.yml --ask-vault-pass --private-key ~/.ssh/lxc.pub -e server_filter=yabu-nash
```

Use the configured SSH agent. The Mac profiles select 1Password when available.
The public file `~/.ssh/lxc.pub`
selects its guest key. `--private-key` overrides the legacy `lxc_nash` path
still present in `ansible.cfg`; it does not require a private key on disk.
Apply this override to existing-server commands too. Do not create an empty
agent or run `ssh-add` against a nonexistent private-key file.

When a selected server uses `migrate_from`, delegated rsync needs agent
forwarding from the controller through the source host to the destination.
The Ansible configuration requests `ForwardAgent=yes`; ordinary direct SSH
does not. Verify the forwarded agent can authenticate the second hop before
migration. A working direct guest connection does not prove that path.
Migration keeps its optional root sender for the forwarded agent and reads
the explicitly selected source. A preflight rejects source symlinks and
requires protected root-owned ancestors. Rsync preserves nested symlinks and
runs the destination receiver as `minecraft`. This trusted-source exception
does not apply to normal updates or manual pack imports.
The second hop uses `StrictHostKeyChecking=accept-new` without another agent
forward. Its first connection enrolls the destination key on the source.
Verify that enrollment over a trusted network. Later key mismatches fail.
`provision.yml` now imports `site.yml`. It uses the configured `ansible_host`
and does not discover DHCP addresses, modify HA policy, or merge backup VMIDs.
Review HA policy and backup selection in Terraform. Preserve the existing
Minecraft backup job. Adding a new guest to its protected VMID list requires
an explicit Terraform backup configuration change.

Use `site.yml --tags timezone` for guest-only timezone configuration.

## HA placement

Atlas became standalone on 2026-12-24. HA and replication ended.
Keep the hourly PBS job. The HA fields in `servers.yml` are historical.
`ha.yml` fails before any API call.

On 2026-12-02, Atlas ran Minecraft CTs 113, 115, 116, 120, and 124 on its local
`helios` SSD pool. Proxmox replicated them to Prometheus every 15 minutes.
The dedicated PBS job backs them up hourly. The general guest backup job
excludes those five CTs. Keep Minecraft disks local when moving other guests
to [Erebus](../terraform/README.md#erebus-storage).

## Pack management

For Modrinth and CurseForge sources, the role deploys
`/usr/local/bin/update-modpack.sh`, its config under `/etc/minecraft/`, and a
nightly persistent timer at 4 AM local time, with up to five minutes of random
delay. Timer activation also requests the service through `Requires`. Vanilla
and manual servers disable existing timers. The updater announces and counts down first, then stages and validates
content while the server remains online. It briefly stops the service, swaps
content and verifies restart. If the update fails, the script restores mods,
launcher scripts, libraries and version markers before it restarts a previously
active server. Check the reported backup paths if recovery fails. Other
overrides remain in place. Modrinth applies indexed files first, then
`overrides/`, then `server-overrides/`, preserving relative paths. `--no-wait` is used
during initial provisioning. Manual invocations support `--dry-run`, `--no-wait`,
and `--config PATH`; logs are written to `/var/log/minecraft-update.log` and the
latest three mod-directory backups are retained. `--dry-run` can still send a
Hermes notification. It does not apply the pack.

The updater uses root for service control, private staging, logs, and its
root-only `update.conf`. It reads and changes Minecraft data as `minecraft`.
The role also installs loaders and changes game files as that user. It does
not recursively change existing file ownership. Existing data must permit the
service user to perform the requested operation.

`extra_modrinth_mods` can layer standalone Modrinth releases onto either kind of
automatically managed pack. It does not apply to `pack_source: manual`.

For a broken auto-reconstructed pack, prefer the official server pack:

1. Set `pack_source: manual` and the exact Forge/NeoForge `loader_version`.
2. Run `minecraft/update-script/apply-manual-pack.sh PACK.zip root@HOST` or pass
   a `.mrpack`. The latter is assembled from `modrinth.index.json` plus its
   overrides before deployment.
3. Reconcile the guest with `site.yml -e server_filter=HOSTNAME`.

Manual mode disables/removes the automatic update timer. The deployment script
backs up existing `mods`, `config`, `defaultconfigs`, and `kubejs`, then deploys
fresh content (including KubeJS scripts/data/assets and world datapacks).
The manual script checks the service list, verifies a listed service is
inactive, and leaves it stopped. It aborts before moving files if it finds
multiple units or a service check fails. It does not announce
an outage, check player counts, restart the service, or provide automatic
rollback. Complete those checks before deployment. Preserve custom mods and
configuration separately, then reconcile and verify startup. Existing world
datapacks are overlaid without deleting files absent from the new pack.

Both importers reject archive links, special files, and paths outside the
staging directory. Downloads require HTTPS, including redirects. The manual
importer validates the pack before SSH and runs remote file operations as
`minecraft`.

If `run.sh` already exists, reconciliation
does not verify its loader version, so replace or verify loader files when the
version changes.

Existing Fabric `server.jar` files are also preserved. The updater does not
upgrade that launcher when a pack starts requiring a newer Fabric loader.
For a loader repair, take a fresh guest backup, select an exact compatible
release from Fabric's official server launcher endpoint, and record its
checksum. Preserve the old launcher and atomically replace the `server.jar`
symlink while the Minecraft service is stopped. Keep the Minecraft version,
world, and pack unchanged. Verify the startup completion message and a real
Minecraft status response before recording `.running_version` or declaring
the repair successful; an active systemd process alone is insufficient.

CurseForge client mods can declare a universal Fabric environment and still
crash a dedicated server. Colorwheel (`1254143`) and Colorwheel Patcher
(`1285475`) are known examples. Keep their project IDs in the affected
server's `exclude_cf_projects`, and verify the deployed `EXCLUDE_CF_PROJECTS`
matches that inventory. Quarantine existing client jars outside `mods/`.
Only reconcile `.current_excludes` after applying those exclusions to the
installed pack, then verify the scheduled updater completes successfully.

## Runtime features

The role manages `minecraft@.service` and per-instance environment files.
Quilt needs an existing compatible `server.jar`. The role only installs the
Fabric launcher for Fabric. Keep each GraalVM version and its archive URL in
sync. The role checks the installed patch release and verifies the archive
against the publisher's checksum at the archive URL plus `.sha256`.

Minecraft version selects Java automatically: Java 25/GraalVM CE for year-based
26.x+, Java 21/GraalVM CE for 1.20.5+, Java 17/Temurin for 1.18-1.20.4, and
Java 8/OpenJDK for 1.17 and older.

Optional BlueMap, Distant Horizons, and Chunky controllers use an LXC-local RCON
password, pause while players are online, and resume while empty. Distant
Horizons supports a one-time `dh_pregen_followup_radius` expansion. See
`servers.yml.example` for their complete settings and disabled defaults.

External DNS SRV records and router port forwards are managed outside this
repository. See `AGENTS.md` for the last documented assignments, and verify
those external systems live before relying on them.

## Validation

```bash
cd minecraft/ansible
ansible-lint
ansible-playbook site.yml --syntax-check --ask-vault-pass
ansible-playbook tests/idle_pause.yml
bash -n ../update-script/update-modpack.sh
bash -n ../update-script/apply-manual-pack.sh
python3 ../update-script/test_apply_manual_pack.py
python3 -m unittest discover -s ../update-script -p 'test_*.py'
```

Syntax/lint checks do not prove live convergence or service health.
