# spotDL

The scoped playbook installs the official spotDL Docker image as a TrueNAS
custom app. It uses the built-in web interface on port 8800, runs as a non-root
user, and stores configuration and downloads in dedicated host directories.

## Deploy

Run these commands from `truenas/`:

1. Copy `files/spotdl/vars.yml.example` to the ignored
   `artifacts/spotdl-vars.yml`. Set the existing storage paths, UID/GID, and LAN
   address. Set `spotdl_proxy_address` to the IPv4 peer address of the private HTTPS proxy. Pin the release image by its registry digest.
   Route a private HTTPS hostname to the configured listener on port 8800. Preserve Host and Authorization. Overwrite `X-Real-IP` with the client address and disable proxy buffering for the event stream.
   Generate a service-specific verifier at the interactive `openssl passwd -6` prompt. Save it as `vault_spotdl_operator_hash` in the encrypted host vault. Supply the normal vault credential to the playbook.
2. Create a protected configuration backup with `playbooks/backup.yml`.
   Override `truenas_backup_local_path` and `truenas_backup_remote_path` with
   fresh dated paths.
3. Check and deploy only this app:

   ```sh
   ansible-playbook playbooks/spotdl.yml -e @artifacts/spotdl-vars.yml --check --diff
   ansible-playbook playbooks/spotdl.yml -e @artifacts/spotdl-vars.yml -e truenas_allow_changes=true
   ```

4. Repeat the deployment command. Require `changed=0`, a healthy container,
   and an HTTPS 401 challenge before login. Check that a direct request to port 8800 from an ordinary LAN client returns 403.

## Use

Open the private HTTPS hostname and sign in as `operator`. Enter a Spotify track or playlist URL. Verify queue progress and one completed download.
Downloads remain in the configured `spotdl_music_path`. Existing files are
skipped by default. Only the ingress publishes port 8800. It accepts the configured proxy peer and requires operator authentication for all browser and API routes. Keep the proxy-to-app network private. The UI shares one operator identity and one queue. Give the password only to users trusted with every job.

An HTTP health check proves the web server works. It does not prove downloads
from Spotify or YouTube work. Those services can require account credentials
or cookies. Keep credentials in the app's private configuration directory.

See the [spotDL v4.6.0 usage guide](https://github.com/spotDL/spotify-downloader/blob/v4.6.0/docs/usage.md).

## Web search workaround

The pinned 4.6.0 web handlers perform blocking Spotify metadata requests on the
event loop. `web_search.py` moves search and download metadata lookups into
short-lived subprocesses with a 30-second limit and kills them on timeout or
cancellation. Search cards use the metadata already returned by Spotify instead
of fetching complete track, artist, and album metadata for every result.
Downloads still fetch complete metadata. A lookup timeout does not prove that
Spotify or YouTube downloads work.

The launcher checks the version and exact upstream statements before applying
the workaround in memory. Review it before upgrading spotDL. The read-only
script mount and content label make deployment persistent and idempotent.
Run `python3 files/spotdl/test_web_search.py` from `truenas/` to check response
mapping, event-loop responsiveness, and worker cleanup.

Direct Spotify track, album, and playlist URLs now display track cards on the
search page. Use each card's download button. The original redirect abandoned
the active request and sent album URLs to the single-track download handler.
Album and playlist pagination remain inside the bounded worker. Download lookup
failures replace the loading button with an error instead of leaving a spinner.

Download buttons register a queue entry immediately and start a background task.
Page navigation does not cancel that task. Repeated clicks do not duplicate an
active track. Completed and failed results remain visible in the existing queue.
Jobs are held in memory and do not survive a container restart.
The queue uses the server's output directory and preserves the upstream path restrictions.

The image's yt-dlp 2026.07.04 returned HTTP 403 for audio transfers. The playbook
installs the checksum-verified 2026.8.19 wheel in a read-only dependency mount,
retaining the compatible yt-dlp-ejs 0.8.0 already in the image. Keep its version,
download URL, and checksum together when updating it.
Inside the image, `python test_web_search.py --upstream` additionally tests
immediate queue registration, detached work, duplicate prevention, and errors.

## Favorites CSV batches

`import_favorites.py` consumes a private JSON manifest with `Song`, `Artist`,
`Album`, and `Duration` fields, plus an optional verified Spotify `url`.
Normalize and deduplicate CSV rows before creating the manifest. Store the
manifest under the existing private app configuration directory, never in Git.

Run it inside the container with the existing Python interpreter and dependency
mount. It uses two independent workers, skips existing output through spotDL,
and limits each track to four minutes. Search matching requires the same title,
matching credited artists, and duration within five seconds. It prefers the
same album and flags ambiguous results rather than selecting an arbitrary one.

The manifest directory holds `status.json`, per-track logs, and an exclusive
lock. Re-running the same command resumes unfinished work. Completed entries
are skipped only while their files exist. Failed or uncertain entries remain
for review; they are not silently retried. The manifest hash prevents resuming
against a changed list. A container restart stops the batch, so resume it after
the container returns. This batch is separate from the browser session queue.

Run `python3 files/spotdl/test_import_favorites.py` to check conservative matching
and checkpoint resume behavior.
