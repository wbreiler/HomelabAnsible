# Hermes event relay

The existing private Nginx proxy accepts HTTPS POSTs on port 9443. It uses the
private-services network allowlist and certificate. The queue listens on
loopback. A dedicated systemd user owns the SQLite database in
`/var/lib/hermes-relay`. Each sender receives the writer URL. Only Hermes
receives the reader key, which also authorizes acknowledgments.

From `proxmox/`, run `ansible-playbook -i PRIVATE_INVENTORY hermes-relay.yml
-e @PRIVATE_VARS --check`. Apply and repeat for a no-change result. The
inventory must place the proxy guest in `hermes_relay`. Provide the guest's
private IPv4 address as `relay_address`, its existing private DNS name as
`relay_hostname`, and the certificate paths used by `local-services.yml`.
Supply two independently generated 64-character hexadecimal secrets under
`relay_keys.writer` and `relay_keys.reader`. Protect the variables file with mode 0600.

Configure each producer with `https://PROXY:9443/events/WRITER`. Native PBS
and PVE webhook targets can store the writer key as a secret named `token`
and reference `{{ secrets.token }}` in the URL. Keep the existing matchers
and body templates. For Speedtest use the Apprise JSON transport. Diun uses
its native webhook provider. Minecraft update announcements are opt-in per server.

Set the Hermes monitor's `relay.url` to `https://PROXY:9443` and store
`relay.reader` in its protected configuration. Apply the
[Hermes monitor playbook](../../truenas/files/hermes/SETUP.md).
A successful producer POST confirms durable queue insertion. Hermes processes
up to 25 events every five minutes. A failed delivery leaves the event pending.
An interrupted acknowledgment can repeat a message. Hermes logs its event ID after acknowledgment.

Check `systemctl is-active hermes-relay` on the proxy. An unauthenticated POST
to `/next` must return HTTP 403. Query the backlog with
`SELECT COUNT(*) FROM events` against `/var/lib/hermes-relay/events.sqlite`.

## Numbered job history and backup retries

The relay retains numbered events for 30 days. Hermes shows the resolution when
available. Detailed lookups include the original alert and producer metadata.
Each configured PVE node polls once a minute.
The relay holds a failed backup notice for up to two minutes to include the
worker's diagnosis. If investigation takes longer, Hermes sends a follow-up.

Give Hermes a separate 64-character hexadecimal `relay_keys.approver` key.
Give each PVE node a unique key in `relay_keys.workers`, indexed by inventory
hostname. Set `relay_schedules` to a mapping of permitted backup job IDs to PBS
storage IDs. From this project, apply `hermes-backup-worker.yml -e @PRIVATE_VARS`
with ansible-playbook. Check `systemctl list-timers hermes-backup-worker.timer`.

Workers read the local task log. Only the latest matching scheduler task can
qualify for a retry. A recognized temporary failure, current snapshot selection,
available destination, and idle backup queue are required. Approval expires six
hours after the event. The worker must act within five minutes of approval.
It reserves the original task before starting one separate systemd unit that runs
vzdump for the failed guests. The retry disables pruning. An uncertain submission
requires manual inspection. Terraform retains ownership of storage and schedules.

## On-demand evidence for Hermes

Set `relay_keys.atm_node` to the game node and `relay_atm_guests` to a mapping
from that node to the ATM10 guest ID. The existing worker polls the local
running-version marker and Minecraft service journal. Only the selected node can
replace its private sample. The relay never enqueues a notification for a sample.

An optional `media_trace` object enables a separate loopback service. Supply the
Hermes reader key, fixed Seerr API v1 base URL, Sonarr, Radarr and SABnzbd base
URLs, and their API keys. Use `url` and `key` in each app object. Deluge uses its
fixed JSON-RPC URL and Web password. Keep the source settings in the protected
variables file. The service returns selected fields and accepts only an optional
numeric Seerr request ID. Download-client credentials stay outside Hermes.
Reapply the relay and game-node worker playbooks. Check `hermes-media-trace` and
test the [four Discord questions](../../truenas/files/hermes/SETUP.md#on-demand-diagnostics).
