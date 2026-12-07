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
