# AnsibleTrueNAS

[Cloud backup restore guide](files/cloud-backup/RESTORE.md)

Erebus retired all IDrive tasks and the nightly schedule on 2026-12-16.
Use `playbooks/backup.yml` for protected local configuration exports.

Ansible-managed desired state for the TrueNAS host `erebus`.

[ISO web server](files/iso-server/SETUP.md): a deployed read-only custom app
with a dedicated macvlan address. HTTP, Proxmox downloads, and repeat-run
idempotency passed verification.

## Zipline shared clips

An ordinary `Shared` directory inside the Clips SMB share is the opt-in
publication boundary. Its NFS export is read-only and restricted to the
Proxmox nodes. Keep the Clips share root private. Historical Clips snapshots may contain the media. See the [publishing guide](../proxmox/docs/zipline.md#publish-a-clip-from-the-nas).

## Netdata collector

The separate `homelab-netdata` custom app streams host and container resource
metrics to the local Netdata parent. It leaves built-in reporting intact.
Use `playbooks/netdata.yml` with `-e @group_vars/truenas.yml` and the normal
mutation gate. Read the [deployment and permission guide](../proxmox/docs/netdata.md)
for storage, Docker socket permissions, backup, and verification requirements.

## Magnitude inference

Magnitude runs as a private TrueNAS app on Erebus. It uses the NVIDIA GPU
and reads existing GGUF files in place. Access it through the private HTTPS
proxy or an SSH tunnel. See the [deployment and access guide](files/magnitude/SETUP.md).

Upload long recordings to the [transcription worker](files/transcribe/README.md) for speaker labels, timestamps, and Magnitude notes. Jobs continue on Erebus after the Mac disconnects. Use the [browser editor](files/transcribe/README.md#edit-a-recording-in-your-browser) to submit both transcriptions, compare passages, and export a merged transcript.

## Hermes Agent

Home-channel status replies display media directives and Discord mentions as plain text.

Ask Cairn about Minecraft joins, Plex incidents, restore evidence, and download requests. See [on-demand diagnostics](files/hermes/SETUP.md#on-demand-diagnostics).

Ask about a numbered job in Discord. See [job history and retry approvals](files/hermes/SETUP.md#ask-about-a-job).

Hermes runs on Erebus and uses Magnitude for inference. Its script-only lab
monitor sends host, storage, backup and service alerts to Discord. Ask
**How's my homelab?** or **How's Plex?** in the alert channel. See the
[Hermes and Discord guide](files/hermes/SETUP.md) for setup, media and Minecraft status questions, and verification.

## Application observations

`playbooks/app-observer.yml` deploys the separate, explicitly approved
`homelab-app-observer` app. It reads fixed Docker health/log endpoints and app
self-checks. The Docker socket remains privileged. Read the
[permission and deployment guide](../proxmox/docs/app-observer.md) before use.

## Echo Spot monitoring account

`playbooks/spot-dashboard-access.yml` creates a dedicated account for
pool health and NVIDIA utilization. Each public key accepts connections
from the dashboard LXC only. One key runs `midclt call pool.query` through
an exact sudo rule. The other key runs a fixed `nvidia-smi` query as the
unprivileged account. OpenSSH disables interactive shells, forwarding,
and other commands for both keys.

Back up the TrueNAS configuration first. Provide `spot_dashboard_access`
in a protected extra-vars file with `source`, an existing `home_parent`,
`pool_key`, and `gpu_key`. Run the access playbook with `--check`, then
apply with `truenas_allow_changes=true`. The account gets a private home
directory under `home_parent`. See the [dashboard guest setup](../proxmox/files/spot-dashboard/README.md#dedicated-ssh-access-from-the-lxc).

## Target

| Setting | Value |
| --- | --- |
| Address | `10.10.10.7` |
| SSH port | `2747` |
| SSH user | `root` |
| Verified release (2026-10-29) | TrueNAS Community Edition `25.10.7` |
| Authentication | SSH key via the configured local SSH agent |

The exact platform and release are verified by read-only discovery rather than
assumed from the reported product name. The 25.10.7 update retained the 25.10.4
boot environment and a protected configuration backup for recovery.

Post-restart checks passed for both pools, the GPU, all 13 applications, and
eight NFS mounts across three clients. The LANCache dashboard now uses a fixed
private address to prevent a startup collision with the cache.

### Apps after a power outage

`playbooks/apps-startup.yml` owns the Apps POSTINIT hook. Use the backup
playbook first, then preview with `--check --diff` and apply with
`-e truenas_allow_changes=true`. The script lives in a root-only directory
on the configured Apps pool. POSTINIT starts a transient systemd service.
It waits up to one hour for native Apps startup and the default link. It
retries the specific link failure using the existing pool configuration.
If Deluge failed to join its VPN network namespace, the script waits for a
healthy VPN before starting Deluge once. Stopped apps stay stopped.

Check `journalctl -b -u homelab-apps-startup` and `midclt call docker.status`.
To disable automatic recovery, disable this POSTINIT entry in TrueNAS.
Recheck the middleware start method when upgrading from TrueNAS 25.10.

### TrueNAS 27 API compatibility

TrueNAS 27 removes the legacy REST API. This project does not use REST
`/api/v2.0` endpoints: all middleware operations run through `midclt` over SSH.
TrueNAS documents `midclt` as the command-line client for its supported,
versioned JSON-RPC 2.0 WebSocket API, so this Ansible integration does not need
a transport migration before upgrading. Audit other clients and dashboards
separately. Migrate external REST callers before the TrueNAS 27 upgrade.

The configuration role selects the SMB and container settings for the running
version. Existing 25.10 inventories can retain `enable_smb1` and
`virt.global.config`. On 27, the role translates these to `minimum_protocol`
and `lxc.config` with `preferred_pool`. Discovery selects the matching methods.

## Project Status

Read-only discovery and the desired-state model were completed on 2026-07-18.
A protected configuration backup was captured before the approved cleanup.
The complete convergence playbook subsequently passed twice with
`ok=283`, `changed=0`, and no failures.

The repository provides these management paths:

- audits singleton system settings and service enablement for drift;
- models the datasets listed in the local desired-state file;
- manages desired SMB shares and NFS exports, plus explicit
  `state: absent` guards for the removed legacy shares;
- models the network interfaces listed in local desired state;
- reconciles NTP servers, cron jobs, init scripts, snapshot tasks, and pool
  scrub schedules;
- models the local non-built-in accounts without their non-retrievable
  passwords;
- models Docker settings and catalog apps, with separate playbooks for custom
  applications;
- idempotently reconciles singleton settings, service enablement, storage,
  sharing, identity, applications, network interfaces, and schedules;
- never deletes objects merely because they are absent from desired state.

A read-only check on 2026-10-02 found one healthy ONLINE data pool (`gaia`),
28 dataset entries, three SMB shares, seven NFS exports, and four interface
entries. Nine apps were RUNNING: `plex`, `sabnzbd`, `tdarr`, `lancache`,
`threadfin`, `fastchannels`, `spotdl`, `lidarr`, and `cobalt`. `ollama` was absent.
These observations do not establish that the older local desired-state file
matches every current object. Audit and review that file before convergence.

The explicitly approved disabled legacy shares and periodic snapshot task
under `/mnt/pool` are recorded with `state: absent`. Running the audit checks
for accidental recreation; this repository does not schedule that audit.

The former `bldrbackup` home was replaced with the managed
`gaia/backups/storage-bldr-1` dataset. Existing SSH/password settings were
preserved, and ownership/mode converge to UID `3003`, GID `3004`, and `0700`.

Mutation remains deliberately disabled by default. Each run must opt in with
`truenas_allow_changes=true`; destructive changes and management-access
changes have separate gates.

The July 18 configuration backup was recorded as the ignored mode-`0600` artifact
`artifacts/erebus-config-2026-07-18.tar`. It includes the configuration
database, secret seed, and administrator/root authorized keys and must be
handled as a credential-bearing file.

## Design

TrueNAS is an appliance. This project therefore uses Ansible as the
orchestrator while managing supported TrueNAS middleware APIs, rather than
editing generated configuration files or the internal configuration database.

The workflow is:

1. Discover the current configuration without changing the host.
2. Sanitize and review the inventory.
3. Encode each configuration domain as explicit desired state.
4. Back up the TrueNAS configuration.
5. Apply and validate one domain at a time.
6. Re-run each domain and require idempotent `changed=0` results.

High-risk operations—storage deletion, ACL replacement, network changes,
account removal, encryption changes, and changes that could remove management
access—remain explicitly gated.

## Authentication

The public key selector is `~/.ssh/erebus.pub`. Its private key stays in the
configured SSH agent. The Mac profiles select 1Password when its socket exists
and otherwise preserve the default or forwarded agent. Do not copy private
keys or API credentials into this repository.

Follow the [persistent SSH procedure](../AGENTS.md#persistent-ssh-sessions) on
the first connection. Use port `2747`, user `root`, and the public key selector
above. The TrueNAS private IP is `10.10.10.7`. Use Tailscale by default, or
verify a LAN route to that IP if the work could interrupt Tailscale.

## Local Configuration

The tracked repository contains examples only. Create the ignored local
configuration before running Ansible:

```sh
cp inventory/hosts.yml.example inventory/hosts.yml
cp group_vars/truenas.yml.example group_vars/truenas.yml
mkdir -p inventory/host_vars/nas1
cp inventory/host_vars/nas1/desired_state.yml.example \
  inventory/host_vars/nas1/desired_state.yml
cp inventory/host_vars/nas1/vault.yml.example \
  inventory/host_vars/nas1/vault.yml
```

Rename the example inventory host and matching `host_vars` directory as needed.
Populate `desired_state.yml` from reviewed discovery output and encrypt
`vault.yml` before adding credentials. These generated `.yml` files are ignored
so appliance addresses, datasets, shares, accounts, and application settings
remain local.

## Layout

```text
.
├── AGENTS.md
├── README.md
├── ansible.cfg
├── inventory/                      # Ignored local inventory + tracked examples
├── group_vars/                     # Ignored local variables + tracked examples
├── inventory/host_vars/            # Ignored desired state/Vault + examples
├── playbooks/
├── roles/
├── artifacts/
└── site.yml
```

## Commands

Run commands from this directory so `ansible.cfg` supplies the ignored local
inventory, roles, filter plugins, and SSH settings. Its control path matches
the user's SSH configuration, allowing Ansible to reuse an already approved
agent-authenticated connection.

Verify socket reuse before running Ansible. If the SSH agent requires an
interactive prompt, use a terminal to create the master.

Run read-only discovery:

```sh
ansible-playbook playbooks/discover.yml
```

Run the read-only desired-state audit:

```sh
ansible-playbook playbooks/audit.yml
```

The audit reports modeled drift and verifies desired datasets, shares, and
applications, including explicitly absent SMB/NFS shares. It does not prove
that unmodeled live objects are safe or intended, and it never deletes them.

Before mutation, inspect `playbooks/backup.yml`. Supply fresh remote and local
paths for the reviewed run, then create the credential-bearing backup. Both
paths must be new files in protected directories. The playbook refuses to
replace an existing file or symlink.

```sh
ansible-playbook playbooks/backup.yml \
  -e truenas_backup_remote_path=/tmp/erebus-config-YYYYMMDD-HHMMSS.tar \
  -e truenas_backup_local_path="$PWD/artifacts/erebus-config-YYYYMMDD-HHMMSS.tar"
```

Replace `YYYYMMDD-HHMMSS` with a fresh timestamp. The playbook retains a dated
default path, so do not rely on that default for a new backup. Its helper
keeps the temporary download URL out of process arguments, publishes mode-`0600`
files without overwrite, and removes temporary transfer files.

On TrueNAS 27, both export helpers wait for the buffered `config.save` job
before reading the download. They reject archives with a missing or empty
database or secret seed. Check the resulting database with SQLite
`PRAGMA integrity_check` before a pool upgrade. A configuration export
cannot reverse a ZFS feature upgrade.

Mutation through `site.yml` is blocked by default. It requires
`truenas_allow_changes=true` and a reviewed backup:

```sh
ansible-playbook site.yml -e truenas_allow_changes=true
```

Add `-e truenas_allow_destructive_changes=true` only for reviewed explicit
`state: absent` entries. Network and other management-access changes separately
require `-e truenas_allow_management_access_changes=true`.

Give each singleton a single domain in its `tag` field. Preview that domain
with `--check --tags <domain>` and the same approval gates. A domain can
select both singleton and entity tasks. Read queries still run in check mode.
Use `python3 tests/test_convergence.py` for offline checks with fake middleware.

Appliance-generated certificates, built-in privileges, Docker-generated
networks, and credential-backed keychain/cloud/alert objects are discovered but
not recreated as ordinary cleartext entities. Credential-backed reconciliation
is completed only after populating and encrypting `vault.yml`.

## Safety

Read [AGENTS.md](AGENTS.md) before operating on the live host. In particular:

- Discovery is read-only.
- Absence from desired state never implies deletion.
- Secrets and raw TrueNAS databases are never committed.
- A configuration backup precedes mutation.
- Destructive and management-access changes require explicit approval.

See [REVIEW.md](REVIEW.md) for notable reliability and security observations
from discovery. They are documented rather than silently changed.

## Validation

The project uses `/tmp` for Ansible temporary files during static validation:

```sh
ANSIBLE_LOCAL_TEMP=/tmp/ansible-truenas-local \
ANSIBLE_REMOTE_TEMP=/tmp/ansible-truenas-remote \
ansible-lint

ANSIBLE_LOCAL_TEMP=/tmp/ansible-truenas-local \
ANSIBLE_REMOTE_TEMP=/tmp/ansible-truenas-remote \
ansible-playbook --syntax-check site.yml
```

Syntax validation requires the ignored local inventory and variables created
from the tracked examples. Do not weaken authentication or host-key checking
to make it pass.

## Application guides

Erebus retired Lidarr, spotDL, Pinchflat, Threadfin, and FastChannels on
2026-12-11. Their guides below describe the former deployments. The music
collections, YouTube archive, and appdata directories are retained.

- [Retired IDrive e2 backups](files/cloud-backup/SETUP.md) documents the
  former exclusions, SQLite copies and metadata-only media catalog.

- [YouTube archive](files/pinchflat/SETUP.md) — Pinchflat, a video dataset under
  Archive, and a dedicated Tdarr AV1 library.

- [Deluge with ProtonVPN](files/deluge/SETUP.md) — local torrent storage,
  isolated VPN networking, NAT-PMP synchronization, and arr access.

- [Proxmox shared storage](../terraform/README.md#erebus-storage) covers the
  Erebus iSCSI target for guest disks and the separate NFS export for ISOs and
  CT templates. The [ISO web server](files/iso-server/SETUP.md) serves the HTTP source.
- [LANCache](files/lancache/SETUP.md) documents the retained NAS workflow. The
  [Proxmox LANCache guest](../proxmox/docs/lancache.md) was retired on 2026-12-02.
  Keep the TrueNAS deployment guard in place until an explicit redeployment.

- [FastChannels](files/fastchannels/SETUP.md) — channel aggregator with dedicated
  appdata, operator authentication, and scoped access for private playback clients.

- [Threadfin](files/threadfin/SETUP.md) — FastChannels tuner bridge for Plex.

- [spotDL](files/spotdl/SETUP.md) — scoped Spotify downloader with an authenticated private HTTPS interface.

- [Lidarr](files/lidarr/SETUP.md) — scoped music-library application deployment.

- [Tdarr on the RTX 5050](files/tdarr/SETUP.md) — single-container internal-node setup,
  AV1 NVENC flow, HDR safeguards, and staged validation.

- [Cobalt downloader](files/cobalt/SETUP.md) — original Erebus app. See the
  [PVE guide](../proxmox/docs/cobalt.md) for the separate zImPatrick build.
