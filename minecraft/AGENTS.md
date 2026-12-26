# AGENTS.md

Universal guidance for agents working in the `minecraft/` project.

## What this repo does

Automates existing Minecraft server configuration and modpack updates on standalone Atlas. Two components:

1. **`update-script/`** — Modpack update script deployed to each Minecraft server LXC
2. **`ansible/`** — Configures existing guests over SSH only. Terraform owns LXC provisioning. HA is retired.

The Ansible role deploys and invokes `update-script/update-modpack.sh`; the
controller-side `apply-manual-pack.sh` is run separately for manually managed
packs. Both need `pack_archive.py` beside the script. Keep their shared paths,
archive validation, and configuration contract aligned.

## Network layout

| Resource | Address |
|---|---|
| apt-cacher-ng proxy | `10.10.40.175:3142` (VLAN 40) |
| Proxmox host | `10.10.30.9` (`atlas`, Terraform-managed guests) |

## Key constraints

- **Minecraft server LXCs are unprivileged** with `nesting=1` (declared in Terraform).
- **Allocate VMIDs sequentially.** Check both live cluster state and the ignored
  `servers.yml`, then use the next unused sequential ID. Do not reserve or skip
  IDs without a current, documented conflict.
- The CurseForge key has a shell-sensitive `$2a$10$` prefix. Preserve it
  literally in Vault. Never echo it into logs or pass it through process arguments.

## Shell scripts (`set -euo pipefail` conventions)

Both bash scripts use `set -euo pipefail`. Two patterns that matter:

- **Arithmetic in conditions**: use `if (( expr )); then` — never `(( expr )) && cmd` or `(( expr )) || cmd`, because arithmetic expressions return exit 1 when false and trigger `set -e`.
- **Functions called inside `$()`**: any `log()` call (which echoes to stdout) inside a command substitution will corrupt the captured value. Functions called inside `$()` must write only to stderr.

## Ansible

Run from `ansible/`:

```bash
# Reconcile existing servers only (no Proxmox mutations)
ansible-playbook site.yml --ask-vault-pass --private-key ~/.ssh/lxc.pub --check --diff

# Configure all existing servers using the compatibility entry point
ansible-playbook provision.yml --ask-vault-pass --private-key ~/.ssh/lxc.pub

# Configure one existing server
ansible-playbook provision.yml --ask-vault-pass --private-key ~/.ssh/lxc.pub -e server_filter=atm10-nash
```

Use the configured SSH agent. The Mac profiles select 1Password when available.
The public selector `~/.ssh/lxc.pub`
identifies the guest key held by that agent. Pass `--private-key` to override
the legacy `~/.ssh/lxc_nash` setting in `ansible.cfg`; that private file is
absent on the audited controller. Do not replace the configured agent with
a fresh empty agent.

For `migrate_from`, rsync runs on the source and opens a second SSH connection
to the destination. Ansible requests `ForwardAgent=yes`, unlike direct SSH
defaults. Verify forwarded-agent authentication through the source before
migration. Direct guest authentication alone does not validate the second hop.
`check_migration_source.py` rejects source symlinks and unsafe ancestors.
The trusted migration sender can run as root, but its destination receiver runs
as `minecraft`. Preserve this separate migration contract.

**Provisioning ownership**: Terraform creates guests and owns hardware and
boot settings. `provision.yml` is a compatibility import of `site.yml`, which
configures existing addresses from ignored `servers.yml`. It never creates,
starts, resizes, or moves guests and never edits backup jobs. The old `ha.yml` entry point also refuses execution. Review HA policy in
Terraform. Never restore API guest creation to
these application playbooks.

**Existing-server entrypoint**: `site.yml` builds an in-memory inventory from
the `ansible_host` values in ignored `servers.yml`, then applies the role with
`serial: 1`. It never creates, moves, resizes, starts, or stops LXCs through
Proxmox and does not modify cluster backup jobs.

**HA ownership**: Terraform now owns HA resources and node-affinity rules.
`ha.yml` fails before API calls. Its old reconciliation task file was removed.
Preserve current priorities, strictness, failback, and auto-rebalance settings
in Terraform. Ansible HA fields remain historical reference only.

**Vault setup**: `cp vault.yml.example vault.yml`, fill in values, `ansible-vault encrypt vault.yml`. The file `vault.yml` is gitignored.

**Local configuration setup**: Copy `group_vars/all.yml.example` to
`group_vars/all.yml` and `servers.yml.example` to `servers.yml`. The generated
files are gitignored so node addresses, storage names, VMIDs, operators, and
migration paths remain local.

**Adding a server**: Provision and review the guest in Terraform first. Then edit the ignored `servers.yml`. For CurseForge packs add `pack_source: curseforge` and `curseforge_project_id: "NNNNNN"`. The numeric project ID is in the URL on curseforge.com.

**`pack_source: manual` — recommended fallback for broken auto-fetched packs**: Some CurseForge/Modrinth-side reconstructions of a modpack (via `update-modpack.sh`'s API-driven fetch) can differ subtly from the pack's official server-pack download — e.g. mismatched mod jar builds — in ways that cause runtime bugs the auto-fetch path can't detect (a client "Connection Lost" `ResourceLocationException` on `bettermc-nash`/`bettermc2-nash` traced back to exactly this: the auto-fetched mod set corrupted a large network sync packet; rebuilding from the official ServerPackCreator/CurseForge server-pack zip fixed it immediately). When a pack is misbehaving and the cause isn't an obvious single-mod config issue, prefer recreating from the official server pack over continuing to debug the auto-fetched version:

1. Get the official server pack onto the controller (e.g. `~/Downloads/<name>.zip` or `.mrpack`) — either a CurseForge/ServerPackCreator-style zip (mods/config/etc. at the zip root) or a Modrinth `.mrpack` file.
2. Set `pack_source: "manual"` on the server entry. For CurseForge-style zips also add `loader_version: "X.Y.Z"` (check `variables.txt`/`manifest.json` in the zip); for `.mrpack` files the exact loader version is read from `modrinth.index.json`'s `dependencies` automatically by the script in step 3 — set `loader_version` in `servers.yml` to match what it reports. This disables `update-modpack.sh` entirely for that server: no auto-fetch during provisioning, and `minecraft-update.timer` is disabled or removed for a manually managed server.
3. Run `minecraft/update-script/apply-manual-pack.sh <path-to-zip-or-mrpack> root@<ansible_host>`. It runs on the controller (not the LXC), detects the format, and for `.mrpack` assembles a full server pack first — downloading each server-required file from `modrinth.index.json` and layering `overrides/` then `server-overrides/` on top — before deploying the same way as a plain zip: stops the service, backs up the existing `mods/`, `config/`, `defaultconfigs/`, `kubejs/` (e.g. `mods.pre-zip-recreate.<timestamp>`, never deleted outright), and rsyncs the fresh `mods/`, `config/`, `defaultconfigs/`, `kubejs/`, `datapacks/` (→ remote `world/datapacks/`) into `/opt/minecraft`.
4. Run `site.yml` (`-e server_filter=<hostname>`) to reconcile everything else
   (JVM env, systemd unit, server.properties, timer state). If `run.sh` is
   already present, the role skips loader installation without checking its
   version; otherwise, a "manual pack" task section installs Forge/NeoForge via
   the official installer using `loader_version`. When changing loader versions,
   verify or replace the existing loader files before relying on reconciliation.

A server on `pack_source: manual` gets no further automatic mod updates — updating it means repeating this process with a newer server pack.

**Extra mods on top of an automatically managed modpack**: Add
`extra_modrinth_mods: ["slug", ...]` to a Modrinth or CurseForge server entry to
layer standalone Modrinth mods onto a pack that does not bundle them.
`update-modpack.sh` resolves each slug to its latest release for the server's
`MC_VERSION`/`LOADER` and installs it alongside the pack's mods. The resolved
versions are recorded in `.current_extra_mods` (parallel to `.current_excludes`)
so a change to the list, or a new upstream release of one of these mods,
triggers a reinstall even when the pack version itself is unchanged. This does
not apply to `pack_source: manual`, because that source disables
`update-modpack.sh`; include any extra mods in the manually deployed pack.

**HA placement**: Edit the imported Terraform resource and rule definitions.
Require a reviewed plan. Do not use `ha.yml` or restore Ansible API mutations.
The PVE HA service still owns runtime placement and guest power decisions.

**server.properties overrides**: Add a `server_properties:` block to any server entry. Keys use underscores (`spawn_protection`, `allow_flight`, `online_mode`, etc.) — the template converts them to hyphenated Minecraft format. Omitted keys use vanilla defaults. Re-running the playbook rewrites the file.

**Ops**: Add an `ops:` list of Minecraft usernames to any server entry. The playbook looks up each UUID from the Mojang API (`api.mojang.com`) and writes `ops.json`. Players not found (404) are silently skipped. Ops are only written if the list is non-empty; servers without an `ops:` key get no ops.json.

**Java version** is auto-selected by `tasks/set_java_version.yml`: Java 25 / GraalVM CE 25 (MC 26.x+, year-based versioning), Java 21 / GraalVM CE 21 (MC 1.21+ or 1.20.5+), Java 17 / Temurin (1.18–1.20.4), Java 8 / OpenJDK (1.17 and below). MC version major > 1 always maps to Java 25.

**CurseForge provisioning** in the role delegates to `update-modpack.sh --no-wait` rather than reimplementing the API logic. The script and its config are deployed in step 5 (before the download steps) for this reason.

**Storage and backups**: Keep Minecraft on local SSDs. Review the
[placement and backup record](README.md#ha-placement) before changing storage or
adding a guest to the dedicated backup job. Ansible
`site.yml` and the `provision.yml` alias never merge new VMIDs into backup jobs.
Before deploying a new server, arrange backup coverage in Terraform. Do not
rename or recreate the existing `Minecraft Server Backups` job during adoption.

## External connectivity (`*.mc.wbreiler.com`)

Friends connect to `<name>.mc.wbreiler.com` with no port suffix. This works via
a Minecraft SRV record per server, managed in Cloudflare DNS (not part of this
repo — `wbreiler.com` uses Cloudflare nameservers, but there is no Cloudflare
API automation here; records are created by hand in the dashboard):

```
Name:     _minecraft._tcp.<name>.mc
Type:     SRV
Priority: 0
Weight:   0
Port:     <external_port>
Target:   mc.wbreiler.com
```

`mc.wbreiler.com` itself is a plain `A` record pointing at the home WAN IP.
There is no wildcard record and no per-subdomain `A`/`CNAME` — only the SRV
record resolves `<name>.mc.wbreiler.com`, which is why a plain `dig A` for a
server's subdomain returns nothing even when it's reachable in-game.

The router (outside this repo — not Ansible-managed) forwards
`WAN:<external_port>` → the server LXC's `ansible_host:25565`. Each externally
reachable server needs a unique external port both forwarded on the router
and published in its SRV record.

The user confirmed Cobbleverse is retired on 2026-10-24. Its entry was removed
from ignored `ansible/servers.yml`, so existing-server configuration no longer
selects it. `ha.yml` is retired for every server. Do not restore its definition
without an explicit new deployment request. Existing backups and live
infrastructure were untouched.

The active assignments below exclude Cobbleverse. The historical 2026-10-02
DNS check covered six records, including its old port 25565. Its external DNS
and router forward are outside Ansible and were not removed by this change.
A DNS record does not prove that a guest exists or is reachable. Check both
before use:

| Server | Subdomain | External port |
|---|---|---|
| yabu-nash | yabu.mc.wbreiler.com | 25566 |
| homestead-nash | homestead.mc.wbreiler.com | 25569 |
| atm10-nash | atm10.mc.wbreiler.com | 6767 (legacy, inherited from the pre-migration DiscoPanel setup) |
| bettermc-nash | bmc.mc.wbreiler.com | 25567 |
| hewwo-pwincess | pwincess.mc.wbreiler.com | 25568 |

The optional Arvoris origin uses `ansible/mc-router.yml` to configure one
existing Terraform-managed guest. The playbook targets only that guest and
uses the same route and source maps as its Proxmox firewall. Follow the
[mc-router staging guide](README.md#stage-an-arvoris-origin) before enabling
the origin. This workflow keeps DNS and WAN forwarding in separate changes.
For APT updates, use the [Debian-only cache listener](README.md#allow-debian-updates-through-the-apt-cache).
Keep the router's outbound policy at `DROP`. The router must use TCP 3143
on the cache guest. TCP 3142 permits general HTTPS tunnels.

## Modpack update script (`update-modpack.sh`)

Deployed to each server LXC at `/usr/local/bin/update-modpack.sh`. Config at `/etc/minecraft/update.conf`.

Flow: Hermes announcement → 5-min countdown (skipped with `--no-wait`) →
download, stage, and validate required content while the server stays online →
briefly stop the service → atomically swap the staged content → restart and
verify that it remains active. A failed swap or restart restores the previous
mods, launcher files, libraries and version markers. Other overrides remain
in place. If recovery fails, inspect the reported backup paths before restart.
The updater records the version successfully started in
`/opt/minecraft/.running_version`; if the installed and running markers differ,
the next update check performs one corrective restart. The latest three mod-directory backups
are retained. The manual-pack script has different behavior: it stops the
service and preserves old directories, but does not restart or automatically
roll back. Check players and announce the outage before invoking it.

`--no-wait` is used by the Ansible role for initial provisioning.

The updater uses root only for service control, private staging, logs, and
root-only configuration. Game-file reads/writes and loader installation run as
`minecraft`. Do not restore recursive root ownership changes. Both importers
reject archive links, special files, path escapes, and non-HTTPS downloads.
`--dry-run` does not apply a pack but can still send a Hermes notification.

A bundled server pack can replace `run.sh` and its libraries. Loader
bootstrap preserves an existing launcher. Quilt requires an existing
`server.jar`. Keep the GraalVM release and archive URL in sync with the
publisher's adjacent `.sha256` file. Reconciliation
does not upgrade their loader versions. Follow the [loader repair procedure](README.md#pack-management)
for a compatible replacement, backup, startup log, and Minecraft status check.
An active systemd process alone does not prove a successful server start.

## Server services and idle controllers

Uses a template unit `minecraft@.service` with
`EnvironmentFile=/etc/minecraft/%i.env` for per-instance JVM heap. Start a server with `systemctl start minecraft@<instance_name>`.
Stop it with `systemctl stop minecraft@<instance_name>`. Automatic
modpack updates run nightly via `minecraft-update.timer` (4 AM local time,
`Persistent=true`, with up to five minutes of random delay), except for vanilla and
`pack_source: manual`. Both disable stale timers. Activating an eligible timer
also requests the update service through its existing `Requires` dependency.

Empty servers pause world ticks after 60 seconds by default. Use native pause
from 1.21.2 onward. Older supported loaders use a checksum-pinned server mod
that the systemd unit restores on startup after pack updates. Check support
and the per-server opt-out in the README before adding an older pack.

BlueMap rendering, Distant Horizons LOD pre-generation, and Chunky real-chunk
generation are optional, independent cron-launched controllers. They use RCON
with an LXC-local generated password, stop or pause work when a player joins,
and resume only while the server is empty. Their inventory controls are
`bluemap_idle_update_*`, `dh_pregen_*`, and `chunky_pregen_*`; the tracked
`servers.yml.example` is the authoritative variable example. The DH
controller supports a one-time chained expansion through
`dh_pregen_followup_radius`.

## Validation

Run Ansible checks from `ansible/` and script checks from the same directory:

```bash
ansible-lint
ansible-playbook site.yml --syntax-check --ask-vault-pass
ansible-playbook tests/idle_pause.yml
bash -n ../update-script/update-modpack.sh
bash -n ../update-script/apply-manual-pack.sh
python3 ../update-script/test_apply_manual_pack.py
python3 -m unittest discover -s ../update-script -p 'test_*.py'
```

Keep archive, privilege-boundary, migration, and updater fixtures aligned with
script changes. These tests do not prove live player connectivity.
