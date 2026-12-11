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

Automatic publication is disabled in the current deployment
(`zipline_clips_start_timer: false`). Adding files to Shared does not publish
them. Existing links and their RAM previews remain available. Moving an
existing source out of Shared no longer triggers automatic record cleanup.
Delete its record in Zipline to withdraw the link while publication is disabled.

The workflow below applies when the publisher is enabled or run manually.

Move a finished clip into the SMB share's **Shared** folder or one of its subfolders.
A move within the same share keeps the media on the NAS. The publisher scans
every five seconds and waits until the file identity, size, and modification
time stay stable for ten seconds. The preview worker then prepares each new clip
in sequence. It appears in Zipline when its Discord preview is ready. Open
**Shared clips** in the Zipline dashboard to copy the public link. MP4, M4V, MOV, WebM, and MKV are eligible.
Zipline mirrors the directory hierarchy, including empty folders. For example,
`Shared/Overwatch` appears under **Shared clips → Overwatch**. Hidden entries
and symbolic links are excluded. Browser playback depends on the codecs.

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
The `/raw/` URL serves the media itself. The proxy preserves direct PNG
responses for the 16-character screenshot URLs used by the Mac and ShareX.

The Shared publisher automatically prepares a full-duration 1080p60 H.264/AAC
preview for every supported clip, including subfolders. Portrait and other
aspect ratios retain their proportions with padding. Copy the ordinary
dashboard URL after the file appears. The viewer advertises the ready MP4.
The original remains available from the viewer and its raw URL.

The worker uses the existing read-only, no-symlink-follow NFS mount. A separate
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

The raw URL follows the source path. A writer can replace the clip behind an
existing public link, even when the timer is off. Limit write access to trusted
publishers. A permanent fix requires a retained immutable copy or snapshot.
To preserve no-copy publication, export a read-only snapshot view of Shared and
retain each snapshot for the lifetime of its links. The current NFS export
only exposes the live Shared directory. Before changing the publisher, decide
the snapshot location, retention owner, and migration of existing links.

The guest stores a small JPEG preview, a symlink, and metadata. The original
video remains on Erebus and does not go through the HTTP upload limit.
The publisher uses the Zipline 4.8 file, folder, and thumbnail tables. Test
registration, seeking, and withdrawal after schema changes. Preserve
`/opt/zipline/shared-clips.json` with the Zipline database and uploads.

For deployment, create an ordinary Shared directory on the SMB filesystem.
Export only Shared using read-only NFS restricted to the cluster nodes.
Set `zipline_clips_export` in the local Proxmox variables. From `proxmox/`,
run `ansible-playbook zipline-clips-storage.yml --ask-vault-pass`. Declare a
read-only, shared Terraform bind mount from `/mnt/bindmounts/zipline-shared`
to `/srv/zipline-media/Shared` in the existing guest. Mount its dedicated
parent into Docker so the NFS submount retains `nosymfollow`.

With `zipline_clips_export` configured, apply the Zipline role with proxy
management enabled to install the preview worker and media routes. Run
`ansible-playbook zipline-clips.yml --ask-vault-pass` to install the publisher. Its Compose override survives ordinary Zipline updates. For a
manual-only deployment, set `zipline_clips_start_timer: false` in the local
variables and apply `zipline-clips.yml`. This disables and stops the timer,
including on an existing deployment. A scan already in progress can finish.
Run `systemctl start zipline-shared-clips.service` inside the guest only when
a manual scan is intended. Set the variable to `true` and apply the playbook
to restore automatic publication.
Check the timer with `systemctl list-timers zipline-shared-clips.timer`.
