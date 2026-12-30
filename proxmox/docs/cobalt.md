# Native Cobalt guest

The PVE release uses [zImPatrick/cobalt 11.8](https://github.com/zImPatrick/cobalt/tree/b560379b4991b8cd7ff7f17f324a19a7cc207239).
The [Erebus deployment](../../truenas/files/cobalt/SETUP.md) uses imputnet 11.7.1.
Keep both releases separate. Staging does not change ingress or deploy a guest.

Terraform provisions an unprivileged x86-64 Debian 13 LXC with `app: cobalt`.
The [guest playbook](../cobalt-guests.yml) runs the API and helper under
separate systemd dynamic users. Nginx serves the web build on port 9001.
The API uses port 9000. The helper listens on loopback port 4416.
The API sets `LIBC=musl` so node-gyp-build selects the Alpine runtime’s
matching isolated-vm binary on Debian. The API uses production mode and disables Pino logs. The helper discards output.

## Build the PVE release

Use a Linux amd64 BuildKit builder. The guest needs no Docker runtime.
The [Dockerfile](../files/cobalt/Dockerfile) verifies the source archive and
pins the Node image. It supplies the Git metadata that version-info reads.
The [patch](../files/cobalt/compat.patch) sends JSON to the session helper,
selects the session client for ordinary non-HLS requests without subtitles,
and preserves the browser cache fix at `/_libav-v2`. The fork includes the HLS
MIME fix. Keep the [Nginx mapping](../../truenas/files/cobalt/nginx.conf).

Run from the repository root. Set WEB_HOST to the public web hostname
and WEB_DEFAULT_API to the HTTPS API origin with a trailing slash.
Use a protected output directory outside the build context.

```sh
umask 077
docker buildx build --platform linux/amd64 \
  --build-arg WEB_HOST="$WEB_HOST" --build-arg WEB_DEFAULT_API="$WEB_DEFAULT_API" \
  --output "type=tar,dest=$OUT/pve.tar" proxmox/files/cobalt
python3 proxmox/files/cobalt/stage.py "$BASE" "$OUT/pve.tar" "$OUT/release"
```

Set BASE to the original private staging directory. It must contain the
original candidate.profile.json, app-vars.json, session.tgz and session-runtime.tgz.
Keep the original protected API environment file at its absolute path.
Preserve Turnstile, JWT, CORS and `YOUTUBE_SESSION_SERVER=http://127.0.0.1:4416/`.
The script writes a private API environment file for PVE with
`YOUTUBE_SESSION_INNERTUBE_CLIENT=IOS`. MWEB returned formats without URLs
for the test clip on 11.8. Keep the original Erebus file unchanged.
The staging script verifies both helper hashes and creates a new release directory.
It records five SHA-256 digests and points the new profile at that manifest.
Use a fresh destination for each attempt. Preserve the tested archives for recovery.

The [offline test](../files/cobalt/smoke.mjs) checks API and web metadata
and anonymous rejection with dummy credentials. The build also runs FFmpeg.
For upgrades, review the source, update the archive checksum and commit in
the Dockerfile and guest assertion, then check the patch and version tests.

## Deploy and verify

1. Check the static address and live guest inventory. Use the new profile with the
   [guest workflow](../../terraform/README.md#create-a-guest-and-install-its-application).
   Review the creation-only preview before any apply.
2. Check the API, frontend, helper and anonymous rejection. Repeat Ansible and require
   `changed=0`. Confirm the browser loads LibAV modules as JavaScript.
3. Record both proxy upstreams. Change only their addresses after approval.
   Preserve TLS, hostnames and authentication.
4. Complete Turnstile in a browser. Test YouTube video and audio, Reddit,
   Instagram and X GIF processing. Decode the downloaded media with FFmpeg.
5. If acceptance fails, restore both proxy upstreams to Erebus.
   Keep the original deployment available until acceptance passes.

## Directory API key

Keep the private controller file at `truenas/artifacts/cobalt-secrets/keys.json`
relative to the repository root. Use mode 0700 for its directory and 0600
for the file. Restore it from secure storage before a new deployment.
Use a lowercase UUIDv4 as the JSON property name. Its value is
`{"name":"cobalt.directory","limit":60}`. Omit allowedServices to inherit
enabled services. Replace the UUID to rotate the key. Never commit the file.

From proxmox/, verify the inventory, guest hostname and SSH socket first.
Apply key changes twice and require changed=0 on the second run.

```sh
ansible-playbook -i ../terraform/proxmox/artifacts/cobalt-local/inventory.yml cobalt-guests.yml --limit cobalt_nash --tags cobalt_keys -e @../truenas/artifacts/cobalt-fork/release-ios/app-vars.json
```

Systemd copies /etc/cobalt-keys.json into the API credential directory at
startup. A key change restarts only cobalt-api. The play checks anonymous
rejection and expects error.api.link.missing for an authenticated empty
request. Test a directory URL over HTTPS separately. A successful request
does not verify browser Turnstile completion or media playback.
