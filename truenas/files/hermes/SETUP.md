# Hermes on Erebus

Hermes runs as a TrueNAS app with a private data volume. It sends inference
requests to Magnitude over the lab's HTTPS proxy. Hermes has no published
ports or host mounts. The deployment disables model tools for chat and cron.

## Connect Discord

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

## PBS snapshot alerts

The **PBS snapshot freshness** job runs every five minutes in Hermes without
an inference request. It monitors the Nginx Proxy Manager container's backup.
The backup job runs every six hours. Hermes alerts at eight hours, on a failed
PBS query, and when a fresh snapshot resolves the incident. Healthy checks
stay quiet. Snapshot freshness does not verify a restore.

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
