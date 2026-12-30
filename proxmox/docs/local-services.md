# Local DNS and private HTTPS services

`local-services.yml` configures port-free HTTPS URLs on the existing Nginx
Proxy Manager guest. `files/local_dns.py` creates persistent A records through
the UniFi Network integration API. It does not edit generated dnsmasq files,
controller databases, DHCP, routing, public DNS, or router port forwards.

## Local configuration

Keep the real route list in ignored `group_vars/proxmox_cluster.yml`:

```yaml
local_services_proxy_vmid: 101
local_services_certificate: /etc/letsencrypt/live/example/fullchain.pem
local_services_certificate_key: /etc/letsencrypt/live/example/privkey.pem
local_services_routes:
  - name: spoolman.example.com
    address: 192.0.2.20
    port: 7912
```

For a separate application on an existing private DNS name, add an entry to
`local_services_alt_tls_routes` with `name`, `address`, `port`, and a dedicated
`listen_port` of 1024 or higher. The listener uses the same wildcard certificate
and private ingress rules. It preserves the port in the upstream Host header
and strips cookies from the shared hostname.

The default proxy node is `atlas`. If the guest moves, pass
`-e local_services_proxy_node=HOST` when running the playbook. Ansible selects
the host before it loads host group variables. Terraform still owns the guest. These commands only
configure software in an existing, running guest.

Use an existing certificate that covers every name. The live deployment uses
NPM's existing wildcard certificate and its existing renewal process. Its
private key stays on the proxy. Never create conflicting NPM UI host entries
for these names. Ansible owns `/etc/nginx/conf.d/homelab-local-services.conf`.

TrueNAS API connections require HTTPS through to the appliance. Set both
`scheme: https` and `require_tls_upstream: true` on its route, with the
appliance's HTTPS port. TrueNAS can revoke an API key received over an HTTP
upstream even when the client used HTTPS to reach the proxy. The explicit
requirement makes the playbook reject an accidental HTTP downgrade.

Keep the matching DNS records in ignored `local-services.dns.json`:

```json
[
  {"domain": "spoolman.example.com", "ipv4Address": "192.0.2.10"},
  {"domain": "librespeed.home.arpa", "ipv4Address": "192.0.2.30"}
]
```

The proxy-backed records point to the proxy address. LibreSpeed points directly
to its HTTP guest, so a proxy cannot distort the bandwidth result. Verify live
guest addresses and their DHCP reservations before future changes.

## Apply

Run from `proxmox/`. First review and install the HTTPS routes:

```sh
ansible-playbook local-services.yml --check --diff
ansible-playbook local-services.yml
ansible-playbook local-services.yml
```

The first run compares the rendered configuration without modifying the guest.
An actual update validates Nginx before reload and restores the previous file
if validation or reload fails. A second successful run must report no changes.

Create an API key in UniFi Network's **Settings → Control Plane → Integrations**.
Store it in a local file with mode `0600`. Authenticate the gateway's SSH host
key before use. Review the proposed DNS additions first:

```sh
python3 files/local_dns.py \
  --ssh-target root@GATEWAY_ADDRESS \
  --identity-file ~/.ssh/cluster.pub \
  --key-file /private/tmp/homelab-unifi-api-key \
  --records local-services.dns.json
```

Repeat with `--apply` to create missing records. The script reads every existing
policy before writing. Conflicting names fail without replacement. Unrelated
records stay intact. Successful writes print their IDs for recovery. A partial
API failure leaves already-created records intact; rerun to add the remainder.
Repeat the command to verify `create: []` and the saved policies. Keep its output
outside Git because it contains the deployment's actual record names and IDs.

The key travels through SSH stdin, never argv. API requests run against gateway
loopback. SSH authenticates and encrypts the network connection; loopback TLS
does not require a publicly trusted gateway certificate. No key is saved on the
gateway. Remove the temporary local key file when finished.

## Kin public HTTPS

After the [Kin origin checks](../README.md#kin-genealogy-deployment), add
one entry in the ignored `local_services_routes` list using the actual hostname
and guest address. Leave this flag off for every other service.

```yaml
  - name: genealogy.example.com
    address: 192.0.2.20
    port: 8080
    public_kin: true
```

The proxy checks the owner and family authentication challenges from the
proxy guest before applying the template. Public HTTP redirects to HTTPS.
The owner signs in at `/` and relatives sign in at `/family`. Both `/mcp`
and the existing `/kin/mcp` require a private peer and a Kin bearer token.
Manage public DNS separately with the existing proxied ingress address.

Check the installed routes from the proxy guest using
`python3 verify_local_services_ingress.py --kin-host genealogy.example.com`
with the real hostname. Also check the public DNS endpoint from outside split
DNS. Expect 401 with distinct Basic realms for both logins and 404 for
both MCP paths, `/found/`, `/records/` and `/research.html`.

## Verify

Use `dig @GATEWAY_ADDRESS NAME +short` and `curl -I https://NAME/` from a LAN
client. A successful HTTP response must also pass normal certificate validation.
Check the app's login and interactive functions in your own browser.

Except for the Kin browser routes, the route admission rule uses `$realip_remote_addr`, the actual connection peer.
It allows private IPv4, Tailscale IPv4, and loopback sources. Public IPv4 and
non-loopback IPv6 sources receive HTTP 403, even with forged forwarding headers.
This rule applies to both HTTP and HTTPS. Public DNS absence alone is not the
access control. Any upstream NAT that hides a public client behind a private
source would need separate enforcement.

`tests/verify_local_services_ingress.py` tests the installed configuration in an
isolated Linux network namespace. Run it as root inside the proxy guest. It
replaces only upstream responses and logs in a temporary configuration. It
tests every listener for private HTTPS, redirects, and the expected public
policy with and without forged private forwarding headers. Production Nginx stays up.

The private proxy and Zipline guest return 404 for `.env` and `.git` path
components, including nested files and dot suffixes such as `.env.local`.
Keep private files outside web roots. The isolated test checks each HTTPS
port and preserves Git clone URLs, ACME challenges and OpenID discovery.

```sh
python3 -m unittest discover -s tests -p test_local_dns.py
ansible-lint
```

Clients must use UniFi DNS, directly or through a resolver that forwards these
names to it. Browser secure DNS or an unrelated VPN resolver can bypass local
records. If you redeploy LANCache, point its upstream resolver at UniFi DNS
so clients can still resolve these names. These proxy routes cover web services.

The ignored `local-services.urls.md` contains links for the current deployment.
The HTTP `graf-nash` compatibility route remains owned by `centralized_logging`.

## Tailscale split DNS

LAN clients use UniFi DNS. Remote clients use the same records through the
Tailscale subnet router. The router must advertise routes to both the UniFi
resolver and the private proxy. Verify access from outside the LAN.

1. In Tailscale DNS settings, add a custom nameserver for the UniFi resolver.
   Enable **Restrict to domain** and enter the base domain without `*.`.
   Leave the global override off. The current rule excludes exit node use.
2. Enable **Use Tailscale DNS** on the client. Check `tailscale dns status`
   for the restricted route.
3. Compare `dig @"$resolver" "$host" A +short` with `tailscale dns query "$host"`.
   Use a configured private hostname. Also check a public name in the same zone.
4. On macOS, check `dscacheutil -q host -a name "$host"` and open the HTTPS
   URL in the browser. A successful direct DNS query alone does not test the
   system resolver. An HTTP 502 from the private proxy calls for a check of
   the backend address and port.

To reverse the change, remove only the restricted nameserver for this domain.
Keep the UniFi records for LAN users.

## Application links and integrations

Use the canonical HTTPS name for dashboard links, Pocket ID launch URLs,
OIDC callbacks, and application integration URLs. Update both sides of an
OIDC callback together. Preserve its path, client ID, and client secret.
For integrations with separate fields, set the hostname, port `443`, and TLS.
Preserve API keys, indexer paths, library selections, and download categories.

Test name resolution and certificate validation from the calling application.
A working browser link does not prove that a container uses the local resolver.
TrueNAS apps inherit the appliance resolver unless explicitly configured.
Any appliance DNS change needs the approval and backup required by
[`truenas/AGENTS.md`](../../truenas/AGENTS.md).

Back up saved settings before migration. Use each application's connection test
before saving, then read the settings again and test the live dashboard.
Keep deployment backups and reports outside Git. A Pocket ID callback change
also needs a browser login check by the user.

Proxy upstreams, bind addresses, network inventory, and loopback health checks
retain their infrastructure addresses. A proxy upstream must not use its own
public-facing service name, because that name resolves back to the proxy.

## Recovery

The prior proxy file, when present, is saved as
`/etc/nginx/conf.d/homelab-local-services.conf.previous`. Restore it, run `nginx -t`,
then run `nginx -s reload`. To retire a newly added route, remove only its entry
from the local desired list and rerun the playbook. Delete its matching DNS
policy in UniFi after reviewing the recorded policy ID. The DNS helper never
deletes or silently overwrites policies.

## Nash Cloud retirement

Atlas retired CTs 109 and 136 on 2026-12-25. Keep the dashboard route, host
workers and queue offline. Use the [Mac Terraform workflow](../../terraform/README.md#active-state-owner).
