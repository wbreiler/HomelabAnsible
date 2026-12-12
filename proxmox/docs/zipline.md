# Screenshot uploads

`https://i.wbreiler.com/<random-name>.png` serves the uploaded image directly.
Uploads require a Zipline API token. Image URLs are public and have no default
expiration. Anyone with a link can view it. Cloudflare caches eligible images.
The dashboard is at https://i.wbreiler.com/dashboard.

## Ansible

Enable `install_zipline: true` in local variables. From `proxmox/`:

```sh
ansible-playbook site.yml --tags zipline -e install_zipline=true --ask-vault-pass
```

The role pins the Zipline, PostgreSQL, and nginx images by digest. It preserves the PostgreSQL
and upload directories, the application secret, and administrator credentials.
Existing data is never deleted. Check mode validates configuration but skips
container operations. Back up `/var/lib/zipline` and `/opt/zipline` together.
Review database migrations before changing either pinned image.

Terraform manages the guest's root disk. The role locates the existing guest
by hostname before configuring Zipline.
The first administrator is `wbreiler`. Its password is generated inside the
container at `/opt/zipline/admin.json`, mode 0600. No default password exists.
The backend stays on the private Docker bridge. The role verifies the owner's password
and database role before starting guest ingress. The guest nginx listener denies
the setup route and forwards other requests to Zipline. NPM keeps its existing
backend port. Initial adoption needs the current password in the protected local
file. A password that passes Zipline's first MFA step suffices for this check.
Subsequent runs verify the saved account ID and database role. Back up
`/opt/zipline/verified-owner` with the database. A mismatch requires review of
the restored database and account before enabling ingress.

Guest nginx limits password and TOTP requests to 10 per minute per connecting
address. It permits five excess requests immediately and returns HTTP 429
above that burst. Clients behind the same reverse proxy share the limit.
File transfers do not consume this allowance. Run the local ingress test in
[the test guide](../tests/README.md) before changing the policy.

Use the dashboard to upload videos and other files up to 512 MiB each.
For files over 25 MiB, the dashboard sends 25 MiB chunks through the proxy.
The proxy limits each request to 26 MiB, including multipart overhead.
Active HTML, JavaScript, and SVG content is refused.

## Public ingress

DNS is a proxied Cloudflare A record for `i.wbreiler.com` using the existing
public ingress address. The existing NPM container terminates HTTPS.
The role does not manage Cloudflare DNS or issue certificates.

Before setting `zipline_manage_proxy: true`, issue its certificate inside NPM:

```sh
certbot certonly --non-interactive --agree-tos --email YOUR_EMAIL \
  --webroot -w /data/letsencrypt-acme-challenge \
  --cert-name homelab-zipline -d i.wbreiler.com
```

An HTTP server for this hostname must first expose the existing ACME challenge
location. The role installs `/etc/nginx/conf.d/homelab-zipline.conf`, validates
Nginx, restores its previous file if validation fails, and reloads Nginx.
After certificate issuance, reconcile ingress from `proxmox/`:

```sh
ansible-playbook site.yml --tags zipline -e install_zipline=true \
  -e zipline_manage_proxy=true --ask-vault-pass
```

It resolves the current application address on each run. Its proxy defaults
identify NPM as VMID 101 on Prometheus. Keep the application DHCP lease stable
or rerun the role after an address change.

The proxy buffers larger uploads in `/tmp/nginx/body`. The role creates this
directory with a systemd-tmpfiles rule and excludes `/tmp/nginx` from age-based
cleanup. Without it, larger screenshots return HTTP 500 while small images work.

Certbot's existing timer renews the certificate. A deploy hook at
`/etc/letsencrypt/renewal-hooks/deploy/reload-nginx` validates and reloads Nginx.
This standalone configuration is outside NPM's proxy-host dashboard.
Public image paths must remain accessible without Cloudflare Access login.
Cloudflare Browser Integrity Check remains enabled. The Mac uploader sends
a descriptive User-Agent. A test with Discord's User-Agent returned the image.

## Mac

The installed Quick Action is **Upload Screenshot**. Its assigned shortcut is
**Control + Option + Command + U**. Select a region. The action uploads the
image and copies its extensionless direct URL to the clipboard. Escape cancels the action.
macOS can request screen capture permission on first use.

The client is installed at `~/.local/bin/screenshot-upload`, with its token
at `~/.config/zipline/token`, mode 0600. Administrator credentials are in
`~/.config/zipline/admin.json`, mode 0600. Do not share either file.
The client uses Apple's Python 3, screenshot tool, clipboard tool, and
notification tool. No extra Python packages are required.

If the shortcut does not appear immediately, open System Settings > Keyboard
> Keyboard Shortcuts > Services > General and enable **Upload Screenshot**.
The Automator source is `files/zipline/Upload Screenshot.workflow`.

## ShareX

Import `~/Downloads/Zipline.sxcu` on Windows. This file contains your token.
In ShareX, select **Destinations > Image uploader > Custom image uploader**
and select **i.wbreiler.com**. Enable **Upload image to host** and
**Copy URL to clipboard** under **After capture tasks**.

You can regenerate the configuration from Zipline's user settings generator.
The uploader posts multipart field `file` to `/api/upload`. Its Authorization
header contains the API token. The returned URL is `{json:files[0].url}`.

## Verification

```sh
python3 tests/test_zipline_client.py
python3 tests/test_zipline_shared_clips.py
node roles/zipline/files/discord-preview.cjs --self-test
ansible-lint
ansible-playbook -i tests/test-inventory.yml site.yml --syntax-check
```

Live verification checked login, upload, public HTTP 200 with `image/png`,
matching image bytes, denied anonymous uploads, and repeat-run convergence.
Actual Discord rendering, Windows ShareX operation, and the Mac capture
shortcut require user interaction and remain unverified.

## Publish a clip from the NAS

With `zipline_clips_start_timer: false`, automatic publication is disabled. Adding files to Shared does not publish
them. Existing links and their RAM previews remain available. Moving an
existing source out of Shared no longer triggers automatic record cleanup.
Delete its record in Zipline to withdraw the link while publication is disabled.

The workflow below applies when the publisher is enabled or run manually.

Move a finished clip into the SMB share's **Shared** folder or one of its subfolders.
A move within the same share keeps the media on the NAS. The publisher scans
every five seconds and waits until the file identity, size, and modification
time stay stable for ten seconds. Publication waits for a configured snapshot containing matching bytes.
The preview worker then prepares each eligible clip in sequence. It appears in Zipline when its Discord preview is ready. Open
**Shared clips** in the Zipline dashboard to copy the public link. MP4, M4V, MOV, WebM, and MKV are eligible.
Zipline mirrors the directory hierarchy, including empty folders. For example,
`Shared/Overwatch` appears under **Shared clips → Overwatch**. Hidden entries
and symbolic links are excluded. Browser playback depends on the codecs.

The publisher sends UTF-8 text as hexadecimal digits in SQL batches through standard input.
PostgreSQL decodes the text. File sizes must be positive integers within the PostgreSQL `bigint` range.
Test with `python3 tests/test_zipline_shared_clips.py` from `proxmox/`.

For Discord, paste the clip's public viewer URL (`/view/<filename>`) in a
message. The copied public clip link also opens this viewer. The publishing
account stores the rich-card appearance in its native Zipline **Viewing Files**
settings. These settings apply to existing and future viewer links:

- Enable **View Routes** and **Embed**. Disable **Media-only link preview**.
- Set **Embed Site Name** to `Will Image Vault` and **Embed Color** to `#8B5CF6`.
- Set **Embed Title** to
  `{file.originalName::exists["{file.originalName::title}"||"{file.name::title}"]}`.
- Leave **Embed Description** empty.

The title capitalizes the first letter of the original filename, with the
stored name as a fallback.
The viewer includes the video URL and, when available, a JPEG thumbnail in
its Open Graph metadata. Discord controls the final card layout. Paste a new
viewer URL with a fresh query string after changing the settings to test it
without reusing a previously cached card.
The guest blocks `.env` and `.git` path components before forwarding requests.
The guest disables MIME sniffing and sets a sandbox policy on `/raw/` responses.
The `/raw/` URL serves the media itself. The proxy preserves direct PNG
responses for the 16-character screenshot URLs used by the Mac and ShareX.

The Shared publisher automatically prepares a full-duration 1080p60 H.264/AAC
preview for every supported clip, including subfolders. Portrait and other
aspect ratios retain their proportions with padding. Copy the ordinary
dashboard URL after the file appears. The viewer advertises the ready MP4.
The original remains available from the viewer and its raw URL.

The worker reads only retained, read-only NFS snapshot mounts with `nosymfollow`. A separate
read-only catalog lists only settled files and published records. It has no
Zipline credentials. Completed previews and temporary encoding output stay in
a private tmpfs. Container swap is disabled. The cache rebuilds after a worker
or guest restart, so existing links can need preparation time after a restart.
The original Overwatch clip took about 80 seconds to prepare on this guest.

The guest has 8 GiB RAM. Completed previews share a 6 GiB RAM budget,
with at most 128 MiB per clip. This fits at least 48 maximum-size previews.
The current 14 Mbps video ceiling and 160 kbps audio fit at full target
bitrate for about 68 seconds. Longer clips reduce bitrate to fit the limit.
Adding clips keeps the quality setting fixed. At capacity, new clips wait for
space and the worker logs the full-cache condition. The worker encodes one clip
at a time and retries failures after one minute. View its
status with `docker compose --project-directory /opt/zipline logs discord-preview`.
Every preview download checks anonymous access with Zipline. Withdrawal removes
the catalog entry and releases the corresponding RAM file on the next worker
scan. The encoder cancels work for withdrawn files.

Move a clip out of Shared to withdraw it. The next scan removes its Zipline
record. Deleting a file in Zipline leaves the NAS file intact and suppresses
republication until a scan observes removal or a change. Anyone who already
downloaded the clip can keep their copy.

### Retention and migration

The publisher reads the live Shared directory to detect opt-in and withdrawal.
Zipline serves originals from retained ZFS snapshots. The preview worker reads
those same snapshots. An SMB writer can replace the live file without changing
the bytes behind an existing link. A later publication of the replacement gets
a new ID. The guest stores metadata, a thumbnail and a symlink for each published
clip. Preview encodes stay in RAM.

The NAS storage administrator owns snapshot retention. Use a dedicated,
uniquely named snapshot of the dataset that contains Shared. Apply a ZFS hold
for as long as any links reference that snapshot. Keep each version name and
export fixed. A backup snapshot with an expiration policy is unsuitable.
The publisher never creates, releases, or deletes snapshots. A hold can increase
space usage as source files change. [TrueNAS snapshot holds](https://www.truenas.com/docs/scale/datasets/snapshots/managesnapshots/)

Before applying the role, back up the database, uploads metadata, and
`/opt/zipline` together. Review the retained clips before migration. Legacy
records contain file identity, size, and timestamps. They contain no historical
content hash. The migration can prove that today's bytes match the retained
version. It cannot establish what an older URL served in the past.

1. Export only the retained snapshot's Shared subdirectory over read-only NFS
   to the cluster nodes. Verify on the NAS that Shared's parent is the actual
   ZFS dataset mountpoint. Keep the existing live Shared export for the publisher.
   Confirm the NAS supports direct mounting of the explicit snapshot path.
   The ordinary Shared export alone does not grant snapshot access.
2. Set `zipline_clips_export` and `zipline_clips_snapshot_exports` in the private
   Proxmox variables. Use the version-to-export mapping in
   [the tracked example](../group_vars/proxmox_cluster.yml.example).
   Run `ansible-playbook zipline-clips-storage.yml --ask-vault-pass` from
   `proxmox/`. This mounts and verifies storage on each cluster node.
3. In the existing Terraform guest definition, retain the live bind and add
   one read-only, shared bind per version. Map
   `/mnt/bindmounts/zipline-snapshots/<version>` on the host to
   `/srv/zipline-media/snapshots/<version>` in the guest. Preserve the same
   paths on every HA node. Follow the [bind mount procedure](../../terraform/README.md#read-only-zipline-bind-mount).
4. Run `ansible-playbook zipline-clips.yml --ask-vault-pass` from `proxmox/`.
   Select the intended timer setting first. The play verifies legacy sources,
   briefly stops affected services for conversion, and retains names and file
   IDs. It migrates existing links even with the timer disabled. Clips without
   a matching retained version block the legacy migration. Investigate the
   specific mismatch and rerun with the correct retained version.
5. Verify a saved viewer URL, raw byte range and preview against an existing clip.
   Test replacement and withdrawal with a disposable file. An edit to the live
   file must never appear under the old URL. The timer or a manual scan handles
   withdrawal. After a service restart, the preview can take time to rebuild.

With manual publication, start `zipline-shared-clips.service` inside the guest
only when a scan is intended. To publish a later clip, provide a matching
retained snapshot and apply the storage, guest bind and application changes.
Never remove a snapshot or its mount while a publisher entry or retained backup
still needs it. Restore snapshots and mounts together with the database, uploads
metadata and `/opt/zipline/shared-clips.json`. If migration stops after cutover
starts, restore the required mounts and rerun the play. Keep the backend on
snapshot-only storage during recovery.
