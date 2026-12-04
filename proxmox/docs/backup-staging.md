# Stage LXC backups on Helios

Set this up on **each PVE node that can run the guest**. When shared LVM cannot
snapshot a container, `vzdump` copies its files to a temporary directory before
sending them to PBS. A dedicated Helios dataset keeps those writes off the
boot pool. POSIX ACL support lets the copy preserve guest file permissions.

### 1. Check the destination

Run as root on each PVE node. Check the pool health, available space, and
physical disks. Allow space for a full copy of the included guest files and
any concurrent staging jobs.

```sh
zpool status -LP helios rpool
zfs list -o name,mountpoint,available helios
findmnt --mountpoint /helios
ls -ld /helios/vzdump-tmp
```

Confirm that `helios` mounts at `/helios` and uses separate disks from
`rpool`. The last command can report a missing directory on a fresh node.
If the directory already contains files, stop before mounting anything over it.

### 2. Prepare the staging dataset

If the dataset is absent and its mountpoint is absent or empty, create it:

```sh
zfs create -o acltype=posixacl helios/vzdump-tmp
```

For an existing dataset, check its ACL setting. If needed, run
`zfs set acltype=posixacl helios/vzdump-tmp` on that child dataset.
Verify the mount before setting permissions:

```sh
(
  set -eu
  test "$(findmnt -n -o SOURCE --mountpoint /helios/vzdump-tmp)" = helios/vzdump-tmp
  test "$(zfs get -H -o value acltype helios/vzdump-tmp)" = posix
  chown root:root /helios/vzdump-tmp
  chmod 0711 /helios/vzdump-tmp
  setpriv --reuid=100000 --regid=100000 --clear-groups test -x /helios/vzdump-tmp
)
```

Mode `0711` allows the unprivileged backup client to traverse the directory.
Only root can list its contents or create entries.

### 3. Set and verify the node default

Back up `/etc/vzdump.conf`. Edit its active `tmpdir` entry, or add the line
if absent. Preserve other settings. The tested configuration has no bandwidth cap.

```text
tmpdir: /helios/vzdump-tmp
```

Query the effective defaults on **both** nodes. Supply the PVE storage ID
for the PBS destination. The example uses `mnemosyne`.

```sh
pvesh get "/nodes/$(hostname -s)/vzdump/defaults" --storage mnemosyne --output-format json |
  jq '{tmpdir, bwlimit}'
pvesh get /cluster/backup --output-format json |
  jq '.[] | {id, schedule, tmpdir, bwlimit}'
```

Expect the node defaults to show `/helios/vzdump-tmp` and `bwlimit: 0`.
Jobs with an unset `tmpdir` inherit the node default. An explicit job or
command-line value overrides it. The six-hour job also declares the same
path in its private Terraform definition. Proxmox requires root to change
that job field. Terraform owns the job schedule, selection, and retention.

### 4. Test without a staging override

Choose a running, shared-LVM container on the test node and a suitable
backup window. Suspend mode briefly pauses the guest during the final copy.
For an HA test, first confirm quorum and an active local watchdog. Check
from the peer while the copy runs.

```sh
ha-manager status
read -r -p 'Local test CT ID: ' ct
pct status "$ct"
vzdump "$ct" --mode snapshot --storage mnemosyne --remove 0
pvesm list mnemosyne --content backup --vmid "$ct"
pct status "$ct"
```

Check the task log for `starting first sync` under `/helios/vzdump-tmp/`,
guest resumption, and a successful finish. Match the new PBS snapshot to
the run time. Check the guest service and review the test interval with
`journalctl -u pve-ha-lrm -u pve-ha-crm -u watchdog-mux`. A guest that
uses native snapshots can complete without exercising the staging directory.

**Recorded test, December 3, 2026.** With the Helios path supplied explicitly,
Prometheus staged 19.99 GB for CT 106 in 5 minutes 28 seconds. The guest
paused for four seconds. PBS recorded the backup after 7 minutes 56 seconds.
The watchdog stayed active throughout. Both nodes subsequently reported the
same effective default. The test covered one container. Check a complete
scheduled batch separately for overlapping I/O.
