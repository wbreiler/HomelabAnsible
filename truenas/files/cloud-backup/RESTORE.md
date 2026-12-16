# Restore TrueNAS backups from IDrive e2

All TrueNAS IDrive tasks retired on 2026-12-16. Use the
[standalone restic procedure](#recover-without-the-original-truenas-host).
Verify object access and available snapshots first. Restore into a new
directory to avoid overwriting newer data. See [SETUP.md](SETUP.md) for
historical coverage and exclusions.

## Recovery materials and scope

| Item | Location or value |
| --- | --- |
| TrueNAS host | `erebus`, `10.10.10.7`, SSH port `2747` |
| Bucket | `truenas-backup` |
| Endpoint | `https://s3.us-east-1.idrivee2.com`, region `us-east-1` |
| Encrypted controller secrets | `truenas/artifacts/cloud-backup-secrets-2026-10-22.vault` |
| Vault password file on controller | `~/.config/ansible/vault-passwords/kuma` |

The vault contains `truenas_cloud_backup_access_key`,
`truenas_cloud_backup_secret_key`, and `truenas_cloud_backup_password`.
The last value is the **restic repository password**. It is independent of
both the S3 secret and the PBS recovery key.

The vault is gitignored. Preserve it and the vault password outside TrueNAS
and this checkout. A Git clone alone is insufficient for recovery.

| Repository prefix | Contents |
| --- | --- |
| `archive` | Archive collections, excluding YouTube |
| `clips` | Personal clips |
| `appdata` | Application files, `_cloud-backup/media-catalog.json`, and consistent SQLite copies under `_cloud-backup/sqlite/` |
| `app-settings` | Exported application settings under `configs/` |
| `system-config` | Historical exports only. Nightly system configuration backups ended on 2026-12-16 |

Each prefix used a separate encrypted restic repository with a target of 30
versions. Time Machine, replaceable media, downloads, and excluded caches are
not covered. The configuration export is not a backup of all pool contents.

## Recover the media catalog

The catalog records file paths, sizes, modification dates, and library totals
for `/mnt/gaia/media`. It covers movies, TV, anime, music, and additional folders
without requiring Plex. It does not contain the media itself.

Snapshots before catalog deployment do not contain the catalog.
Configure credentials as described below and
select the repository ending in `/appdata`. Extract the catalog directly:

```sh
umask 077
restic dump latest /_cloud-backup/media-catalog.json > recovered-media-catalog.json
```

Use a new output filename to preserve an existing local copy. Replace `latest`
with a snapshot ID for an older list. The output is ordinary JSON after restic
decrypts it. For example, `jq '.libraries' recovered-media-catalog.json` displays
the per-library totals.

## Recover without the original TrueNAS host

Use a Linux recovery host with restic compatible with the original 0.16.4
repository. No TrueNAS database or original backup task is required for file
recovery. Use the controller to decrypt the vault into a private temporary
file, from `truenas/`:

```sh
umask 077
TRUENAS_RECOVERY_DIR=$(mktemp -d)
ansible-vault decrypt \
  --vault-password-file ~/.config/ansible/vault-passwords/kuma \
  --output "$TRUENAS_RECOVERY_DIR/secrets.yml" \
  artifacts/cloud-backup-secrets-2026-10-22.vault
chmod 600 "$TRUENAS_RECOVERY_DIR/secrets.yml"
```

Read the needed values privately from that protected file. Transfer them over
an authenticated encrypted channel if the Linux recovery host is separate.
Do not paste secrets into command arguments, shell history, logs, or Git.
The following commands use **Bash** prompts without echo. Do not enable shell
tracing (`set -x`):

```bash
read -r -s -p 'IDrive access key: ' AWS_ACCESS_KEY_ID; printf '\n'
read -r -s -p 'IDrive secret key: ' AWS_SECRET_ACCESS_KEY; printf '\n'
export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY
export AWS_DEFAULT_REGION=us-east-1
export RESTIC_REPOSITORY='s3:https://s3.us-east-1.idrivee2.com/truenas-backup/clips'
restic snapshots
```

Restic prompts for `truenas_cloud_backup_password`. Replace only the final
`clips` prefix to select another scope. Do **not** run `restic init`, `forget`,
`prune`, or any upload command against a recovery repository.

List a chosen snapshot and restore selected files into a new directory:

```sh
restic ls SNAPSHOT_ID
umask 077
RESTIC_RESTORE_DIR=$(mktemp -d /var/tmp/truenas-restore.XXXXXX)
restic restore SNAPSHOT_ID --target "$RESTIC_RESTORE_DIR" \
  --include '/PATH/IN/SNAPSHOT.mp4'
```

Omit `--include` only when intentionally restoring the entire scope. Compare
hashes or perform application integrity checks before promoting restored data.
Clear credential variables and remove only temporary plaintext secret copies
when finished. Keep the encrypted vault and its independent password backup.

## Application and system recovery

1. Restore `app-settings` and `appdata` into staging. Use a verified local
   configuration export for recent recovery. Check the date and TrueNAS
   version before using any historical `system-config` export.
2. Prefer consistent SQLite copies from `_cloud-backup/sqlite/` over raw live
   database files. Check SQLite integrity; Plex needs its own SQLite tool for
   the ICU collation. Other applications may require their own recovery tools.
3. Before replacing production application data, stop the affected application
   through supported TrueNAS controls. Preserve current data and review file
   ownership, permissions, and any stale WAL/SHM sidecars with the database.
4. Reinstall or recreate applications through supported TrueNAS controls using
   the restored settings. Exported app settings are reference material, not a
   tested universal application-import bundle. Validate each application before
   reconnecting it to production clients.
5. To restore appliance configuration, use TrueNAS's supported configuration
   upload on a compatible release. Configuration import can change networking
   and restart the host. Review pool encryption material and arrange console
   access before import. Do not restore by overwriting the live config database.

Pool creation/import, dataset changes, application shutdowns, and configuration
import require a separate reviewed recovery action. They are not performed by
file extraction. This cloud backup does not preserve excluded data.

## Verified results and limits

On 2026-10-23, three production clips totaling 180,822,910 bytes were restored
from IDrive e2. All restored SHA-256 hashes matched the originals. The report
is `/mnt/gaia/appdata/_cloud-backup/clips-restore-test.json`; the tested snapshot
is `b8aa46ced94bba628489e3789dec78ddb5833d4a621fb5d5094c5432022124f3`.
A separate synthetic restore also passed, including its SQLite record check.

On 2026-11-01, the 682,815-byte media catalog was restored from appdata snapshot
`f789f9553d85698e136b87792c64fb06689877783e1b6be1b41f9d015a2b560f`.
Its SHA-256 hash matched the original. It contained 2,726 file records across
six libraries. The report is
`/mnt/gaia/appdata/_cloud-backup/media-catalog-restore-test.json`.

Whole-host recovery, full Archive restore, and production application recovery
have not been rehearsed. The three-clip test does not verify every cloud file.
