# FastChannels on Erebus

The [playbook](../../playbooks/fastchannels.yml) pins FastChannels v5.6.0.
Its data and Android keys remain in the existing appdata directories.
The ingress container owns port 5523 on the existing private address.
Only the private HTTPS proxy can access that listener.

## Prepare private ingress

1. Set `fastchannels_public_base_url` to the private HTTPS origin in the ignored host variables.
2. Set `fastchannels_proxy_address` to the actual IPv4 peer address of the HTTPS proxy.
3. Set `fastchannels_media_clients` to the source addresses of Threadfin and other intended playback clients as observed by that proxy. Use dedicated client addresses. A shared NAT address grants the playback exception to every client behind it.
4. Configure the HTTPS proxy to **overwrite** `X-Real-IP` with its TCP client address. Preserve the Host and Authorization headers. Keep the upstream and proxy-to-app network private.
5. Generate an operator password verifier with the interactive `openssl passwd -6` prompt. Save the verifier as `vault_fastchannels_operator_hash` in the encrypted host vault. Use a separate password for each service.

The ingress requests the operator password on management pages, API calls, and new routes. Listed media clients can read the Plex native playlist, guide, playback routes, and generated artwork without sending credentials. The allowlist applies only to GET and HEAD. See the [Threadfin guide](../threadfin/SETUP.md) for the existing feed URLs.

## Deploy and verify

From `truenas/`, back up the configuration. Supply the protected host variables and normal vault credential when running the scoped playbook.

```sh
ansible-playbook playbooks/fastchannels.yml --check --diff
ansible-playbook playbooks/fastchannels.yml -e truenas_allow_changes=true
ansible-playbook playbooks/fastchannels.yml -e truenas_allow_changes=true
```

Require `changed=0` on the second apply. From an ordinary client, check that the direct upstream rejects access and both HTTPS `/admin/` and `/api/feeds` return 401 without credentials. Sign in as `operator` to configure sources and feeds. Verify that Threadfin can refresh its M3U and XMLTV inputs and play a mapped channel. If other playback formats are needed, review their exact routes before adding exceptions.
