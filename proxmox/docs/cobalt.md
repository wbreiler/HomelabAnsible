# Native Cobalt guest

Use an unprivileged x86-64 Debian 13 LXC. Terraform provisions the guest
with `app: cobalt`. The [Cobalt guest playbook](../cobalt-guests.yml) runs
the API and session helper under separate systemd dynamic users. Nginx
serves the existing web build on port 9001. The API listens on port 9000.
The session helper binds to loopback on port 4416.

## Prepare the private release

For the first migration, preserve the tested [Erebus build](../../truenas/files/cobalt/SETUP.md).
From the running deployment, export these gzip tar archives. Each archive
must contain the contents of the source directory at its root.

| Archive | Source |
| --- | --- |
| api.tgz | The API container's `/app`, including hidden files, native modules and FFmpeg |
| web.tgz | The web container's `/usr/share/nginx/html` |
| session.tgz | The session helper's `/app`, including native canvas libraries |
| api-runtime.tgz | The API image's `usr/local/bin/node`, `usr/lib/libstdc++.so.6`, and `usr/lib/libgcc_s.so.1`, with links dereferenced |
| session-runtime.tgz | The session helper image's `usr/local/bin/node` |

Record the source image IDs and SHA-256 digest of each archive. Store a private
application variables file with `cobalt_archive_dir`, `cobalt_archives` (archive
basename without `.tgz` mapped to its digest), and `cobalt_env_file`.
Use absolute controller paths. Pass this file through the profile's
`app_vars_file`. Keep the environment file mode 0600. Copy the existing
API address, allowed origin, authentication, and session-client settings.
Set `YOUTUBE_SESSION_SERVER=http://127.0.0.1:4416/`. Keep Turnstile and
JWT credentials in the private environment file.

Before switching the two existing proxy hosts, verify the helper, API,
frontend assets, and authentication. Keep the existing public hostnames
and TLS settings. Check a real download through the protected frontend
before retiring the source. Restore both original upstreams if it fails.
