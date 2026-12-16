# Agent Guidance

## Purpose

This repository manages the complete desired configuration of the TrueNAS host
`erebus` with Ansible. Prefer supported TrueNAS middleware APIs over direct
edits to the appliance filesystem or database.

## Safety Rules

- Read `README.md` before changing playbooks or operating the live host.
- Prefer `playbooks/audit.yml` for desired-state drift checks. It enables the
  roles' audit-only paths and does not reconcile detected drift.
- TrueNAS 27 removes the legacy REST API. This project uses `midclt`, the
  supported JSON-RPC 2.0 WebSocket API client, over SSH. Do not replace it with
  `/api/v2.0` calls; audit any new external integration before upgrading. Preserve version selection
  for SMB and container configuration in both discovery and desired-state audits.
- Discovery must be read-only. Store sanitized discovery output under
  `artifacts/`; `playbooks/discover.yml` writes the ignored, mode-`0600`
  `artifacts/erebus-raw.json`. Never commit secrets, tokens, password hashes,
  private keys, raw discovery, or raw configuration databases.
- Never modify the TrueNAS boot pool, data pools, datasets, network interfaces,
  default route, SSH service, or the account used by Ansible unless the user
  explicitly approves that exact change.
- Treat pool, dataset, snapshot, replication, encryption, ACL, network, and
  account deletions as destructive. Require explicit approval immediately
  before applying them.
- Do not infer that an object missing from desired state should be deleted.
  Deletion requires an explicit `state: absent` entry and user approval.
- Keep secrets in Ansible Vault or environment variables. Commit only examples
  and variable names.
- Send secret-bearing API payloads through stdin with `no_log: true`. Keep
  application configuration queries and mutation results out of logs and argv.
  Preserve the protected-input pattern in the entity and configuration roles.
- Back up the TrueNAS configuration before the first mutating run and before
  high-risk changes. `playbooks/backup.yml` exports secret material and root
  authorized keys to an ignored mode-`0600` artifact; treat that archive as a
  credential-bearing file and review its dated paths before reuse.
- Wait for the buffered configuration job before reading its URL. Keep both
  export paths fail-closed. Use the [helper-only procedure](files/cloud-backup/SETUP.md#configuration-export-helper)
  to update preparation without reconciling cloud credentials or schedules.
- Apply one configuration domain at a time, validate live health, and run it a
  second time to prove `changed=0`.

## Repository Conventions

- For Tdarr AV1 changes, keep the flow code in
  [files/tdarr](files/tdarr/SETUP.md). Test HDR metadata before widening the
  CUDA decode path. Back up the affected flows and update them through the
  Tdarr API.

- Local inventory belongs in ignored `inventory/hosts.yml`; keep only the
  sanitized `inventory/hosts.yml.example` tracked.
- Global gates belong in ignored `group_vars/truenas.yml`. Appliance desired
  state and Vault data belong in the matching ignored
  `inventory/host_vars/<host>/desired_state.yml` and `vault.yml`. Keep their
  sanitized `*.yml.example` templates tracked.
- Reusable API logic belongs in `roles/`.
- Read-only inventory tooling belongs in `playbooks/discover.yml`.
- Read-only desired-state auditing belongs in `playbooks/audit.yml`.
- The main convergence entry point is `site.yml`.
- `site.yml` requires `truenas_allow_changes=true`. Explicit deletions also
  require `truenas_allow_destructive_changes=true`; interface and other
  management-access changes require
  `truenas_allow_management_access_changes=true`.
- `playbooks/cleanup_legacy.yml` is a narrowly scoped, destructive migration
  playbook, not a general convergence entry point. Do not broaden or rerun its
  scope without verifying every target and obtaining explicit approval.
- Use fully qualified Ansible collection names.
- Give every task a descriptive name and tag it by configuration domain.
- Current convergence tags include `configuration`, `entities`, `system`,
  `security`, `shares`, `access`, `services`, `storage`, `network`,
  `schedules`, `identity`, and `apps`. Use the narrowest applicable tag set for
  reviewed runs.
- Prefer assertions that fail safely over permissive defaults.
- Network reconciliation stages interface changes with automatic rollback,
  confirms connectivity, and checks them in. Do not bypass that sequence.

## Application and backup workflows

Keep the original Cobalt deployment on Erebus during [PVE staging](../proxmox/docs/cobalt.md).
The zImPatrick build belongs to the PVE guest only.

Lidarr, spotDL, Pinchflat, Threadfin, and FastChannels are retired on Erebus.
Their scoped playbooks remain for reference. Preserve the downloaded media,
appdata, and the Tdarr YouTube library.

- `playbooks/apps-startup.yml` owns the Apps boot recovery hook. Keep the
  legacy hook out of `truenas_initshutdown_scripts` to avoid conflicting writes.
  See [Apps after a power outage](README.md#apps-after-a-power-outage).

- Use the scoped playbooks under `playbooks/` for custom apps. Inspect their
  own gates before invocation. A `site.yml` tag does not deploy every custom app.
- `playbooks/magnitude.yml` owns the Magnitude app. Preserve its image digest,
  loopback listener, read-only model mount, and protected network key.
  For private HTTPS, publish the app only on the selected private address
  and allow the proxy hostname explicitly.
  Keep local inference behind the shared GPU queue. Verify a real completion before changing clients. See the
  [Magnitude guide](files/magnitude/SETUP.md).
- `playbooks/transcribe.yml` owns the CUDA Whisper worker. Preserve per-job consent for OpenAI audio uploads and the private queue. See the [worker guide](files/transcribe/README.md).
- `playbooks/transcript-editor.yml` owns the private HTTPS editor and paired upload queue. Preserve proxy and login throttling, decoded audio limits, queue quotas, and the rolling cloud budget. Keep source recordings read-only and edits scoped to their jobs. Generate OpenAI summaries only on request from the saved transcript. Its GPU dashboard reads the unprivileged sampler’s metrics snapshot. Keep model credentials and chat storage out of the editor’s telemetry mount.
- `playbooks/transcript-notify.yml` owns the separate Discord completion notifier. Keep the outgoing ping generic and the webhook in its private file mount.
- Use `playbooks/gpu-dashboard.yml` for sampler and graph changes during active transcriptions. It updates the dashboard assets independently of the workers.
- Keep the four [on-demand diagnostics](files/hermes/SETUP.md#on-demand-diagnostics) separate from scheduled alerts.

- The Hermes home-channel hook handles numbered job lookups and owner-only backup retry approvals. See the [job guide](files/hermes/SETUP.md#ask-about-a-job). Keep external text inert in Discord replies. Test with `python3 -B -m unittest discover -s files/hermes` from `truenas/`.

- `playbooks/hermes.yml` owns the separate Hermes app. Use the private
  Magnitude HTTPS endpoint. Keep inbound ports, host mounts, and model
  tools disabled. See the [Discord guide](files/hermes/SETUP.md).
- `playbooks/hermes-pbs-monitor.yml` owns the Hermes lab monitoring
  job. Preserve the namespace-scoped metadata token, TLS checks, and
  retryable incident log. Keep the inventories and observer access current.
  Discord status replies run a fresh read-only monitor pass. Keep the reply
  hook limited to the allowlisted Discord home channel and model tools disabled.
  Keep media service aliases aligned with the monitored app and HTTPS inventories.
  Test with simulated events before schedule changes.
- Keep spotDL behind the private proxy and authenticate all queue and session routes.
  Review its version-checked web launcher with each image update. Preserve
  the server-controlled download directory and verify a real download.
- `playbooks/cloud-backup.yml` configures native encrypted backup tasks and
  preparation scripts. The sequential runner owns the nightly cron schedule.
  Preserve exclusions, 30-version retention, and the initial-success gate.
  See `files/cloud-backup/SETUP.md` and `RESTORE.md` in that directory.
- Keep the retired IDrive `system-config` task out of the role and runner.
  Preserve historical backups and the separate local export playbook.
- Appdata preparation now generates a metadata-only media catalog before
  SQLite copies. Keep atomic publication and failure propagation. Media contents
  remain excluded. Catalog restoration does not restore movies or music.
- LANCache uses a dedicated macvlan address, manager worker routing, and a
  fixed private dashboard address. Preserve the local DNS forwarding path and
  network reservations. See `files/lancache/SETUP.md` before any network change.
- FastChannels requires `fastchannels_public_base_url` with an HTTPS origin.
  Authenticate management routes and restrict playback exceptions to the configured
  media clients. The HTTPS proxy must overwrite the client address header.
  Threadfin uses the canonical playlist/XMLTV links. Proxy/DNS ownership remains
  in `../proxmox/docs/local-services.md`. TrueNAS API proxy upstreams require TLS.

- `playbooks/netdata.yml` manages only the separate `homelab-netdata` app and
  its own directories under existing appdata. Never replace the appliance's
  Netdata service. Preserve image pins, loopback binding, and explicit streaming
  destinations. The Docker socket is privileged even with a read-only mount.
  See [Ask the lab](../proxmox/docs/netdata.md) for the model's narrower tool scope.

- `playbooks/app-observer.yml` uses an explicitly approved Docker socket
  collector for fixed health and filtered log reads. A read-only mount does not
  restrict Docker API methods. Preserve the bounded routes, source-IP and token
  checks, non-root container, image digest, and diagnostic filtering. Never
  expose Docker operations or app credentials to the model. See
  [application observations](../proxmox/docs/app-observer.md).

- `playbooks/spot-dashboard-access.yml` owns only the dedicated dashboard
  account. Keep the two forced commands, source restriction, and exact sudo
  permission for the pool query. Use the protected backup and check-mode
  procedure in the [monitoring account guide](README.md#echo-spot-monitoring-account).

For Zipline clips, export only the opt-in `Shared` directory read-only to the cluster nodes. Keep its containing SMB share out of the publisher. See [the publishing guide](../proxmox/docs/zipline.md#publish-a-clip-from-the-nas).

## Validation

Run, at minimum:

```sh
ANSIBLE_LOCAL_TEMP=/tmp/ansible-truenas-local \
ANSIBLE_REMOTE_TEMP=/tmp/ansible-truenas-remote \
ansible-lint

ANSIBLE_LOCAL_TEMP=/tmp/ansible-truenas-local \
ANSIBLE_REMOTE_TEMP=/tmp/ansible-truenas-remote \
ansible-playbook --syntax-check site.yml

git diff --check
```

For credential transport or configuration backup changes, run
`python3 tests/test_secret_transport.py`. For backup preparation changes, run
`python3 roles/truenas_cloud_backup/files/test_prepare.py`.
These checks use fixtures, not live appliance state.

For any live change, first use `--check` where the underlying TrueNAS API
operation supports a meaningful check mode. Then apply only the selected tags,
verify services and storage health, and perform a second run expecting
`changed=0`.

Syntax checks use the ignored local inventory and variables. If they have not
been created from the tracked examples, report that prerequisite instead of
weakening inventory, authentication, or host-key checking.

Keep `lancache_hosting: proxmox` after the Proxmox LANCache retirement.
Both TrueNAS deployment playbooks use this guard to prevent address reuse.
Review the [LANCache deployment guide](files/lancache/SETUP.md) before changing it.
