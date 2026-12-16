# Discord bridge for ChatGPT Dot

Terraform retired the guest and its local tunnel connector on 2026-12-15.
See the [retirement record](../../terraform/README.md#retired-guests).
Verify external Cloudflare and Discord settings before reuse. Removing the
guest does not revoke external credentials.

`dotcord.yml` installs DotCord on an existing unprivileged Debian x86-64 guest.
Terraform owns the guest. Ansible verifies its hostname and installs a
checksum-verified Node.js runtime and DotCord build. The build must pass its
tests before systemd can start it.

## Install the inactive service

1. Add the Terraform guest to the `dotcord_guests` group in a private inventory.
2. Run the playbook from `proxmox/`.

```sh
ansible-playbook -i /path/to/private-inventory.yml dotcord.yml --check --diff
ansible-playbook -i /path/to/private-inventory.yml dotcord.yml
```

A fresh installation binds to `127.0.0.1:9294`. Its health endpoint reports
that Discord intake is disabled. It serves no MCP tools in this mode.
Subsequent playbook runs preserve the local configuration and mode files.

## Optional Cloudflare Tunnel

Set `dotcord_cloudflare_tunnel: true` in the private inventory to install the
connector. Create a dedicated remotely managed tunnel in Cloudflare. Store
its connector credential at `/etc/cloudflared/dotcord.token` on the guest,
with root ownership and mode `0600`. The service loads it through systemd.

Route the bridge hostname to `http://127.0.0.1:9294` in Cloudflare. Keep the
catch-all route at `http_status:404`. Set the canonical HTTPS origin in
`/etc/dotcord/config.json` while authentication and intake remain disabled.
Confirm public HTTPS health before linking accounts.

## Link the accounts

1. Create a dedicated Discord bot and a separate Discord OAuth login app.
2. Publish a dedicated HTTPS hostname through a proxy that reaches the guest's loopback listener.
3. Create `/etc/dotcord/config.json` from the [upstream OAuth example][example].
4. Set `DOTCORD_AUTH_ENABLED=1` in `/etc/dotcord/mode.env` and restart the service.
5. Connect the private MCP endpoint to ChatGPT and complete the owner OAuth grant.

Use the exact ChatGPT redirect from the connection settings. Register the
Discord login app redirect at `https://<bridge-host>/oauth/login/discord/callback`.
Keep bot and login credentials, separate state keys, and the callback approval
file in `/etc/dotcord/secrets/`. Each secret file must have mode `0600` and
belong to the `dotcord` service user. Use `/var/lib/dotcord` for the two
separate state directories. Preserve the private database and key pairs when
you back up the guest.

## Verify delivery

Enable `DOTCORD_NETWORK_ENABLED=1` only after the owner and bot identities
match. Restart the service and subscribe the Dot to `discord.message.created`
with audience `owner-dm`. Verify the callback challenge and test a real Discord
DM round trip.

For proactive updates, add `discord:notify` to the owner binding's explicit
scopes and authorize that grant. Ask an assigned Dot task to call
`discord_notify_owner` for a specific update. The tool uses the verified owner
DM. It has no destination parameter. Confirm receipt on a phone with the
desktop offline. Reuse the same notification ID for retries within seven days.
If a send is uncertain, check Discord before you submit a new notification ID.

DotCord does not backfill Discord messages sent during downtime. A healthy
service or an MCP event acknowledgment does not prove that a user received a
reply. Keep Discord notifications active until the delivery tests pass.

[example]: https://github.com/nyxbydesign/DotCord/blob/590939d87415608573389146cba0636415b4a99a/config.oauth.example.json
