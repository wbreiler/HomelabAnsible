# AGENTS.md

Guidance for `terraform/` and its Proxmox module. Follow the repository's
[root guidance](../AGENTS.md) and [deployment guide](README.md).
Run Terraform and module tests from `terraform/proxmox/`.

## Ownership and state

Terraform owns guest creation, hardware, boot declarations, backup jobs, HA
policy, the PVE-to-PBS connection, and cached media. Ansible configures hosts
and existing guest software. Do not move these resource owners into Ansible.
Atlas runs standalone. Check the [cutover notes](README.md#active-state-owner) before any plan. Do not restore HA. The IP-tag service retains tags.

`proxmox/main.tf` pins Terraform and the Proxmox provider and enables TLS
verification. Preserve the provider lockfile. Review version and checksum
changes together. On macOS, follow the README's verified Keychain procedure
instead of disabling TLS verification.

The [Nash Cloud runner](../console/README.md#automation) is a separate local backend
only for newly allocated dashboard slots. Never include HCP settings in its root or
manage those slots from HCP. Keep private runner.json available for controller reservations.

The dedicated controller owns the two locked states. See [active state owner](README.md#active-state-owner).
Use console/nash for reviewed resizes. HCP is a frozen recovery copy.
Keep it locked in Local mode. Do not run old HCP deployment commands,
bypass locking, or assume ignored Mac declarations are current. Use the configured SSH agent and
public key selectors. Keep API credentials in the protected local environment.
The discovery token and the scoped infrastructure token have different purposes.

Real guests, platform policy, and the cloud backend live in ignored
`*.local.tf` files. Profiles, `.env`, variable files, plans, state snapshots,
logs, and artifacts are private. Never print them wholesale or commit them.
Save plans with the ignored `.tfplan` extension. Git is not a state backup.
Follow the [recovery rehearsal](README.md#terraform-recovery-rehearsal) in
isolation. Keep the recovery key separate. A rehearsal does not authorize
a backend switch, state push or apply.

## Code map

| Path under `proxmox/` | Purpose |
| --- | --- |
| `main.tf`, `platform.tf`, `pilot.tf` | Provider/discovery, sensitive PBS input, and bounded pilot definitions |
| `iso.tf`, `pxe.tf`, `debian-install.tf`, `iso-install.tf` | Pinned media and installation resources |
| `scripts/deploy_guest.py` | Validated profile, VMID allocation, guarded plans, and application handoff |
| `scripts/pxe_install.py`, `scripts/iso_install.py` | PXE publication, retained ISO construction, and installed-guest verification |
| `*.tftest.hcl`, `tests/` | Mock-provider and local Python regression checks |

## Guest workflow

Check the [retired guest record](README.md#retired-guests) before reusing old
deployment notes. For current datastore IDs, media content types, and ownership
rules, follow the [Erebus storage guide](README.md#erebus-storage).
VM 134 previously belonged to LANCache and Vex. Exclude both retired guests
when reconciling an older recovery copy. Verify any new owner separately.

`scripts/deploy_guest.py PROFILE` applies infrastructure and runs Ansible.
It is not a diagnostic command. Use it only within an authorized deployment.
For a preview, use `python3 scripts/deploy_guest.py PROFILE --plan-only`.
For a [shared controller preview](../console/README.md#shared-workflows), use
`python3 scripts/deploy_guest.py NAME.profile.json --nash` with an explicit VMID.
This submits only the preview. Apply requires separate approval in Nash Cloud.
The preview still reads live state and creates protected local artifacts.
It restores temporary definition edits and does not apply or run Ansible.

- Supported applications are Cobalt, Gatus, Apt-Cacher NG, LibreSpeed, the Spot dashboard, Nash Cloud, and Shlink. The workflow
  supports Debian LXCs and Debian/Ubuntu PXE VMs with UEFI and Secure Boot.
  The PXE service must exist before library publication or guest deployment.
  Preserve legacy ISO inputs and caches. PXE does not authorize their deletion.
  Ubuntu PXE needs at least 8 GiB RAM. Retire automatic entries only after
  installed-system verification. Re-arm them only for a reviewed new VM creation.
  The lower-level ISO installer also supports Fedora. Do not conflate them.
- VMID allocation checks the live cluster, ignored Minecraft definitions,
  and retained installation inputs. Preserve their reservations. Check IP
  allocation separately because a failed SSH probe does not prove an address is free.
- Preserve profile validation, the plan allowlist, global/per-guest locks,
  and the scoped ACL grant. The LXC bootstrap permits only the verified
  stopped guest's nesting setup followed by a power-only start plan.
- A repeat run can resume application configuration. It must reject hardware
  changes, replacements, deletion, missing managed guests, or unrelated guests.
  Preserve failed-run definitions and evidence. Do not destroy a failed guest automatically.
- Application variables belong in a protected `app_vars_file`. Keep the
  application prefix allowlist and reject transport overrides. New applications
  require a guest-targeted Ansible entry point, tests, and documentation.

## Adoption and recovery safeguards

The independent observer uses `proxmox/offsite-observer.tf.example` and its
existing console installer, documented in `../proxmox/docs/offsite-observer.md`.
Keep nesting absent and default to console-only administration. Explicitly
authorized SSH requires a source-restricted rule in its Terraform-owned firewall
and key-only guest authentication. Follow the deployment guide's optional SSH
procedure. Review creation of only its guest/firewall,
then a power-only start plan. Do not route it through the SSH/nesting bootstrap
or bypass its separate application activation gates.

Read the [adoption notes](README.md#existing-guest-adoption) before importing
resources. Preserve imported disk settings, MAC identities, privilege modes,
HA ignores, tags, and raw LXC passthrough snapshots. The provider does not
represent every native field. Import alone does not prove disaster recovery.

Back up state and native configuration before adoption. Require import-only
plans with `no-op` resource actions. Apply only the reviewed saved plan, then
require a no-change plan and compare the resulting native configuration.

Preserve `prevent_destroy`. Removing a resource block removes that protection.
Do not remove definitions as routine cleanup. Guest/disk deletion requires
explicit authorization for those targets and a reviewed removal plan.
Preserve original ISO files, recovery media, credentials, and backup contents.
Keep the retired DotCord definition and its lifecycle override outside the
active module. Check live VMID ownership before any recovery.
The historical resource counts and VM 108 records are not current inventory.

For a Zipline host bind mount, follow the [in-place attachment procedure](README.md#read-only-zipline-bind-mount). Preserve the replacement guard.

## Validation

Use the pinned tools and existing provider installation. From `proxmox/`:

```sh
terraform fmt -check
terraform validate
terraform test
python3 -m unittest discover -s tests -p 'test_*.py' -v
git diff --check
```

Python installer tests require `xorriso` and use generated fixtures. Terraform
tests use mock providers. Initialization can download providers or require HCP
authentication, even with `-backend=false`. Do not describe it as offline.
Keep completed imports outside the active module, as the README specifies.

For changes to the application handoff, also validate the affected Proxmox
Ansible entry point from `../../proxmox/`. After an authorized live run,
verify guest identity, application health, and Terraform convergence separately.

For a new SSD LANCache deployment, use the lower-level installation map with its optional
cache disk. Keep the rebuildable data disk out of backup and replication.
See the [guest deployment guide](../proxmox/docs/lancache.md).
For an installed PXE VM, use `runtime_node_name` for a reviewed migration.
For an already moved VM, verify its destination before using `runtime_migrate = false`.
Keep runtime_tags defaults equal to each module’s original labels. Retain
the durable tag ignore and all media lifecycle rules. Only a temporary
single-guest review may include manually requested tag changes.
Keep runtime_* fields outside installer triggers, including boot policy and
disk growth. Preserve installation-time values. Keep pilot and router runtime
settings independent of current power, firewall and network configuration.
Preserve disk-first defaults. Limit runtime_boot_order to the original two
devices and require a single in-place VM update for reviewed reordering. Ignore only
controller paths, never the guest key contents or whole installer specification.
Preserve the installation-origin `node_name`, UUID, and retired PXE entry.
For a cache pinned to local SSD storage, preserve its strict single-node HA
rule and disabled automatic rebalancing. Register a new HA resource as
`ignored` until its rule exists, then activate it with a separate reviewed plan.

Check identity as well as VMID before restoring profiles. Never restore the
stale Qwen binding over Nash Cloud or drop retained installer media when
excluding retired guests from the private configuration.

For offline agent preparation follow [HCP agent staging](README.md#hcp-agent-staging).
Use a separate TF_DATA_DIR and no backend. Never upload the checkout, alter
workspace execution or bypass installer replacement checks during local validation.
The December 19 agent trial was a one-time exception. Get fresh approval before
another workspace switch, package upload or temporary write-capable ACL grant.
