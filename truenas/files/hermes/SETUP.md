# Hermes on Erebus

Hermes runs as a TrueNAS app with a private data volume. It sends inference
requests to Magnitude over the lab's HTTPS proxy. Hermes has no published
ports or host mounts. The deployment disables model tools for chat and cron.

## Connect Discord

The home-channel hook treats status labels, job details and diagnostics as display text.
It neutralizes media directives and Discord mentions. Only a standalone owner
command can approve a retry. Quoting that command in a question does not approve it.

1. Create a bot in the [Discord Developer Portal](https://discord.com/developers/applications).
   Enable Message Content Intent. Invite the bot to your server with the
   `bot` and `applications.commands` scopes. Give it the permissions in the
   [Hermes Discord guide](https://hermes-agent.nousresearch.com/docs/user-guide/messaging/discord)
   for a private alert channel. Keep Administrator disabled.
2. Open an SSH session to Erebus and run the wizard. Choose Discord. Paste the
   bot token into the wizard and allowlist your numeric Discord user ID.

   ```sh
   docker exec -it ix-hermes-hermes-1 hermes gateway setup
   ```

3. With Developer Mode enabled in Discord, copy the private channel ID. Set
   the destination and restart the TrueNAS app to load the saved settings.

   ```sh
   docker exec ix-hermes-hermes-1 hermes config set DISCORD_ALLOWED_USERS YOUR_USER_ID
   docker exec ix-hermes-hermes-1 hermes config set DISCORD_HOME_CHANNEL YOUR_CHANNEL_ID
   docker exec ix-hermes-hermes-1 hermes config set DISCORD_AUTO_THREAD false
   midclt call -j app.redeploy hermes >/dev/null
   ```

4. From Erebus, pipe a test message to Hermes. Confirm it arrives on your
   Discord device. Then mention the bot in the private channel to test replies.

   ```sh
   printf '%s\n' 'Hermes notification test from Erebus' |
     docker exec -i ix-hermes-hermes-1 hermes send --to discord
   ```

Hermes uses its Discord home channel when `--to discord` has no channel ID.
Pipe one filtered alert into the same command when a check changes state.
This delivery path can run without an inference request. A Discord connection
alone does not create any monitoring checks.

## Ask for a status report

Ask about the homelab in your own words in the private Discord alert channel.
Ask for detail to see totals by category and all current issues. The configured
Discord user allowlist applies. The home channel accepts requests without an
@mention.

Name one or more services, or ask about a monitored topic such as backups or
storage. The reply shows matching measurements and states when it cannot verify
the question. The home channel uses only monitor data for these replies.
Ask **How are my media services?** for application and HTTPS checks across the media stack.
Ask about **all Minecraft servers** to see every configured Minecraft TCP check.

Each request runs a fresh read-only monitor pass and shows when it finished.
If the pass times out, the reply reports current health as unknown.
The reply uses the monitor directly. The scheduled job manages alert state.
Require `lab_enabled: true` and deploy `hermes-pbs-monitor.yml` after you set
the Discord home channel. The playbook restarts Hermes when the plugin changes.
Verify a status question and a question the monitor cannot answer from your
allowlisted Discord account.

## Homelab alerts

The existing **PBS snapshot freshness** job runs all configured lab checks
every five minutes in Hermes without an inference request. Enable the expanded
checks with `lab_enabled: true` inside `hermes_pbs_monitor`. Run
`pbs_monitor.py --status` to review the expanded checks before you enable them.

| Source | Evidence |
| --- | --- |
| PBS snapshot inventory | Latest usable snapshot for each guest in the tracked backup schedules. Set a two-hour limit for hourly backups and an eight-hour limit for the six-hour schedule. |
| Spot dashboard | PVE node status, CPU at 95%, memory at 90%, expected running LXC count, PBS datastore state, TrueNAS pool health and storage use at 85%. |
| Application observers | Fixed Linux and TrueNAS app self-checks, container health and configured Minecraft status. |
| Private HTTPS | Certificate validation and HTTP response for each selected private route. Set explicit exceptions for endpoints that require authentication. |
| Network services | Private DNS for the proxy name, TCP reachability for the gateway and core switch, and the five Minecraft listeners. |

The optional `relay` object in the protected monitor settings holds the private
HTTPS base URL (`url`) and the relay read credential (`reader`). The scheduled
job delivers queued update and backup events through Hermes. See the
[relay guide](../../../proxmox/docs/hermes-relay.md).

Healthy checks stay quiet. Hermes groups new alerts and recoveries for Discord.
A failed observation source reports that its checks are unknown. It does not
turn every dependent check into a service outage. Snapshot freshness does not
verify a restore, and TCP reachability does not verify Minecraft login.

The protected settings contain a `lab` section for the proxy and dashboard
addresses, expected PVE nodes and running LXC count, and the lists of backup,
application, HTTPS and TCP checks. Update those lists when you provision or
retire services. Omit deliberately stopped services from availability checks.
Preserve scheduled backup checks until the backup policy changes.
Hermes requests health by app name, so omitted apps receive no health probes
from this monitor. Remove a retired app from both the observer list and
its HTTPS check. Add the removed check IDs to `retired_checks` inside
`hermes_pbs_monitor` to suppress any queued notifications for those checks.

Allow only Hermes's observed source address in each app observer. TrueNAS
can see Hermes's Docker bridge address while the Linux observer sees the NAS
LAN address. Verify both addresses after an app network rebuild. Keep the
observer bearer tokens in the protected monitor settings.

The monitor queries the existing PBS HTTPS proxy at its private LAN address.
It verifies the PBS hostname and TLS certificate before sending the token.
Use a dedicated PBS API user and token with `DatastoreAudit` on the selected
namespace. Set propagation to false on both grants. Keep the token, proxy
address, hostname, datastore, namespace, guest ID and threshold in protected
extra vars under `hermes_pbs_monitor`.

Run from `truenas/`. Install the files, verify the live snapshot, and run
the labeled Discord test before you enable the schedule.

```sh
ansible-playbook playbooks/hermes-pbs-monitor.yml -e @artifacts/hermes-pbs-monitor.json --check
ansible-playbook playbooks/hermes-pbs-monitor.yml -e @artifacts/hermes-pbs-monitor.json -e truenas_allow_changes=true --tags files
```

On Erebus:

```sh
docker exec --user hermes ix-hermes-hermes-1 /opt/hermes/.venv/bin/python /opt/data/scripts/pbs_monitor.py --status
docker exec --user hermes ix-hermes-hermes-1 /opt/hermes/.venv/bin/python /opt/data/scripts/pbs_monitor.py --test-discord
```

Apply the playbook without `--tags files` to register the schedule.
Repeat the apply and check for `changed=0`. Use `hermes cron list` and
`hermes cron runs JOB_ID` inside the container to check execution.
`hermes cron pause JOB_ID` pauses the monitor.

The volume's `/opt/data/pbs-monitor/incidents.jsonl` records transitions
and Discord acceptance. If delivery fails, the next run retries the pending
event. For a stale backup, check the guest's scheduled backup tasks in
Proxmox and the guest's snapshots in PBS. For a failed query, check the
private proxy route and the read-only token first.

Hermes runs on the home network. Site-wide power or Internet outages need a
separate offsite watcher to deliver an alert.

## Deploy or reapply

Use the existing TrueNAS inventory. Back up the TrueNAS configuration.
Pass the protected Magnitude variables file and set `hermes_model` to the
exact model ID from Magnitude. Keep the token in the Hermes data volume.

```sh
ansible-playbook playbooks/hermes.yml -e @artifacts/magnitude-vars.json -e hermes_model=MODEL_ID --check
ansible-playbook playbooks/hermes.yml -e @artifacts/magnitude-vars.json -e hermes_model=MODEL_ID -e truenas_allow_changes=true
```

Repeat the apply and check for `changed=0`. From Erebus, send a local
inference test before you enable Discord:

```sh
docker exec ix-hermes-hermes-1 hermes chat --provider custom:magnitude -Q -q 'Reply with exactly HERMES_READY.'
```

## Ask about a job

Send **What happened with job #7?** in the configured home channel. Hermes
retrieves the retained outcome. Ask **Show details for job #7** for the original
alert, investigation history, and producer fields. If the worker proposes
a retry, the configured owner can send **Approve retry for #7**. Hermes reports
the result through the same channel. Each approval applies to one numbered job.

Set `relay.owner_id` to the owner's numeric Discord ID as a string. Set
`relay.approver` to the relay's matching approval key. Protect both with the
existing monitor settings and apply the monitor playbook with `--tags files`.
See the [relay and worker guide](../../../proxmox/docs/hermes-relay.md#numbered-job-history-and-backup-retries).

## On-demand diagnostics

Ask in the allowlisted home channel. These questions use fixed read operations.
The scheduled alert job never invokes them.

| Question | Sources |
| --- | --- |
| Why can’t someone join ATM10? | Public SRV and address records via Google DNS, an external Java server-list probe via mcstatus.io, and the running pack file ID and last 30 minutes of server login/disconnect events. Add “at 9:15 am” to match server-local time within two minutes. |
| What changed before Plex went down? | Seven days of recorded Plex check transitions and update notices, available Docker lifecycle events, current health, and up to one hour of filtered Plex storage errors. Times establish event order. |
| Could I restore ATM10 today? | Local and offsite guest snapshots, verification results, and manually accepted restore tests. Use a monitored guest name or ID. |
| Why is this download stuck? | Sonarr/Radarr queue summaries and recent Seerr request IDs. Ask “Trace download request #172” for its library record, queue/import state, and linked SABnzbd or Deluge job where available. |

Set the protected monitor's `diagnostics` object with `atm_host`, `timezone`,
`offsite_store`, and `pack_files` (verified running file IDs mapped to pack
versions). A new file ID without a known release shows as unknown. Public probes
receive only the configured public hostname and can return cached results.
Minecraft server-list success does not test a full modded login.
The Atlas sample contains timestamps and categories. Player names and chat stay on the guest.

Grant the existing PBS monitor user and its token `DatastoreAudit` on the same
guest namespace of the offsite datastore with propagation disabled. Use the
existing TLS-verified PBS proxy. Restore tests require a separate isolated
recovery and an application check. After those succeed, record acceptance
from the Erebus CLI. Replace TYPE and ID with the original monitored guest.

```sh
docker exec --user hermes ix-hermes-hermes-1 /opt/hermes/.venv/bin/python /opt/data/scripts/on_demand.py --record-tested-restore TYPE ID
```

Apply the [private relay and worker](../../../proxmox/docs/hermes-relay.md), the
TrueNAS app observer, and the Hermes monitor files. Verify each example through
the installed home-channel hook. The Plex timeline and media trace report gaps
when upstream logs or queue entries are unavailable.
