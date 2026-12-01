# Shlink

Shlink uses a dedicated Debian 13 guest with PostgreSQL, PHP FPM, and nginx.
Use the checksum-pinned Shlink server and web client. PostgreSQL authenticates
the Shlink service account through a local socket. The database lives in
`/var/lib/postgresql` on the guest disk.

## Deploy

1. Create a private profile from `terraform/proxmox/guest-lxc.profile.json.example`.
   Set `app` to `shlink` and enter an allocated static address.
2. Set `app_vars_file` to the path of a private JSON file with these values:

   ```json
   {
     "shlink_domain": "links.example.com",
     "shlink_web_domain": "links-admin.example.com",
     "shlink_proxy_address": "192.0.2.10"
   }
   ```

3. Run `python3 scripts/deploy_guest.py shlink.profile.json --plan-only`
   from `terraform/proxmox/`. Review the creation plan.
4. Run the same command without `--plan-only` to provision the guest and
   install Shlink.
5. Use [local services](local-services.md) to configure private HTTPS and DNS.
   Point the short domain to the guest on port 8080. Point the web client
   domain to the same guest on port 8081. Set both records to the proxy IP.

The guest listeners accept requests from the proxy and loopback. The short
domain root redirects to the web client. The two HTTPS names must match
the values in the application variables.

## Connect the web client

Run this command as root on the guest in a private terminal:

```sh
cd /opt/shlink/shlink5.1.9_php8.4_dist
runuser -u shlink -- php bin/cli api-key:generate
```

Save the key in your password manager. Open the web client and select
**Add a server**. Enter the short domain's full HTTPS URL and the API key.
The client stores its connection settings in that browser. Create a link and
open it to verify the redirect. Never include the key in `servers.json`.

## Verify and maintain

Check `https://links.example.com/rest/health` for HTTP 200 and a `pass`
status. Open the web client through its HTTPS name. An unauthenticated
request to `/rest/v3/short-urls` on the short domain must return HTTP 401.

Reapply the same profile to verify Terraform and Ansible convergence.
For upgrades, back up the guest and PostgreSQL data first. Review new
server and client versions with their SHA-256 checksums. The role extracts
each version into its own directory and runs the database migrations before
it reloads nginx. Restore the database and matching application release
together if an upgrade changed the database schema.
