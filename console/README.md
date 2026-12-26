# Nash Cloud

Nash Cloud runs on a dedicated Debian 13 LXC. The browser needs a LAN or
Tailscale route to the private HTTPS proxy. The service has no dependency on a
Mac, an SSH agent or a live checkout. It uses React and [Cloudscape](https://cloudscape.design/).

## Resource navigation

Select **Nash Cloud** in the top bar or sidebar to return to the dashboard.

Select a resource or task to open its own page. The sidebar, search and
**Live tasks** stay available. Bookmark the URL to reopen the page while
the resource or task is available. Use the return link or browser Back to
go back to the list. Opening a guest from Instances and returning to that
list keeps its search, filters, grouping and page in the same tab.

Role comparisons and backup output for overlapping replication attempts
open inline. Close the section to return to the control that opened it.

Select **Hosts**, **Storage pools**, **Resource pools**, **Tags** or **Guest types**
from the sidebar menu. Choose **Services** to return to the page list.
Filter the tree by guest name, VMID, state or storage volume ID. Selecting
a host or storage pool opens its details. Resource pool and tag links open
filtered instance lists. A guest with several tags appears under each tag.
Storage groups show configured attachments and visible media. Bind mounts
and volumes without a visible pool appear under **No matching pool**.
The top search also accepts disk IDs. Refresh inventory after a move.

## Live resource usage

Open **Compute → Live resource usage** to rank VMs and containers by CPU,
memory, LXC root disk usage or disk and network rates. Select a host or use
**Hosts → Compare live guest usage**. Select a guest name for instance details.
Pause updates while comparing rows. Leaving the view stops polling.

One cluster request runs every ten seconds. Rates require two running samples
with advancing uptime, unchanged identity and nondecreasing counters. After
a pause or failed read, wait for two fresh samples. A dash means no usable
value. Refresh inventory after a guest moves or its identity changes.
For swap, open the individual container's runtime view.

## Cloudscape coverage

Open **Instances** or **Hosts**, select a resource and expand **Monitoring and configuration**.
Runtime updates every five seconds. Performance refreshes each minute.

In an instance’s **Runtime** view, use **Live metric** to inspect up to
five minutes of samples. The browser keeps samples while the panel is open.
**Pause updates** freezes the display. Resume, refresh or reopen the panel
to start a new series. A restart, runtime state change or gap over 30 seconds
also resets the series. Disk and network charts use changes in byte counters
over guest uptime. The table shows cumulative totals.

Pressure readings cover the last ten seconds. For VMs, check **Memory
source** and **Balloon last update** before interpreting memory use.
Proxmox can use host accounting when the guest driver supplies no reading.
Host memory includes the VM process. The guest driver can also report page
faults and swap traffic. A dash means a reading is unavailable.

Select **Performance** to see all charts on the same timeline. Choose
**Average** or **Maximum** for periods from one hour to one year. Use
**Expand** to focus on one metric and **All charts** to return. These
controls also work in storage **Capacity history**. Counts show how many
returned time slots contain a value for each series. A line can connect
reported values across missing slots.
CPU, memory and I/O pressure show the percentage of time tasks stalled.
Hosts also report load, root disk usage, swap and ZFS ARC. Containers report
root disk usage. For VMs, use **Host memory used** for host allocations and
**Guest filesystems** for current in-guest usage. Missing samples do not count as zero.
Use **Refresh** in the panel to retry a failed read.

On a running managed guest, choose **Live disk and network I/O**. Guest
totals show cumulative bytes and throughput. VM device rows show the disk
or network adapter when Proxmox reports it. Disk rows also show IOPS,
mean operation latency and cumulative failed operations when available.
Mean latency divides the change in total operation time by the number of
operations in the interval. No operations means no latency measurement.
The first sample after opening, resuming or refreshing sets a baseline.
Pause updates to inspect a sample. Closing the panel stops polling.

| Area | Available here | Remaining native workflows include |
| --- | --- | --- |
| Guests | Runtime, CPU, memory, network and disk rates, pending disk settings, addresses, VM guest OS and filesystems, snapshot comparisons, ACLs, replication and firewall views | Monitor, cloud-init editor, device changes and permission edits |
| Hosts | Runtime, performance, network, DNS, time, disks, ZFS, firewall, services, reviewed host updates, certificates and replication | Shell, package removals, service controls, disk operations and network changes |
| Datacenter | Quorum, HA status and rules, firewall policy, SDN, mappings, storage configuration, roles, realms, pools and notification settings | Cluster membership, user and ACL management, configuration writes, Ceph and scheduled jobs |
| Recovery | Single backups, snapshots and isolated copy proposals | In-place rollback, overwrite, retention changes and guest deletion |

Open **Datacenter → Notification targets** or **Notification matchers** to
preview an event. Choose severity, type and optional host or job. Each row
shows one matcher and target pair. Unspecified fields, unavailable rules,
regular expressions and calendars can leave a result undetermined.
This preview sends nothing and cannot verify delivery or legacy mail.

Open **Instances → Hardware and resources** inside a VM or container.
Search by setting, device, storage or value. The table shows explicit
configuration and pending edits together. A dash means no value was
reported. Unrecognized pending options stay hidden. For raw LXC mount
and device classifications use **Device access and custom mounts**.

Available row actions open the same Terraform forms as the guest buttons.
They do not queue changes. Disk growth requires a unique, matching attached
disk and the editor checks its volume again. **Reload hardware** repeats
the configuration read. Refresh inventory after a move or identity change.
Only a successful Terraform preview establishes editability.

Under **Instances → Monitoring and configuration**, select **Configuration
and pending changes**. Filter by option name or Proxmox key. Select **Pending
options only** to see edits and removals. This list covers explicit options.
Choose **CPU and memory** to compare explicit guest settings and pending
changes with each host’s processor, core count and memory. For pinned
containers check the current CPU and NUMA memory node lists. VM affinity
is shown when configured. Expand **Host CPU flags** to compare flags
between reporting hosts. Missing inventories are excluded from differences.
For VMs, search **QEMU CPU models** for the configured type or other models
listed by each host. Model listings and flags cannot certify compatibility.
Use the separate migration review before moving the guest.

Use **Disks and mount points** for ACLs, quotas, EFI type and I/O limits.
Snapshot comparisons include names, tags, time zones and template flags.
Operation locks appear only in the configuration view.

Under **Instances → Monitoring and configuration**, open **Boot order and devices**
for VM boot priorities and additional hardware. **Cloud-Init** compares selected
image settings and pending changes. Empty results do not establish whether a
drive exists. For containers, **Device access and custom mounts** shows device
passthrough, current raw mounts and device allow rules. Check **Disks and mount
points** separately for managed volumes. These views do not change guest settings.

Datacenter pages fetch current data on selection. They show selected fields only.
An empty response can reflect the service identity's visibility. No page grants new PVE rights.
Native shortcuts require a separate login and do not count as Cloudscape coverage.

## Cluster status and options

**Datacenter → Cluster status** checks quorum, nodes, Corosync transport
and the quorum device every 15 seconds. Pause to inspect a sample.
Node names and IDs must match before the view combines status with configured
votes and links. Missing reports remain separate from offline nodes.

**Datacenter options** lists selected migration, replication, bandwidth,
HA scheduling, VMID and general settings. A dash means the API omitted
the option. Use **Migration checks** to review a specific move.

## Resource mappings and PCI devices

Under **Datacenter**, choose **PCI mappings**, **USB mappings** or
**Directory mappings**. Filter by mapping ID to see the Proxmox check
for each inventory host. **Not mapped** means Proxmox explicitly reported
no assignment on that host. **Unknown** means no recognized check result.
If a host could not be read or its mapping configuration changed during
the checks, refresh to retry. Only mappings visible to the service identity
are listed. Check detailed errors and paths in Proxmox.

USB mappings do not list physical USB devices. The native USB inventory
requires cluster-wide Sys.Modify. Do not grant that permission for this view.

Open **Hosts → Monitoring and configuration → PCI devices** to search by
address, class, model or vendor and device IDs. Compare hosts to see both
inventories. Select an address to check the mediated device types
and available instance counts for that function on that host. The panel
rechecks the PCI address, vendor, device and subsystem IDs. An empty list
means no profiles were reported. A zero count means Proxmox reported the
profile with no available instances. This view never reserves a profile.

Select a group number to show its members on that host, including
bridges. Refresh reads hardware again. A matching device ID does not prove
the device is available to a guest or that a migration is safe.

## Host packages and repositories

Open **Hosts → Monitoring and configuration → Runtime** and enable **Compare
hosts** to see live CPU topology, load, memory, root disk, kernel and boot
settings side by side. Pause to freeze the five-second sample. Failed reads
remove the affected column until it recovers. Available memory includes
reclaimable memory and does not guarantee that a migration will fit.

Under **Hosts → Monitoring and configuration**, open **Available updates**
for cached candidates or **Package versions** for the Proxmox package list
and running kernel. A dash means the host omitted the version. Refresh only
reads the cache. The cache can be stale.

**Repositories and subscription** shows source suites, components, standard
channels, subscription status and warning counts. Check Proxmox for source
addresses and detailed warnings. A failed subscription read leaves the
repository results visible. These views cannot change sources or packages.

## Host updates

Open **Hosts → select one host → Host updates → Review updates**.
This refreshes APT indexes and computes the upgrade on that host.
Check installed and candidate versions, including new dependencies.
Type the host name in the same session within ten minutes.
Choose **Install updates** to update in place without a reboot.
Choose **Update and reboot** to prepare a migration plan first.
Starting a new review replaces the previous unapproved plan.

**Warning** Container migrations restart the containers. Moving the proxy,
login, subnet router or Nash Cloud can disconnect you. Verify independent
Proxmox access before approving. Stopped guests stay in place.

1. Review the running guests, peer, migration modes and combined capacity.
   A blocked guest or insufficient capacity stops the whole plan before any move.
2. Acknowledge each access service separately. Choose **Move guests and
   install updates** once. The empty-host option skips migration.
3. Watch the verified count. The console moves one guest at a time, with
   access services last. It checks each task and destination before continuing.
   Guests stay on the destination. Review Terraform drift before the next apply.
4. After evacuation the worker refreshes the package plan. Installation
   requires the same packages and versions and no active local guests.
   A new guest also blocks reboot. Check the activity log after a failed
   move. Completed moves stay in place. No migration request is replayed.

Approval starts a two-hour execution window. The host worker polls resume
task verification when the console returns after its own migration.
A lost submission response stops the plan. Inspect placement before retrying.
The migration checks page remains read-only.

After a successful installation, verify independent access again.
Select **Reboot now** in the confirmation dialog for the named host.
**Keep running** cancels the reboot. Escape closes the dialog. Use
**Review reboot** to reopen it within ten minutes in the same session.
Expiry leaves the host running. The worker checks both nodes for active
Proxmox tasks before rebooting. A blocked attempt needs fresh confirmation.

The queue stays locked until the boot ID changes, both nodes return with
quorum, and pve-cluster, corosync, pvedaemon and pveproxy are active.
Verify guests, mounts and remote access separately. If recovery stalls,
check the host directly. Never retry the reboot from a missing report.
Deploy both host workers before the console when upgrading this protocol.

Package scripts can restart services and interrupt dashboard access.
The worker never updates guests, changes repositories or runs cleanup.
Both nodes must be online with quorum. Broken packages, removals, downgrades,
untrusted candidates and changed plans block installation.
The **Available updates** view remains a separate cached PVE report.

### Enable host updates

Use the signed SSH procedure in the root agent guide for each target.
Deploy the console backend and assets first. Use one web process.
The separate host workers need Debian 13, python3-apt, python3-urllib3,
the PVE membership file and HTTPS access to the console address on 8765.
Keep the direct worker route separate from the Pocket ID proxy.
The web service can authorize a full host upgrade. Protect the owner account
and the web service accordingly. No host shell credentials go on the console.

For first installation, set CONSOLE to the verified NODE:CTID, ADDRESS to
its IPv4 address, and FIRST and SECOND to the two verified node names.
Set FIRST_IP and SECOND_IP to their source addresses as seen by the console.
Run from the repository root with approved grants and no active console sessions.

```sh
set -eo pipefail
proxmox/codex-ssh admin "$CONSOLE" 'install -m700 /dev/stdin /opt/nash-cloud/host_credentials.py' < console/host_credentials.py
proxmox/codex-ssh admin "$CONSOLE" "umask 077 && python3 /opt/nash-cloud/host_credentials.py init $FIRST=$FIRST_IP $SECOND=$SECOND_IP"
proxmox/codex-ssh admin "$CONSOLE" 'install -Dm644 /dev/stdin /etc/systemd/system/nash-cloud.service.d/host-updates.conf && systemctl daemon-reload && systemctl restart nash-cloud' < console/host-updates.conf
for h in "$FIRST" "$SECOND"; do
  proxmox/codex-ssh admin "$CONSOLE" "python3 /opt/nash-cloud/host_credentials.py export $h $ADDRESS" |
    proxmox/codex-ssh admin "$h" 'install -d -m700 /etc/nash-host-updates && tar -xf - -C /etc/nash-host-updates worker.json tls.crt'
  tar -C console -czf - host_worker.py nash-host-updates.service nash-host-updates.timer |
    proxmox/codex-ssh admin "$h" 'set -e; install -d /usr/local/lib/nash-host-updates; cd /usr/local/lib/nash-host-updates; tar -xzf -; install -m644 nash-host-updates.* /etc/systemd/system/; systemctl daemon-reload; systemctl start nash-host-updates.service; systemctl enable --now nash-host-updates.timer'
done
```

Never print or save an export on the workstation. Repeat only the export
pipeline after rotating the pinned console TLS certificate. Check both
timers and the service result on each host. Use **Review updates** to
verify the package list without installing anything. Run
`python3 test_host_updates.py` on Debian with Flask 3.1 and simulated installs and reboots.

For a missing result, inspect the host service journal, APT and dpkg logs,
and /var/lib/nash-host-updates/result.json. The timer retries delivery only.
An unreported install or reboot blocks the queue across web restarts. Never reset
/var/lib/nash-updates/job.json until an operator verifies the outcome on
the affected node. To suspend polling, disable and stop the timers on
both nodes. Let any active package operation finish.

## Host services

Open **Hosts → Monitoring and configuration → Services**. Select **Compare
hosts** to group units by service name. Filter by name, host or status.
The view checks every five seconds. Pause to inspect the latest 50 observed
changes. Closing the panel or switching scope clears this history. A failed
read removes that host from the totals and resets its comparison baseline.
Proxmox can list missing units as dead. The view separates missing units
from failed units. An enabled but inactive service can be a one-shot unit.
The history covers sampled states only. It does not read the host journal.

## Host network

Open **Hosts → Monitoring and configuration → Network**. Select an interface
name to see the reported settings, including gateways and bridge options.
Paths follow configured VLAN parents, bridge ports and bond members on this
host. An unlisted member has no matching interface in the response.
Each row counts distinct guests and configured adapters that use the
interface directly or through another interface on this host. For example,
select a physical port to see adapters on a bridge above it. A bond can
list the same guest on multiple ports. Counts include disconnected adapters
and can include pending settings. Refresh inventory after guest changes.

Select an interface to compare those adapters across hosts, including
VLAN and trunk checks. An unlisted bridge or incomplete guest inventory
requires review. These paths describe configuration. They cannot establish
which bond member carries traffic or whether a guest can reach its gateway.

## Host disk health

Open **Hosts → Monitoring and configuration → Disks**. Select a linked
device to see its current SMART result and supported attributes. Raw values
depend on the drive model. Text reports show selected numeric measurements
only. Reselect the disk if its identity changes.

Under **ZFS**, select a pool for the scan summary, data error status and
member list. Position numbers show the hierarchy. For example, 1.1.2 is
the second member under 1.1. Unresolved members keep their error counters.
Check Proxmox for the full status if the pool reports a notice. Refresh
reads the current status without starting tests, scrubs or upgrades.

## Permissions

Open **Datacenter → Users**, **User groups** or **API tokens**. Select a
name to inspect visible direct assignments and their roles. Account and
token expiry use the time of the last read. Refresh to check again.
A token with privilege separation disabled inherits its owner's privileges.
Direct assignment counts alone cannot establish effective access.
The dashboard omits token values, contact details and comments.

Open **Datacenter → Roles** to see built-in and custom roles, the number
of visible direct assignments and distinct paths. Select a role for the
identities and paths where it is assigned. Choose **Compare role with**
to see which privileges differ. Clear **Differences only** to show shared
privileges too. A failed permissions read leaves assignment counts unavailable.
This view compares role definitions and does not calculate effective access.

Open **Datacenter → Permissions** to search visible Proxmox assignments by
path, identity type, identity or role. Select a role to inspect its privileges.
Filters match exact values. The text search narrows the filtered table.

On a guest, host or storage pool, **Permissions** lists direct assignments
and propagating parent rules. **Nash Cloud privileges** shows the privileges
Proxmox reports for the dashboard token on that exact path. **Propagates → No**
means the privilege applies here without inheritance by child paths.
The list does not represent a Pocket ID user's personal Proxmox privileges.
The dashboard still checks guest identity, configured scope and approvals.

## Storage pools

Open **Datacenter → Storage configuration** to compare each storage
definition with the report from each inventory host. **Needs review only**
shows unexpected activity, missing or inactive storage, unknown hosts,
unavailable reads and differences in type, sharing or content. Expand
**Configured storage definitions** for the configured node restrictions.
The same shared capacity appears on each host. Do not sum these rows.
A zero total, as with some iSCSI targets, has no usable capacity estimate.
Select a linked pool to open its details on the reporting host. If the
host is no longer listed, refresh inventory and reselect the pool.

Select a pool from **Storage pools** or the dashboard utilization list.
Choose the reporting host for shared storage. **Pool status** reads current
capacity and availability. **Capacity history** shows utilization, used
space and capacity for the selected host and interval. A zero capacity
has no utilization percentage.

On PBS pools choose **Backup contents** to search the reporting host’s visible
archives by VMID, time, format, volume, protection or verification status.
**Browse the PBS backup inventory** opens the separate datastore catalog.
The two accounts can see different sets of backups.

Open **Compute → LXC templates** or select **Browse LXC templates** on a
compatible storage pool. Choose a pool and reporting host. **Stored** means
the exact template filename appears in the host catalog and on that pool.
**Stored only** includes older versions and custom files. **Catalog only**
means the selected storage did not list the file. Refresh reads both reports.
These checks do not download files or verify their contents.
Follow a stored file to **Images**. The runner default links to the existing
LXC creation form. Check its host, media and slot before requesting a plan.

**Attachments and media** searches configured guest volumes, visible ISOs
and container templates. Local pools use the selected host only. Shared
pools include attachments from every host. Open an ISO in **Images** to see
configured drives. Follow a drive to **Volumes**, its storage pool or the
instance. A local ISO must match both the volume ID and the guest host.
The configuration may include pending changes. Confirm current media in
the guest before removing an ISO.

**Other storage pools** on an attached volume compares a full copy with
available space on the same host. It checks VM image pools for VMs and
root directory pools for containers. Check snapshot references, locks,
replication and backup coverage separately. The estimate excludes overhead
and snapshot data. It cannot confirm move eligibility or reserve space.
Use **Check again** to refresh capacity. No disk move occurs.

For a managed data disk or container volume, choose **Check move** beside
a pool. The read-only check verifies the live guest and attachment. It
reports lock, container state, protection, pending device changes, storage
type and space issues. It also flags HA, replication, snapshots and backup
exclusions. It does not verify Terraform ownership or authorize a move.

On the controller, run
`console/nash --json disk-check VMID KIND HOST NAME DEVICE TARGET_POOL`
with the exact guest identity and `qemu` or `lxc`. The CLI uses the local
dashboard credentials and the same read-only checks. Confirm the returned
volume ID. Exit status zero means the inspection completed. Read the blockers before acting.
No command changes the guest or queues a job.

Under **Storage → Volumes**, search for a standard Proxmox disk ID and
open its details. **References** checks the guest’s current configuration,
pending changes and named snapshots on the selected host. **Check again**
repeats the reads. Refresh inventory if the guest moved or a snapshot changed.
These checks exclude other guests, replica copies and unlisted storage
objects. Missing references never establish that a disk is safe to delete.

**Volumes** distinguishes CD-ROM drives, Cloud-Init, bind mounts and
unused disks recorded in guest configurations. A missing image link can
mean the storage inventory is incomplete. Pools exclude bind mounts,
unreferenced disks and hidden content. Missing entries do not
prove that a pool is empty. The PBS link opens the global backup list.

## Use the console

1. Open the configured private HTTPS name and sign in through Pocket ID.
2. Open **Instances** for all VMs and LXCs. Sort by **Type** or search by name or VMID. Old Containers links open the same guest in Instances.
3. Open a guest to inspect disks, network configuration, snapshots and restore points.
4. Select **Start**, **Reboot** or **Shut down** and choose **Review**. Check the guest, host and warnings before confirmation.
5. Check **Activity log** and refresh for the result. Acceptance only means PVE accepted the request.

Reboot and shutdown interrupt workloads. The service checks the current VMID, name, host,
guest type, power state, permissions, lock and configuration digest at review
and confirmation. Reviews expire after two minutes and are single-use.
Check pending settings and HA warnings before confirming. A paused VM must
resume before shutdown or reboot. The service never retries a power request.
Refresh older browser tabs if they still use the retired direct power endpoint.
The proxy, identity provider, dashboard and subnet router require an extra acknowledgment.
Select the guest and check **I understand I could lose access to Nash Cloud**.
Verify that you can reach native Proxmox independently before interrupting a service.
Stopping the dashboard or its network path can prevent you from starting it again here.
A disconnected dashboard may miss the task result. Check native tasks before retrying.
Grant power permissions only on specific VMIDs. Review ACLs before VMID reuse.
Terraform owns provisioning, hardware, backup and HA policy.

The dashboard uses an in-memory snapshot. Check its timestamp and select **Refresh** for new data.
IP addresses come from guest configuration. DHCP addresses may appear as DHCP.
Backup sizes are logical. Backup guest names use current VMID assignments.
Open a backup date under **Instances → Recovery history** or select a record
under **Storage → Backups**. **Archive contents** shows the components that
PBS lists for that backup, their reported sizes and PBS encryption modes.
Expand **Compare restore points** and select another date to compare
component lists, reported bytes and encryption modes. The comparison
only offers records from the same store, guest type and ID with usable
file metadata. A reused VMID can refer to a different guest.
**Hide matching metadata** keeps unknown and ambiguous rows visible.
Sizes describe the listed components. They cannot establish content
equality, changed blocks or restore capacity. The selected restore point
stays fixed when you compare it with another backup.

Selecting a restore point shows the same archive details before you check
the destination. **Recovery checks** flags missing configuration, incomplete
split filesystem metadata and unrecognized components. It compares VM disk,
EFI and TPM IDs with current attachments on the inventory host. Review
container mounts separately. IDs can be reused. The controller still checks
the archived configuration before approval.
Search **Backups** for **current mounts**, **absent from** or **no reliable**
to find these warnings. A dash means no additional comparison warning.
Filter **Payload** by typing **No disk image listed** or **No filesystem listed**
in the backup search. EFI and TPM state alone do not count as a disk image.
A disk image does not prove that all guest disks are present.
VM disk IDs describe the saved configuration. Container filesystem entries
do not identify individual mounts. Unknown filenames appear as **Other file**.
The console reads metadata only. A missing encryption mode means **Unknown**.
Backups and restore choices show PBS verification and protection status.
**No result** means PBS supplied no verification result. Verification does
not test a guest restore. Protection prevents ordinary pruning on PBS.
For managed instances, **Guest created** comes from the Proxmox creation
timestamp. **Cluster registration** can reflect a restore, migration or
identity assignment. It cannot substitute for a missing creation date.
Search **Backups** for `Predates guest creation` to locate earlier records.
The restore form and `nash copy-check restore` flag those dates without
blocking isolated recovery. Verification checks archive integrity. Neither
the date nor a successful verification proves which guest supplied the data.
**Earlier backups** shows Unknown when creation or backup data is missing.

**Storage → Backup coverage** lists each instance’s enabled schedules, included
and excluded devices, latest PBS result and most recent verified backup by creation date.
Open a guest or job to filter disks and see exclusions. Disabled jobs appear in
details only. Unknown membership and unavailable PBS inventory are separate.
A verified archive can still omit mounts and does not prove a successful restore.

Choose **Back up now → Review** on a managed instance to check device IDs
against fresh Proxmox reports from enabled backup schedules. The review lists
exclusions, attached devices missing from the reports and included devices.
A missing report, inconsistent schedules or a guest without a matching job
gets an explicit notice. The console checks the selection again on confirmation.
If it changes, review the backup again. The manual backup still uses the
guest configuration. Check task output for actual coverage and inspect PBS
after completion. Schedule selection alone cannot verify an archive.

Backup jobs show selection, exclusions, next run, compression and retention.
Check completed tasks before relying on recovery.

### Preview backup retention

1. Under **Storage**, open a job in **Backup jobs** or an instance in
   **Backup coverage**. Select a managed guest and an enabled Mnemosyne job.
2. Choose **Preview retention**. Proxmox checks the existing backup group
   with the current job policy or the storage default. This includes manual
   backups and can include older guests with the same type and ID.
3. Check **Keep**, **Protected** and **Would remove**. Select a linked
   recovery point for its archive details. Use **Recheck retention** after
   a backup, policy change or protection change.

The preview does not create or delete backups. It does not predict the
effect of adding the next backup. A failed inventory comparison requires
a fresh check. The controller command is
`console/nash retention VMID KIND HOST NAME JOB`. Use `qemu` or `lxc` for
`KIND`. Add `--json` before `retention` for scripts.

## Backup runs

Open a Mnemosyne restore point under **Backups** or **Recovery history**.
Choose **Find backup task** to search all hosts for a matching single or
batch job. The lookup also works inside the isolated restore form.
**Show task output** follows the whole job, which can include other guests.
Recheck to update the summary. A guest can finish before its batch ends
or another guest fails. An archive can appear before a guest finishes.

The search checks live and archived jobs started up to 24 hours before
the backup timestamp. It checks up to five archive pages and fewer than
10,000 lines per candidate. It requires a unique Mnemosyne archive event
with the exact guest type, ID and UTC time. Expired, incomplete or
ambiguous logs may prevent identification. Only an explicit guest finish
event confirms completion. Check PBS verification separately.

After **Back up now**, Nash Cloud checks the completed task against the
exact Mnemosyne archive. **Open restore point** appears when refreshed
inventory contains that record. PBS verification is a separate check.
If the task log is incomplete, exceeds 3,999 lines or the archive cannot
be confirmed, inspect task output and Backups before submitting another job.

Open **Storage → Backup runs** for recent Proxmox backup tasks.
Select a run to follow its output and guest results. **Archived backup runs**
searches retained tasks on both hosts. Leave VMID blank for multi-guest
tasks. Proxmox can omit the task-level VMID for those runs.

On a guest with a backup lock, choose **Follow host backup** to read the
log inside the instance or open **Backup runs** to browse recent jobs.
Batch tasks without a VMID may cover other guests. Check the guest list
in the log. For LXCs the transfer column shows reported initial and final
sync sizes and times, suspension and resume events and directory upload.
During directory upload, the latest progress report separates bytes processed
from bytes uploaded. Zero uploaded bytes can accompany ongoing processing.
The elapsed time belongs to that report. There is no estimated percentage.
Resuming the guest does not release the backup lock. For recognized VM
transfer lines the table shows
the latest percentage, processed size, elapsed time and read/write rates.
**VM backup events** shows the latest reported phase, including server
validation and cleanup. Filter by disk ID or bitmap status to see which
drives tracked changed blocks. Proxmox may report the amount changed,
reused and transferred separately. A newly created bitmap alone does
not tell you how much data PBS reused. Freeze and thaw entries record
commands issued to the guest agent. Check warnings for command failures.
Even 100% transferred requires a separate finish event. A VM in prelaunch
during a backup stays locked until Proxmox releases it.

The table follows explicit start, finish and failure events across log pages.
An unfinished attempt becomes incomplete at the next start or end of output.
A finished guest can have warnings. Inspect the task output for details and
skipped guests. A run does not identify its schedule reliably.

**Task log selection** shows disk and mount IDs explicitly included or
excluded during that attempt. Select **Reported exclusions only** to find
affected guests, or filter by device ID. Missing or hidden log lines can
leave this list incomplete. Selection does not prove that data was saved.
The PBS column shows the matching archive payload separately. A container
filesystem archive does not identify individual mounts.

A verification link requires a finished attempt on Mnemosyne and one PBS
record matching guest type, ID and archive time. A missing link can mean
that inventory needs a refresh or the record is no longer available.
Neither completion nor a verification result proves a restore.

## Upcoming jobs

Open **Datacenter → Upcoming jobs** to compare enabled backup and replication
starts over the next 24 hours. Refresh rechecks Proxmox schedules and guest
selection. Choose a VMID, filter simultaneous starts and select a job or shared VMID for
details. Calendar predictions exclude retries, delays and running time.
A partial report may omit starts or guests.

## Replication

Open **Operations → Replication**. The dashboard reads each host every ten
seconds and checks job identity, guest type, source and destination against
inventory. Select **Refresh** after a move. **Recheck jobs** requests live
status without replacing inventory. **Needs review** shows failed runs,
missing reports, mismatches and enabled jobs with no recorded success.

Expand **Observed replication attempts** to compare reported attempt windows
with recent completed backup tasks on the source host. Open the linked
backup log to confirm guest membership. The page keeps up to 50 completed
attempts from enabled jobs until you refresh inventory or leave Replication.
Polling can miss attempts. Backup links expire as tasks leave the recent feed.
A timing match alone cannot show a lock conflict.

**Last success** is the start time of the last successful run. Disabled
jobs can retain old failures. The next scheduled time is hidden for disabled
jobs. A successful run does not verify the current replica or a restore.

Select a verified managed job to follow its log every five seconds. Pause
to search a page or read older lines. A new run can replace the log.
Guest details also link to replication jobs. This page never starts a sync.

## Live high availability

Open **Operations → High availability** to compare the requested state of
each service with the cluster manager's reported state. The console reads
status and placement rules every five seconds. **Refresh** updates the
guest and HA configuration inventory. **Recheck HA** repeats the live reads.
Expand **Cluster manager, quorum and fencing** for watchdog status and HA
maintenance requests per host. Requested, queued and unverified destinations
raise a warning. Service details show failback and automatic rebalancing
when reported.

**At target** means the reported and requested states agree on started or
stopped. It does not verify the application. **Needs review** also includes
missing reads, inventory differences and active rules that reference hosts
outside inventory. An at-target service can still need placement review.
Select the guest for its rules, instance and task history. The page only
reads HA data. Use the existing instance workflow for reviewed retry edits.

Open **Datacenter → HA rules** to search by service ID, instance name,
host or rule. Expand a rule to inspect host priorities and follow links to
the host, service or instance. Compare the inventory host with the HA
report. An enabled strict node rule flags a reported host outside the list.
A disabled rule remains visible without triggering a placement warning.
Host state and registration come from inventory. Use **Refresh** after
changing either. A listed host still needs a fresh migration check.

## Host startup and shutdown

Open **Hosts**, select a host and choose **Startup and shutdown order**.
Switch between boot and shutdown to see the local dispatch sequence.
Search keeps the original positions. Select a guest to inspect its settings.
The page reads current configuration. Check **Pending changes** separately.

At boot, the host starts local guests with Start at boot enabled.
Lower numbers go first. Unordered guests follow. VMID breaks ties.
Workers can overlap within a priority. Default start delays are three
seconds for VMs and zero for containers. The host delay applies once.
Shutdown reverses the order and includes manual-start guests if running.
The default shutdown timeout is 180 seconds. HA handles registered guests
separately unless the service or cluster is in ignore mode.

Select managed guests in sequence and choose **Check selected**. Boot checks
cover stopped guests set to start automatically. Shutdown checks cover
running guests. Filtering keeps selected guests, including hidden rows.
Changing mode or refreshing clears the selection. The checks read current
permissions, locks, HA and pending settings. Each result includes a CLI
check when the identity is safe to copy. Passed results link to individual
guest reviews. Each action still needs its own confirmation. The checks
do not reserve capacity or run a host operation.

This read-only view models the default host operations. It does not predict
completion times or account for failed tasks. Refresh after a migration.

## Find instances

In the overview, select **+ more** to filter by another tag on the guest.
The guest page groups controls by purpose. Force stop, hard reset and
snapshot deletion appear under **Disruptive actions** when available.
Each action still opens its own review.

The overview adapts to the available space. The guest name, type, VMID,
host and state stay visible. Choose **Show all columns** for timestamps,
boot policy and other fields, or to sort by a field outside the overview.
Search includes hidden fields. Choose **Show overview** to return. On
small screens, expand **Filters and grouping** to narrow the list.

Open the **…** menu beside an instance name for its console, power,
migration, backup and snapshot shortcuts. The menu also links to task
history, backup coverage and bridge checks. Operations open the same
review or confirmation as instance details. Selecting a menu item never
submits an operation. The detached console requires a separate connection.
The menu omits unavailable operations. Select the instance name for details,
including locks and tracked work. Refresh inventory after a move.

Under **Instances**, group VMs and containers by host, type, state,
resource pool or tag. Expand a group to see its guests. An instance can
appear under each of its tags. The total counts each matching guest once.
Use the dropdowns together for exact matches. Use the search box for text.
The URL preserves grouping and exact filters. Search text stays in the tab.

Select a tag in the table to filter by that tag. Open **Hosts** and choose
**View instances on this host** or select a pool in **Resource pools** to
see its guests. Missing pool data means Proxmox reported no pool for that
guest. Storage pools have a separate browser.

## Inspect guest changes

Open **Compute → Pending changes** to check every VM and container in
inventory. Select **Include unchanged instances** to check coverage.
Filter by guest, host, setting or value. Select a guest to open its details.
**Recheck** reads the same inventory. Use **Refresh** after a move.

Power and migration panels also show pending settings before confirmation.
This advisory read does not block an operation. If the check fails, inspect
Proxmox before proceeding. A guest start can activate pending settings.
The view hides sensitive values and summarizes devices. A hidden change can
show identical summaries. Terraform previews are separate.

Select **Monitoring and configuration → Disks and mount points** for current
and pending attachments. Expand **Compare disk settings** to compare
two configurations, including different devices. **Differences only**
hides identical settings. A dash means no value was reported. Explicit
zero values and disabled flags remain visible. Burst durations use seconds.
QEMU snapshot mode can discard temporary writes at shutdown. This is a
drive setting independent of named guest snapshots.

In **Volumes**, open a recognized volume and expand **Compare disk settings**
to include named snapshot references for that exact volume. A pending
removal retains the current settings in this view. Review any incomplete
reference warning before drawing conclusions. Host paths, serial numbers
and WWNs stay hidden. Backup and replication flags alone cannot establish
protection. Check the actual jobs and recovery points.
**Permissions** lists direct assignments and propagating parent rules.
It does not calculate effective user access.

Open **Firewall log** on a managed guest to follow the latest 200 entries
from its current host. The log refreshes every five seconds, newest first.
**Pause** holds the visible page. Search filters only that page.
**Older** and **Newer** browse fixed line ranges. **Latest events** resumes
live updates. Busy intervals and rotation can cause gaps. Empty logs can
mean logging is off. Close the panel to stop polling.

In **Instances → Monitoring and configuration → Firewall overview**, compare
datacenter policy, guest settings and current or pending adapter flags.
**Not set** means the setting was absent. This view does not establish which
packets reach the guest. **Firewall rules** lists the configured rules.
Use **Networking → Firewall rules** to search all guest, host, datacenter
and security group definitions. Filter by scope or search for an address,
port, interface or action. The position belongs to the original scope.
The rule flag alone cannot establish which traffic is allowed. A failed
read appears above the available results. Select **Refresh** to retry.

Expand **Guest firewall by adapter** in **Networking → Firewall rules**
to read all guest flags and IP set names. Open **Firewall rules** on an
instance for the same check on one guest. Compare datacenter, guest and
current adapter flags with pending changes. **Not set** means an explicit
flag was absent. **Not listed** means a rule or IP filter set refers to an
interface missing from the current report. Failed reads remain separate.

**Inspect** shows rules naming that interface and rules without an interface.
The selection clears earlier search and port filters. Dismiss the interface
filter to return to every rule on that guest. Counts include disabled
rules and group references. Each unscoped rule can appear on several
adapters. Select a matching guest **ipfilter-netN** set to inspect its
members and exclusions. These are configuration records. They cannot
verify packet delivery or runtime enforcement.

Use **Port number** with **Destination port** or **Source port** to
check explicit numeric ports, comma lists and inclusive ranges. For example,
8080 matches 8000:8100. An explicit match can belong to a disabled rule.
References, named services and rules without a specified port remain
visible separately. ICMP types are excluded from numeric port checks.

Choose **Inspect group** to read its definition inline, or select the group
name to open its page. Select a macro for its Proxmox description.
**Datacenter → Firewall macros** searches the cluster's built-in catalog.
Macro descriptions do not expand into port or protocol matches.
**Inspect** looks up
named source or destination references. Guest and datacenter matches
are shown separately for unqualified names, without inferring precedence.
An IP set exclusion is marked **(excluded)**. A group definition appears
once in the list, regardless of how often it is referenced.

Open a guest or datacenter IP set for its members and exclusions. Select
a **Security groups** entry to see that group's rules.

Open **IP addresses → Read live addresses** to search all reported guest
interfaces, including IPv6 and addresses assigned inside the guest. Select
a guest name to open the instance. **Refresh** repeats the lookup. Failed
reads are listed separately. Stopped guests and unmanaged VMs are excluded.
Bridge and VLAN come from configuration when exactly one adapter on the
same guest matches the reported MAC. Guest-only interfaces can lack a match.

Use **Networking → Bridge checks** to compare each adapter with the
network report from every host. Follow an adapter link to its configuration
or select **Compare bridges across hosts** on an instance for a single guest.
Filter by guest, VLAN, bridge or port. **Needs review only** keeps missing,
inactive or ambiguous bridges, unavailable reads, disconnected adapters,
trunks and VLAN mismatches visible. **Refresh** reads the reports again.

Bridge checks use the configured adapter, which may include pending changes.
An active bridge and matching tag range do not establish switch connectivity,
native VLAN assignment, firewall reachability or permission to migrate.
Use **Migration checks** before moving a guest.

In **Instances → Monitoring and configuration → Network adapters**, compare
current and pending adapter settings. **Pending changes only** shows
additions, replacements, removals and changed fields. **Omitted** means
the replacement omits a previously reported value. An explicit zero stays
visible. VM ipconfig entries describe Cloud-Init configuration.

Expand **Check current and pending bridges** to check each adapter version
against the hosts. Pending removals retain the current row until removal.
These checks cannot predict switch or guest connectivity. The live address
table uses only unique current adapter MAC matches within this guest.
Guest-only interfaces may have no matching adapter. A failed address read
leaves the configuration available. Use **Refresh** inside the panel to
repeat the lookup. **Network records** shows the filtered source fields.

On running VMs, **Live addresses**, **Guest OS** and **Guest filesystems**
use the QEMU guest agent. Install and enable the agent inside the guest first.
The dedicated `NashCloudAgentAudit` role contains only `VM.GuestAgent.Audit`.
Assign it separately to the service user and its token on approved VM paths
without propagation. Check inherited grants independently. The dashboard reads
only the three listed agent results, never signed-in users or file contents.

Open **Snapshots → Snapshot support by instance** to find guests even when
they have no named snapshots. Filter by instance, host, configured storage
or support status. **Create snapshot** and **Back up now** open the existing
review forms. A lock links to task history. Select the latest verified PBS
backup column to check schedules and exclusions. PBS matches use type and ID,
so verify the guest identity if an ID has been reused.

Open **Snapshots**, select a snapshot and expand **Compare with current settings**.
Changed settings appear first. The comparison excludes pending changes, host
paths, credentials and disk contents. It cannot prove a snapshot will restore.

## Interactive guest console

1. Select a running, managed guest in **Instances**.
2. Choose **Open console** or **Console in new tab**. Check the name, VMID and host.
3. Choose **Connect console**. Click inside the display to send keyboard input.
4. Sign out of any guest shell you opened. Choose **Disconnect**.

A separate tab keeps the console open while you use the dashboard.
It checks the guest ID, type, host and name again. Access services require
a fresh acknowledgment. Opening a link never connects automatically.
After a migration or rename, open a new link from **Instances**.
**Instance details** leaves the separate viewer and closes its connection.

Select **View only** before connecting or during a session to block keyboard
and pointer input in this viewer. This is a local control and leaves guest
permissions unchanged. Turn off **Fit to window** for native pixels and
scrollbars. **Full screen** keeps the controls and disconnect button visible.
Choose **Display settings → Pan display** for a large desktop on a small
screen. This turns on **View only** and turns off **Fit to window**.
Drag, swipe or scroll to move around. Focus the display to use arrow keys.
Turn off **View only** to interact at the same position. Turn on **Fit to
window** to see the entire screen. These controls do not resize the guest.

Choose **Display settings** to adjust image quality and compression from
0 to 9 or show a dot when the remote cursor is hidden. The server can ignore
encoding requests. Higher compression can use more CPU. Reset restores
quality 6, compression 2 and no dot. Settings survive reconnects in the
same viewer. They do not change guest resolution or persist across reloads.
Choose **Show keyboard** to send combinations the browser might intercept.
Select Ctrl, Alt, Shift or Super before an on-screen key. Modifiers apply
once. Shift changes the labels to uppercase letters and US symbols. Use
Backspace to correct input. The on-screen keyboard disables Ctrl+Alt+Backspace
because it can terminate a graphical session. It never reads the clipboard.
The physical keyboard is independent. Hiding the keyboard, turning
on View only or disconnecting clears the selection. The guest keyboard
layout can affect which character appears.
Use **Send key** for Escape, Tab, F1–F12 or Ctrl+Alt+F1–F12. The latter can
switch Linux virtual terminals. Reconnect explicitly after a dropped session.

An LXC can present a root shell. Disconnecting does not log out of the guest OS.
The viewer uses noVNC through the authenticated same-origin WebSocket at `/console`.
The server opens only the selected guest's VNC proxy. It keeps the PVE
token and ticket on the server. Only the temporary display password travels
to the viewer in memory. Never log frames or upstream URLs.

There are two concurrent slots and one connection per guest.
Sessions end at sign-out, web restart, session expiration or 30 minutes,
whichever comes first. Refresh stale inventory before reconnecting.
Web sign-out revocations are held in memory until session expiry or web restart.
To withdraw access, remove VM.Console from the dedicated role and restart the
web service to end existing connections. Check role assignments before editing.

## Guest operations

Open **Live tasks** at the bottom of the dashboard to search recent Proxmox
tasks by host, ID, task or state. Select **Running only** to narrow the list.
Select a task to follow its output while navigating between dashboard pages.
From Activity log, its archive or Backup runs, choose **Follow in live tasks**
to move the selected log into this panel. **Back to tasks** returns to the list.
Collapsing stops the panel's log requests. Reopening reads the selected log
again from the start. Reloading clears the selection. The standalone guest
console has no task panel.

After submitting a guest operation, follow output inside the instance panel
or select a task in **Activity log**. If the recent list misses a task, the panel
checks the first page of that guest's task history for its exact reference.
The panel keeps the selected log open across placement changes. Reopen
the same guest in the same browser tab to resume the selected output,
including after completion. Only opaque references are kept in tab storage.
The log may age out of recent activity and the first history page.
Use the task archive for older output. **Hide output**
closes the viewer and leaves the operation running. When a status read fails
temporarily, the panel retries that read after five seconds. It never resubmits
the operation. Start, shutdown and reboot track the Proxmox task and
check the unique guest name, type, ID, host and expected power state.
A successful reboot task and running state do not establish application
readiness. Tasks ending with warnings require inspection. Status tracking
expires after 24 hours or a web service restart. Migration completion requires the same guest at the destination
in its original power state. The list refreshes every five seconds. The
viewer requests new lines every two seconds and keeps the latest 2,000.
Filter the recent output by text. For longer logs, select **Browse all pages**
to inspect earlier output in 200-line pages. Filtering applies to the current
view. The live stream continues in the background. Select **Latest line**
to follow the tail. Clear the filter to see all recent lines.
The viewer reports the Proxmox task exit result separately from the end
of the log. A successful task does not establish guest health or placement.
**Pause** stops fetching output. It does not suspend the task.

The output viewer highlights warning, error and OK prefixes. Use the
separate Proxmox exit result to determine whether the task succeeded.
Download controls are below the output.

**Download all lines** saves a completed task as numbered UTF-8 text.
**Download snapshot** saves through the last line the viewer had received
when you clicked, including earlier pages. Both ignore the search filter
and reread the same owner-only output. Sensitive-line filtering and the
4,096-character limit per line still apply. Files can contain private
details. Inspect before sharing. The browser cancels incomplete downloads
and rejects files over 32 MiB. Closing the viewer or choosing **Cancel
download** stops the download without stopping the Proxmox task.

Migration logs show the last recognized phase and destination. Each reported
disk mirror has its own progress bar. VM state bytes, average speed and
downtime appear when Proxmox reports them. A ZFS send estimate covers
one transfer. It cannot establish the percentage of a migration.
Disk moves without a device label show the latest disk copy.
Check final placement and power state separately.

HA requests and transfers have separate logs. The viewer links a single matching
transfer on the same source host for the same guest within five minutes
of the request. Multiple candidates require manual selection. Check the resource and time before relying on that match.
For completed tasks across hosts, use **Activity log → Task archive**.
Search Proxmox by host, result, time window, VMID and exact task type
(for example, `vzdump`). **Older** and **Newer** change the batch fetched
from each selected host. Table search and sorting apply to the current batch.
Opening output preserves the search and batch in the URL. Expired logs or
changes to the archive can make a saved link unavailable. **Live activity**
resumes polling. An open log stays visible if the recent list rotates.

For guest or node output, open **Monitoring and configuration → Task history**.
Select a task name or use **Task output** to follow it. End time and duration
appear when Proxmox supplies the timestamps. Choose **Search task archive**
to filter completed tasks by result, time window and task type in the same panel.
Guest searches keep the VMID fixed and can narrow results to a host. Host
searches keep the host fixed and accept an optional VMID. Switching archive
pages clears the previous output. Guest history checks both hosts by VMID.
Host history checks only the selected host. Each page contains up to 50 tasks
per host. New tasks can shift the page boundaries. A reused VMID can include
older guest records. Treat output as private even with sensitive-line filtering.

Expand a passed migration check or review a move to see destination
capacity. Running guests include RAM. Each local pool includes device IDs,
provisioned size, available space and the difference. Shared volumes need
no local allocation. These readings do not reserve space or predict bytes
sent. Confirmation repeats the live checks. Search migration results by
storage name, device ID, bridge or VLAN. Use **Compare bridges** on a
route to check each adapter across hosts. Check upstream switch trunks
separately even when the host VLAN ranges match.

Open **Compute → Migration checks** or start from a host to check migration
readiness. Choose a source host or all hosts and click **Check routes**.
Select routes to check only those guests. The header checkbox selects
visible eligible routes. Filtering keeps earlier selections. **Clear selection**
returns to all eligible routes. Each check replaces previous results.
In the Check column, follow an active guest task in **Live tasks** without
leaving the selection. Blocked checks may also show a source host backup
without a guest ID. A concurrent task alone does not identify the cause of
a lock. Check its guest events, refresh inventory and recheck the route.
Open an instance or migration from the table. Close the instance to return
to the same source scope. This tab keeps selections per source until you
reload the page. Returning or refreshing clears previous check results.
After an inventory refresh, review guests at their destination, missing
identities and changed power states separately. Dismiss those entries
before selecting new routes for the same guests. Placement alone cannot
confirm that a migration succeeded.
Expand **Recheck selected routes with CLI or Codex** and copy the command.
Run it from the repository root on the controller. Use one
`--route VMID KIND SOURCE NAME STATE TARGET` per guest after
`console/nash migration-check`. Add `--json` before the subcommand for scripts.
The command checks the live identities with the local dashboard configuration.
It exits with status 1 for a refusal, missing data or combined capacity
shortfall. It never submits a move or uses a previous approval.

For running VMs with host CPU passthrough, expand **Shutdown required** to
inspect capacity, network and placement before taking services offline.
The route remains blocked and excluded from combined estimates. Choose
**Plan offline move** to keep both hosts visible across inventory refreshes.
Review shutdown, wait for the task to finish, then prepare the stopped
migration. Review startup separately if needed. Check task output and
refresh after each step. The guide follows observed placement and power
state, so it cannot prove a task succeeded. Opening the link submits nothing.
A stopped review can still fail if the destination or guest changes.

After every selected route passes, the table sums RAM and local storage
by destination. It uses the lowest free reading for each resource and does
not credit outgoing guests. A shortfall can appear even when each guest
fits individually. Select only one destination per guest.
The table covers each non-template instance and peer, including excluded
guests. Filter by name, mode or reason. Expand a passing result to see
the impact. Running containers restart and lose their connections.
**Open migration** selects the destination. You still need to review and
confirm each move individually.

Open **Instances**, select the guest name and choose an action.

For a single guest, open **Recheck with CLI or Codex** in the action form.
Run the copied command from the repository root on the controller.
Use `console/nash guest-check VMID KIND HOST NAME STATE ACTION` for
`start` (stopped), `shutdown` or `reboot` (running), `backup`, `stop`,
`pause`, `resume`, `reset`, `snapshot` or `delete-snapshot`.
Both snapshot actions require `--snapshot NAME`. For deletion checks,
the copied command includes `--created EPOCH_SECONDS` to verify the exact
selection. Omitting it checks the snapshot currently using that name.
Add `--memory` only to
create a VM snapshot with RAM. The command reads live data with the local
dashboard credentials. It exits with a nonzero status if the check fails.
It cannot approve or submit an operation.
The instance panel lists recent cluster tasks tagged with that
guest ID. Select a task to follow its output. Refresh the inventory after
a lock clears. Proxmox reserves temporary backup snapshots for its own use.

| Action | Behavior |
| --- | --- |
| Pause VM / Resume VM | Freeze a running VM in RAM or resume a paused VM. Exclude HA guests. Watchdogs can fire during a pause. |
| Hard reset | Review and type the running VM name. This bypasses a clean shutdown and can lose data. |
| Force stop | Immediately cut power to a running guest. This can corrupt data. Try Shut down first. Review and type the guest name. HA can delay the stop. |
| Delete snapshot | Select one named local snapshot, review its creation time and type its name. Deletion permanently removes that rollback point, including saved RAM. PBS backups remain intact. |
| Migrate | Select another online host. A running LXC stops and restarts. A running VM requests live migration. A stopped guest stays offline. |
| Create snapshot | Choose a unique name. Disk-only is the default. Running VMs can opt into RAM. Review the state volume estimate and sensitive data warning. |
| Back up now | Submit one snapshot-mode backup to Mnemosyne without requesting pruning. Containers can fall back to suspend mode. Excluded disks and bind mounts remain excluded. |
| Open in Proxmox | Open the native console, hardware, firewall, replication, restore or task tab. Host details also link to the shell and cluster administration. |

Snapshot review in the dashboard and `nash guest-check` lists the current
parent and attached devices. Sizes show configured capacity. A pending disk
change can differ from this list. Protect external mounts separately. A PBS
backup exclusion does not by itself exclude a disk from a named snapshot.

After snapshot creation Nash Cloud checks the guest, the exact task in
Proxmox history, the creation time and both saved RAM markers. **Open
snapshot** appears when refreshed inventory matches the verified name and
time. For deletion the guest must still match and the snapshot list must
contain the current marker with no remaining name or parent references to
the deleted point. If the task succeeded but the result is unverified,
inspect **Snapshots** and the task output before retrying. A missing task
archive can prevent verification. These checks cannot certify a rollback.

Select **Review** before submitting an operation. The server checks the live
guest identity, power state, configuration digest, lock and permissions.
A confirmation expires after two minutes or on a web service restart. The
server repeats the checks and consumes the review before sending one write.
Never retry an uncertain request until you inspect the task in Proxmox.

Pause, resume, reset, force stop and snapshot deletion require an exact VMID, guest type and name
in the private `MANAGED_GUESTS` map or the [runner enrollment registry](#dashboard-enrollment).
Static keys are decimal VMID strings. Values are arrays of the PVE type and name.
Approve changes to the static list separately. Protected IDs always take precedence. The dashboard
also checks the current PVE permission. It never overrides locks or forces
snapshot metadata removal. Refresh after a backup releases its lock.
If PVE reports no local snapshot support, use **Back up now** for PBS.

Migration checks quorum, the native destination list, strict affinity,
RAM and local disk sizes. Each destination storage must be active and
enabled. It must support `images` for VMs or `rootdir` for containers.
Resolve pending network adapter and disk changes before moving a guest.

The dashboard and CLI check destination HA maintenance requests and compare
the registered service with its observed host and power state. Wait for
placement to stabilize before retrying. Reviews show node priorities, stale
host references, failback and automatic rebalancing. For replication, check
the direction and prior error indicators. Disabled jobs may retain old
errors. A reported running sync blocks the move until it finishes. The
review repeats these reads on confirmation and never modifies HA or
replication settings.

The review checks each active destination Linux bridge by name. For tagged
adapters it checks VLAN awareness and every configured tag and trunk ID
against the reported VLAN ranges. Use native review for other bridge types
or unknown ranges. An untagged adapter can use a different native VLAN on
the destination. Check disconnected adapters and bridges without ports.
Review replication warnings, even
for disabled jobs. The checks cannot establish CPU compatibility, VLAN
reachability or actual disk transfer time. The console uses the same storage
names and does not remap devices or move dependent guests. HA may change
placement after migration. Review the next Terraform plan for placement drift.
Do not apply a replacement to reconcile a move.

After an OK task exit, tracking checks the unique cluster record, the
destination's current configuration and runtime, and the HA service when
managed. A lock, a paused VM or unsettled HA placement keeps tracking open.
Use **Recheck with CLI or Codex → Verify placement after the move** to copy
`console/nash guest-check VMID KIND DESTINATION NAME STATE placement`.
This reads current placement only. Check the task log separately for the
migration outcome and verify application health inside the guest.

For a pinned LXC, verify the online CPU IDs and NUMA placement on both hosts
with `lscpu -e=CPU,NODE,ONLINE`. In private cloud.json, key `MIGRATION_CPUSETS`
by VMID string. Each entry needs the guest `name`, exact `cpus` and `mems`
strings, and a `nodes` map. For each host, record `model`, `sockets`, `cores`
and `cpus` from its PVE status cpuinfo. Deploy the web playbook.
Review and confirmation compare both host profiles and the two raw cgroup2
cpuset entries. Recheck CPU numbering after firmware or hardware changes.
The status API does not report individual CPU placement.

For the approved TUN subnet router, first check both hosts with
`stat -Lc "%F %t:%T" /dev/net/tun`. Expect character device `a:c8`.
In private cloud.json, key `MIGRATION_ROUTER` by VMID string. Record the
guest name, verified pair of nodes, configuration digest and ordered raw
`lxc` entries. Require an unprivileged access service with only the exact
TUN device permission and bind mount. Recheck both hosts before updating
any changed profile. Use a LAN path independent of the router during a move.
Verify Tailscale routing after restart.

Use `MIGRATION_DEVICES` only for individually approved unprivileged LXCs.
Key each entry by decimal VMID string. Record the exact `name`, the two
verified host names in `nodes`, and the complete PVE dev and mp settings
in `devices`. The supported layouts are a single TUN device at dev0 or
a single read-only, shared, non-replicated bind mount at mp0.
Verify character device 10:200 on both hosts for TUN. For a shared mount,
access the directory to trigger automount and use `findmnt -T` to verify
the same read-only NFS source on both hosts. Repeat after host changes.
The web service compares the guest configuration to this record. It cannot
check the live host filesystem.

Sonarr and Radarr have separate approved profiles in the private
`MIGRATION_PRIVILEGED` map. Each VMID entry records the exact guest `name`,
two verified `nodes`, PVE configuration `digest` and ordered raw `lxc` entries.
Check the privilege mode, shared root disk, optional USB device paths on both
hosts and active NFS mounts inside each container. Keep the existing device
permissions unchanged. The destination can expose newly connected USB hardware.
Review and confirmation reject a changed profile. Inspect changes before
updating a digest. Never refresh these records automatically.

Running containers restart during migration. After a move, check the service
and verify the media and download paths with `findmnt -t nfs,nfs4,cifs`
inside the guest. Other privileged custom mounts require native review.

After migration changes, use the pinned console SSH connection from the
repository root. Set CONSOLE to the verified SSH destination.

```sh
ssh "$CONSOLE" 'cd /opt/nash-cloud && python3 -Bu -' < console/check_migrations.py
ssh "$CONSOLE" 'cd /opt/nash-cloud && python3 -Bu -' < console/check_guest_actions.py
```

These read-only checks cover guest migrations, backup, disk-only snapshots, eligible RAM snapshots,
existing snapshot deletion and force stop for running guests.
They review reset and pause or resume when VM runtime and HA state permit. They repeat
successful reviews to check stability. Inspect every refusal. The action
check counts unsupported snapshots separately after a second PVE feature check.
Recheck temporary locks after the task ends. A passing review does not test a move.

Keep the details panel open for task updates or reopen it in the same browser
tab. A successful HA submission still needs the original power state on the
destination. After a timeout, check **Activity log** and refresh inventory.
Verify a new restore point under **Backups**. Check offsite sync separately.
Native links need a private route and a separate Proxmox login. They use the
PVE 9 tab layout and never pass credentials.

### Guest tags

Open **Instances → Edit tags** to add or remove one user tag per Terraform
review. From the repository root, use
`console/nash edit VMID lxc HOST NAME tag-add web` or
`console/nash edit VMID lxc HOST NAME tag-remove web`. Use `qemu` for a VM.
Use up to 64 lowercase letters, digits, underscores, dots, pluses or hyphens.
Start with a letter, digit or underscore. Numeric address tags belong to iptag.

For the pilot, Minecraft router and installed VMs, the controller reads
`runtime_tags` from the private variable file or uses the module defaults.
A shared Terraform lifecycle covering multiple active guests requires manual
review. For an eligible resource, the temporary plan also accounts for local
overrides that ignore tag changes. Media and replacement guards stay in place.

The controller compares declared and live user tags. In the private plan
copy only, the selected guest's lifecycle stops ignoring tags and uses the
live address tags. The durable declaration retains its ignore rule and all
other settings. Review accepts only the exact requested addition or removal.
Drift, changes to another resource or a stale guest digest block approval.
Editing tags can change automation targeting. Confirm the intended guest
and tag before approving. The same Mac controller and approval steps below apply.

### Resize a guest

Choose **Edit hardware** or **Grow disk** under Instances. The CLI accepts
`console/nash edit VMID lxc HOST NAME memory 4096`. Substitute the inventory
values and use `qemu` for a VM. An identical active request opens the same
review without extending its deadline. A different request waits until you
finish or discard the current job.

Review the guest, before and after values and risks in the linked job or
run `console/nash approve` in a terminal. The prompt binds the approval
to the reviewed job. Use `console/nash follow` to reconnect to the current
job. Set `NASH_ORIGIN` to your HTTPS dashboard origin with `NASH_SSH` for
clickable links on another workstation. Submission and approval follow progress automatically when the resize
controller is active. Use `console/nash status` for a single read.
A verified disk change confirms the Proxmox disk size only.
CPU and memory requests check VM.Config.CPU or VM.Config.Memory at the
guest. Before a write the controller rechecks the sealed plan, state and
live hardware after waiting for backup. A failed apply still triggers
backup and verification. Compare **requested**, **Proxmox** and **Terraform**
in the job log. Matching size does not clear pending mount options.
The controller checks VM.Config.Disk at the guest and Datastore.AllocateSpace
on its disk store. LXC growth also needs VM.Config.Options at that guest.
A missing permission blocks review. Grant it only with explicit approval.
If an apply fails, compare live and pending configuration, backing volume
size and Terraform state. A failed resize can still record the requested
size in state. Verify backups and review a refresh-only plan before any
authorized state correction. Submit a fresh preview after reconciliation.

**Active since 2026-12-21.** The dedicated service handles cores, memory and
disk without a workstation. HCP is locked as a recovery copy. If the
dashboard reports awaiting activation, check the queue and service flags
before submitting another job. Never switch back to HCP to clear an error.
The shared queue refuses legacy claims for those fields. Workflows that
still depend on the old HCP root must stay paused during the transition.

If the controller restarts, it retries delivery of the saved job result.
An interrupted operation with no recorded outcome is reported as failed.
Check state and live hardware before requesting another plan. An apply
is never replayed to recover a lost result.

### Controller installation and recovery

1. Stage the reviewed portable Terraform package under a private root with
   `config/`, `sha256.json`, `management.json`, `ca.pem` and `terraform.tfstate`.
   On a disposable copy use Terraform state mv with separate local state
   and state-out files for `proxmox_storage_pbs.existing`. Keep that binding,
   its declaration, provider configuration, password variable and lockfile
   in `pbs/`. Exclude its declaration from the config manifest. Initialize
   both roots with locked providers. The absolute local backend in config
   must point at the parent state even from a per-job staging directory.
   Verify a clean refresh, both lineages and the union of all records.
2. Install the console Python modules under `/opt/nash-resize/console` and
   the matching deploy_guest module under the sibling terraform/proxmox/scripts.
   Install nash-resize.service. Its root-only /etc/nash-resize/service.env
   supplies NASH_RESIZE_ROOT, NASH_HOST and NASH_QUEUE. Pin queue known_hosts
   and the public recovery certificate recovery.pem there. Use LoadCredential
   files pve and queue for a privilege-separated API token and dedicated key.
   Configure the queue account nash-resize in nash-rpc with root-owned
   authorized_keys restricted by source, restrict and the forced command
   `/usr/bin/python3 -I /opt/nash-runner/resize_bridge.py`.
3. Install resize-relay as /usr/local/sbin/nash-resize-relay on the controller
   host with its matching service and timer. In /etc/nash-resize-relay.env
   supply CONTROLLER (CT ID), ROOT (matching private root), STORAGE and
   NAMESPACE. The timer checks pending.cms every 30 seconds. Atlas sends it
   to host/nash-terraform, restores terraform.pxar and compares bytes before
   returning a SHA-256 receipt. Each archive contains a fresh sha256.json
   for its configuration files. The staging manifest selects which files
   to include. Its original hashes can predate approved changes.
   An unresolved archive blocks further work.
   Investigate the guest, state and backup history before clearing a hold.
4. Restore the chosen snapshot into an empty private directory. Compare
   terraform.cms with the receipt and decrypt the DER CMS archive using the
   separately escrowed key on a trusted recovery machine. Compare all files
   and both states before initializing in isolation. Rebuild the absolute
   backend path for the recovery location. Keep credentials, the CA and
   management policy separate. Never run two authoritative copies.
5. Require separate approval before retirement of direct HCP writes. With
   writers stopped, check source hashes, current serial, backups and an idle
   queue. Lock HCP before enabling NASH_GUEST_APPLY=1 in the service environment
   and the root-owned /opt/nash-runner/resize-enabled marker. After any apply,
   reconcile state and configuration before considering a rollback.

### Hardware, startup and HA policy

Choose **Edit boot order** on a managed VM with two or more explicit boot
devices. Check the disk, mounted ISO or network details next to each device ID.
Move devices up or down and queue a preview. The CLI equivalent is
`console/nash edit VMID qemu HOST NAME boot_order scsi0,net0` with your exact
device list in the desired order. Copy the command after you move a device.
Use either the command or the button to queue one preview.
The Mac controller checks eligibility during
preview. It accepts a literal Terraform list or an installed PXE or ISO VM
with a matching name and ID. Installed VMs use the module’s disk-first default
until an explicit `runtime_boot_order` is set. The controller requires the
declared order to match Proxmox and rejects
pending device changes, duplicates, additions, removals and unchanged orders.
Review the old and new priorities before approving. Network boot may launch a
PXE installer on the next restart. This workflow never requests a reboot.

Select **Start at boot** on a managed guest outside HA. The CLI equivalent
is `console/nash edit VMID lxc HOST NAME onboot 1`. Use `0` to disable it
or `qemu` for a VM. The controller requires one editable boolean declaration
and checks HA membership again before applying the reviewed plan. A disabled
guest can stay offline after a host reboot. Current power state stays unchanged.

The pilot and Minecraft router modules support memory, root disk growth
and start at boot. Installed PXE and ISO VMs support start at boot and
single-disk growth independently of their installer settings. Changes use
private Terraform variable files. The controller matches both name and ID.
A guest managed in a different Terraform state cannot use these HCP edits.

Open **Instances**, choose a guest and select **Edit hardware**, **Grow disk**
or **HA policy**. Submit one field at a time.

The hardware editor reads the current setting when you open it. For VMs,
compare cores per socket with total vCPUs. Check the CPU limit, enabled
vCPUs, balloon target and swap when Proxmox reports them. These settings
stay unchanged. The disk editor shows the new total and the increase in
GiB. Check the device and storage before you continue. Disk growth is
permanent. You may need to expand the guest partition and filesystem.

Use the preview button or copy the command to the controller. For example,
`console/nash edit VMID qemu HOST NAME memory 8192` requests 8192 MiB.
The controller checks host capacity for CPU and memory changes. For disk
growth it checks space and recent PBS coverage. Resolve conflicting pending
changes first. Reopen the editor to read the current settings again.

The Terraform page shows the
job, the resource address and the proposed values. A completed preview alone
does not change the guest.

1. For the legacy controller, use `console/nash publish` after installing the
   worker. Run `console/nash watch --guests-only` on the Mac for edits and copies, or use
   `console/nash work JOB_ID` for a single queued phase. The CLI can submit
   a preview with
   `console/nash edit VMID lxc HOST NAME memory 4096`. Use `qemu` for a VM.
2. Supported fields are `cores`, `memory` in MiB, `disk` as a larger final
   size in GiB, and `max_restart` or `max_relocate` for existing HA resources.
   Disk growth requires a single included disk and a recent matching PBS
   record. Verify recoverability before approval. Filesystem growth may
   require separate work inside the guest.
3. The controller plans from a private configuration copy. It accepts only
   one in-place update of the requested field. Literal single-resource
   declarations are supported. Installer modules, profiles with computed
   settings, multiple disks and missing HA registrations need separate review.
   Keep profile templates aligned before future provisioning.
4. The Mac checks for the private file
   `terraform/proxmox/artifacts/nash/enable-reviewed-guests`. Its presence
   enables individual approvals for edits and isolated copies. Create it
   only with explicit authorization. Without it a new controller defaults
   to previews. `NASH_GUEST_APPLY=0` forces previews for that process.
   The controller rechecks the plan, source files and guest on approval.
   After an uncertain apply, inspect HCP and Proxmox before retrying. The
   job retains `original.tf.bak` and the approved declaration stays in place.

### Recovery history

Choose **Monitoring and configuration → Snapshot ancestry** on an instance.
Expand branches to locate **Current state**. On a managed guest, choose
**Review deletion** to preselect a named snapshot. The link contains its
guest identity, host, name and creation time. It submits nothing. Select
**Review** to check the parent, direct children, saved RAM and whether
this is the immediate parent of the current state or the last local point.
Deletion still requires typing the name and confirming. A changed creation
time, busy entry or incomplete branch blocks the review. Refresh the
inventory before retrying.

Select **Compare** to see how
saved settings differ from current settings. Choose another snapshot from
the same instance in **Compare snapshot with** to compare two saved states.
The arrow shows the direction. **Added** and **Removed** describe the target
relative to the first snapshot. Use **Changes only** to hide matching rows.
You can also start under **Storage → Snapshots**. The comparison checks
creation times against Proxmox. Refresh inventory and select again if a name
was reused. Comparisons exclude guest files, pending changes, raw device
paths and settings outside the display allowlist. No comparison initiates a rollback.
Use **Search records** for a flat list. Refresh inventory if a new snapshot has no comparison yet.
Incomplete parent data shows a warning and the flat list.

For a managed guest, compare a snapshot with **Current settings** and
choose **Review recovery impact**. This read-only view lists disk references
from the current guest and the snapshot. It shows pending settings, guest
state, locks, HA, saved RAM and the number of newer Mnemosyne backups.
A matching volume ID cannot show changes to files or prove disk coverage.
Compare configured sizes in current → snapshot order. The storage check
verifies that the current host reports an active, enabled store supporting
the guest type. It cannot verify volume existence or on-disk data.
Check external mounts separately. A rollback could discard newer writes.

**Network adapters** lists changed setting names and checks the saved
Linux bridge, VLAN tag and trunks on the current host. Review disconnected
links, firewall changes and missing bridge ports. Check configured addresses
in **Compare settings**. These checks cannot establish switch configuration,
IP availability or network reachability. A failed host inventory read leaves
the corresponding checks unavailable.

The link to the latest newer verified backup requires one exact inventory
match. Guest IDs can be reused. Check the backup before relying on it.
Use **Refresh** to repeat the reads. The equivalent controller command is
`console/nash snapshot-impact VMID KIND HOST NAME SNAPSHOT CREATED`.
Copy it from the review for the exact creation time in epoch seconds.
Use `--json` before the command name for scripts. Neither interface can
initiate a rollback.

Open **Instances → Recovery history** for local snapshots and paginated
Mnemosyne backups. Select a snapshot name to compare settings. **Review
deletion** preselects that snapshot and still requires review and typed
confirmation. **Select for restore** opens the isolated restore form.

In **Backups**, filter by recovery status and open a record. **Select for
restore** preselects that exact volume. If it disappears, select another
point explicitly. **Check destination** checks storage availability.
Queue a copy separately for controller review and approval.

Backups match by guest ID and type. Names reflect current inventory.
An ID reused for the same type can still show a previous guest's backups.
The controller checks the archived name before creating a copy. The global
**Backups** list retains unmatched records. Missing verification results
are unknown. Failed backups are unavailable for restore.

The private controller compares the persistent Proxmox guest identifier in
the archived configuration with the live guest during a restore preview.
The Terraform job in the dashboard and CLI shows the result. A conflict
or invalid identifier stops the review. An older archive without an ID
can still pass the existing name and layout checks. Verify its origin
before approving. The destination check alone cannot perform this comparison.
Fresh clone backups must retain a known source identifier. A failed check
leaves the new backup intact and stops before creating the guest.

### Isolated clone and restore

1. Open **Instances** and select **Clone** for a fresh full copy or **Restore**
   for a specific Mnemosyne recovery point. Select an online destination and
   choose **Check destination**. Select storage and **Queue copy for review**.
2. Review the source, backup time, capacity, host and new VMID under
   **Terraform**. The controller checks live guests, existing ACLs, HA,
   replication, Minecraft, installer reservations, runner slots and HCP state.
   A preview does not reserve its ID. A changed selection requires another plan.
3. **Approve isolated copy** authorizes one creation. **Discard** cancels it.
   The Mac needs access to HCP, the pinned Proxmox SSH host and the private
   deployment files. A job waits while the controller is offline. Reviews
   expire after 15 minutes. The CLI uses the same queue and approval rules.
4. A clone takes a new snapshot-mode PBS backup with a unique marker and no
   pruning. The source can pause during backup. The backup remains subject
   to regular retention. A restore uses the exact reviewed volume. The stored
   identity must match the live source. Check PBS verification before approval.
   Privileged containers, hooks, passthrough devices, extra container mounts
   and excluded or unmeasured disks require manual review.
5. The controller requests a new guest with overwrite and startup disabled.
   It disconnects network adapters in the restore request and verifies the
   stopped copy. Review identity, storage, IP settings and service credentials
   before adopting or starting it. Never start an uncertain copy to test it.

From the repository root use these command forms. Replace placeholders before use.

```sh
console/nash copy-check clone VMID lxc HOST NAME TARGET
console/nash copy-check restore VMID qemu HOST NAME TARGET --time PBS_EPOCH_SECONDS
console/nash copy clone VMID lxc HOST NAME TARGET STORAGE
console/nash copy restore VMID qemu HOST NAME TARGET STORAGE --time PBS_EPOCH_SECONDS
console/nash status JOB_ID
console/nash discard JOB_ID
```

The first two commands perform the same read-only destination check as
the dashboard. They do not allocate an ID, queue a job or reserve space.
For clones, compare provisioned disk bytes with each active, enabled pool.
Insufficient destinations are disabled. A nonzero exit means the check
failed or no pool fits. For restores, the controller checks the archived
layout during review. PBS logical size does not establish required capacity.
Copy the exact check or preview command from the form. Queue a preview once.

The controller runs a create-only Terraform provisioner and stores a local
receipt in `terraform/proxmox/artifacts/nash/JOB_ID/recovery`. It does not
import the copy into HCP, grant power permissions or manage the guest after
creation. Keep the job directory private. A partial restore may leave a
stopped guest or allocated disks. Inspect the exact VMID, Proxmox tasks and
PBS records before recovery. Never retry automatically or delete evidence.

## Automation

1. Choose **Terraform** to preview a new unprivileged Debian LXC or a VM with a Debian installer.
   Supply an Ed25519 public key for LXC root access. Complete VM setup through the direct node
   console using the displayed address and gateway. The runner enrolls verified new guests automatically.
2. Choose **Ansible** for LibreSpeed, Show Dashboard, Spot Dashboard or Shlink. Select the full application or
   just service enablement/start. Check mode estimates changes and may report downloads.
3. Review the latest job and choose Apply or Discard within 15 minutes. Apply runs the saved
   Terraform plan or repeats the Ansible selection against current state. Services can restart.
4. Return to either page to check progress after closing the tab. One job runs at a time.
   The last 30 jobs retain up to 60 filtered events each. Catalog filenames below are reference only.

### Launch checks

In **Create VM** or **Create LXC**, check **Estimated capacity** as you
change RAM and disk size. The table subtracts the request from the latest
host and storage inventory. VM estimates include 4 MiB for EFI. Unknown
capacity or an unconfirmed installer leaves the live check to the runner.

For new guests, the CLI and dashboard show live checks in the job log before
Terraform plans and again before it applies. The runner checks quorum, guest
ID and name, the online host’s free RAM, storage type and available space
(including the VM EFI disk), the exact nonempty installer or template, and
the active bridge’s VLAN range. Changed launch inputs require a fresh preview.
A failed check leaves the slot unclaimed. These checks do not reserve capacity,
verify image contents or prove the assigned IP is unused.

### Dashboard enrollment

For new VM and LXC launches through the dedicated runner, the job checks
the dashboard user and token for the guest-specific `NashCloudPower` role
before preview and again before apply. This also applies to CLI slot launches.
A missing assignment blocks creation before claiming the slot.

After Terraform succeeds, the runner checks the live VMID, type, name, node,
template flag, lock, local state and both role assignments. It writes an
identity record under the claimed slot and publishes only IDs, types and
names to `/run/nash-runner/managed.json`. Refresh inventory to see the guest.
A runner restart regenerates that file from configured claims with state
and a successful enrollment record. An enrollment failure after creation
leaves the guest and claim intact. Inspect them before any recovery.

Static identities take precedence. Protected IDs remain excluded. The
controller, recovery copies, access services and guests created outside
the slot workflow never enroll automatically. Check effective permissions
and the exact identity separately before adding a preexisting guest.

### Follow automation jobs

Open **Automation → Automation jobs** or select **Follow job** on a
Terraform or Ansible job. Search the last 30 jobs by ID, actor, guest or
status. The link uses the full job ID and tool. Bookmark it to reopen the
same review after reconnecting. Older jobs cannot approve a newer request.
The runner retains up to 60 events per job. Failed reads retry without
resubmitting the job.

For runner guest creation, **Current guest state** compares the VMID,
guest type, name and host with a live cluster report. During apply it
checks recent activity every five seconds. After completion it searches
the task archive for that host, VMID and job time window. Select a
possible create or start task to follow its log. Confirm the task before
relying on it. A matching task does not prove which client started it.
Guest power state alone cannot confirm that an installer finished.
Use **Refresh** to pick up newly created instances. Check Proxmox and
runner state before retrying a failed or interrupted apply.

### CLI and Codex

From the repository root, use the same runner through SSH. The CLI reads the ignored
Nash Cloud deployment inventory. On another controller, set NASH_SSH to a trusted
SSH alias with administrator access to the same guest. Keep private keys on the controller.
Pocket ID protects the browser. SSH authenticates the CLI.

```sh
console/nash list
console/nash check librespeed --tag services
console/nash status
```

Open Ansible in the web UI to review that check. Discard it before starting another job.
Open **Instances → Create VM** or **Create LXC** to preselect the guest
type. Verify the runner host, storage, bridge, VLAN and media. Both forms
use the same create-only runner as the CLI. An approved plan starts the
guest and enables start at boot. Finish a VM installation in the native
console. For an LXC, supply only an Ed25519 public key. Replace PATH.pub
in the displayed command with the path to that public key.

**Occupied or awaiting reconciliation** means the runner has a claim or
Terraform state. Never remove either to reuse a slot. **Unclaimed** does
not guarantee availability. The dashboard also flags VMID and configured
IPv4 conflicts in its inventory. The runner rechecks the claim, state,
guest ID and name on preview and apply. Verify the address reservation
before approving. Opening the form does not queue a job.

To preview a new guest, choose a reserved ID from the list and run one command.

```sh
console/nash plan lxc ID nc-web01 --key ~/.ssh/lxc.pub
console/nash plan vm ID nc-build01 --cores 2 --memory 4096 --disk 32
```

Use the eight characters beside the job timestamp in the web UI for JOB_ID.
Run `console/nash status JOB_ID` to review it. Run `console/nash discard JOB_ID`
to cancel the review or `console/nash apply JOB_ID` to approve it. Check the target
and the latest events first. A disconnect leaves the job on the worker. Check status
before retrying. Use `console/nash --json list` for scripts and Codex.

### Shared workflows

Nash Cloud keeps one queue, history and approval process. The owner of each
resource keeps its state. The runner handles dashboard guests and all four packaged
applications. The dedicated service handles [resizes](#resize-a-guest).
HCP commands and new HCP guest profiles below are paused after cutover.
The Mac watcher instructions apply only to remaining workstation workflows,
including isolated copies. Keep personal credentials on the Mac.

**Automation jobs**, the guest edit and recovery forms, and `console/nash list`
show Mac watcher check-ins from the last 30 seconds. `guests` covers
guest edits and isolated copies only. `all` includes other controller
workflows. The worker forgets check-ins on restart. A busy controller
can stop polling while it processes a claimed job. Check its job status
before intervening. A check-in does not verify credentials or guarantee
execution. A missing watcher does not affect runner-owned jobs.

1. Run `console/nash publish` on the controller after adding a profile. This sends workflow names
   and tool types to the worker. The web selector lists these alongside runner jobs.
2. Run `console/nash watch` in a foreground terminal to service controller requests. Stop
   it with Ctrl-C between jobs. Without a watcher, run `console/nash work JOB_ID` once
   per waiting phase. The browser displays this command. Use one controller per checkout.
3. Select a workflow in the browser or run a command below from the repository root.
   Controller commands below execute their preview immediately. Use
   `console/nash run NAME` to queue a controller preview for later.
4. Review the job before approval. The watcher also processes approved jobs. Without
   a watcher, process an approved phase with the same work command. Unclaimed approvals
   expire after 15 minutes. A queued request can be cancelled in either interface.
5. Inspect private evidence under `terraform/proxmox/artifacts/nash/JOB_ID/` if a phase
   fails. The controller limits execution time and reports only selected results.
   Check the actual resource state after any interruption. Never retry a partial apply blindly.

```sh
console/nash terraform plan
console/nash ansible-playbook shlink-guests.yml --check
console/nash ansible-playbook spot-dashboard-guests.yml --check
console/nash ansible-playbook librespeed-guests.yml --check --tags services
console/nash deploy terraform/proxmox/NAME.profile.json
```

Use only one command at a time. The HCP workflow blocks existing resource changes,
replacements, drift, provisioners, large plans and direct guest creation. Terraform
may also reject the plan when node placement differs. Preserve prevent_destroy.
The controller verifies the saved plan before apply. For a new guest, use an explicit
VMID and an unused profile name. The deployment helper regenerates the plan from
the reviewed inputs and repeats its creation checks before running Ansible.
A profile with a previous deployment record stays outside that creation path.

To opt into short commands in one zsh session, source `console/activate.zsh` from
the root. Run `terraform plan` or `terraform apply JOB_ID` in terraform/proxmox.
In proxmox, put the exact registered guest playbook name first, followed by
`--check` and optionally `--tags services` for packaged plays. Use the dashboard
or `console/nash apply JOB_ID` for approval. Close the shell to remove these functions.
From terraform/proxmox, `python3 scripts/deploy_guest.py NAME.profile.json --nash`
also submits a preview. Other native invocations, absolute paths and the helper
without --nash bypass the queue. No global shell configuration or login agent is required.

Run `python3 console/test_cli.py`, `python3 console/test_controller.py` and
`python3 console/test_runner.py` for offline policy and handoff checks.

### HCP agent assessment

Keep HCP state in the current workspace. Changing execution mode requires explicit approval.
On December 19 the isolated agent registered and was stopped. The pool had no workspace
grant. The controller and [staged configuration](../terraform/README.md#hcp-agent-staging)
both planned zero changes after reconciliation. The staged plan used a private state
copy on the Mac. A later [temporary agent trial](../terraform/README.md#hcp-agent-staging)
refreshed 117 managed resources with zero changes. The Mac submitted that speculative
run directly to HCP. The trial restored Local mode and removed its temporary permissions.
The dashboard used the Mac controller at the time of this trial. Team access was disabled
at assessment.

A [scoped agent pool](https://developer.hashicorp.com/terraform/cloud-docs/agents/agent-pools)
can supply execution capacity. The dashboard still needs an authorized
[run submission path](https://developer.hashicorp.com/terraform/cloud-docs/run/api).
An agent pool token registers an agent. Keep personal credentials off the agent.
The [API token permissions](https://developer.hashicorp.com/terraform/cloud-docs/users-teams-organizations/api-tokens)
exclude organization tokens from run submission and configuration creation.

Before proposing a switch, verify these prerequisites.

1. Establish a dedicated identity that can submit, read and confirm runs for only this workspace.
   Keep automatic apply off. Restrict the pool to this workspace.
2. Build an isolated, allowlisted configuration directory. The controller root contains private
   .env files, retained plans, state snapshots, media and deployment artifacts. Never upload that root.
   Check the staged files for secrets. Replace controller-specific public key paths in ISO and PXE inputs.
3. Give the agent its own credentials, pinned CA and constrained access. The existing dashboard token
   covers new slots only. PXE and ISO helpers also need Python, SSH, rsync, xorriso and media space.
   The shared console guest had only 2 GiB RAM at assessment. Follow the
   [agent requirements](https://developer.hashicorp.com/terraform/cloud-docs/agents/requirements)
   and provision capacity separately for media builds.
4. Preserve prevent_destroy and reconcile node placement before permitting any apply.
   Verify a speculative plan first. Keep the existing controller available for rollback.
   The deployment helper also runs local PVE checks and configuration steps outside Terraform.
   Agent execution alone does not relocate those steps.

### Install the worker

Use the dedicated guest inventory from Deploy. Place protected runner.json and known_hosts
beside ca.pem in the private directory. Populate runner.json with endpoint (PVE HTTPS base URL
ending in /), node, bridge, vlan, gateway, dns (array), storage, lxc (template ID), vm (ISO ID),
slots (string VMID to reserved CIDR), and targets keyed by librespeed and show_dashboard
(each with id, name and address). Check cluster, HCP, retained installations, local definitions,
DHCP and static assignments before allocating slots. Keep this file on the provisioning controller.

Create a dedicated privilege-separated PVE token. Grant the user and token PVEAuditor at root,
PVEDatastoreUser on the destination datastore, PVESDNUser on the bridge VLAN and TerraformGuest
only on each reserved VMID. Deliver the full token ID, equals sign and secret over a protected
channel to root-only /etc/nash-runner/provision on the guest. Never copy personal keys or HCP logins.
Pin all target SSH host keys by address from a trusted management channel.

For dashboard enrollment set `RUNNER_ENROLLMENT` to true in private cloud.json.
Set `dashboard_token_id` in private runner.json to the dashboard token ID
only, without the equals sign or secret. Deploy both configurations.
Reserve each new slot as above. With a signed grant on the configured PVE
node, run the following from the repository root for that approved empty VMID.

```sh
python3 console/slot_access.py "$VMID" --grant
python3 console/slot_access.py "$VMID"
```

The first command assigns the management role to both dashboard principals
on that reserved path only. The second checks the assignment. The runner
cannot grant ACLs. Never reuse a reserved ID for a different guest. Revoke
both sets of ACLs before retiring a slot. Do not erase claims or state.

Add spot_dashboard and shlink to targets. Supply the existing private Spot and Shlink
variable files in their deployment directories. The playbook selects the application
settings and encrypts them on the runner with systemd-creds. The unit decrypts them at
startup. The host key lives on the same system. Protect the guest disk and its backups.
The worker leaves the Spot environment file on the existing application guest.
Restore that file separately before using the worker on a replacement guest.
Do not copy collector tokens, Mac SSH keys or Terraform credentials to the worker.

From proxmox/ run the following before the web playbook and after updating packaged plays.

```sh
ansible-playbook -i ../terraform/proxmox/artifacts/deploy/nash-cloud/inventory.yml nash-runner.yml
```

Authorize each generated /etc/nash-runner/TARGET.pub only on that target's root account with
`from="RUNNER_IP",restrict`. These keys have root command access on their assigned guest.
After adding the applications, run `console/nash publish` on the Mac to refresh the
controller catalog. Run `console/nash check spot_dashboard` and `console/nash check shlink`
one at a time and discard each review. Both runs must enter checking without a Mac watcher.
The worker pins the host key, checks hostname and passes only fixed playbooks, tags and inventory.
The web user has group access to the RPC socket. Only the worker loads provisioning credentials.

Keep /var/lib/nash-runner private and backed up. Each VMID has its own locked local Terraform
state. An apply attempt claims its slot even on failure. Inspect live PVE and local state before
manual recovery. Never erase a claim to retry a partial create. A service restart invalidates
open reviews and interrupts work. Check for active jobs before deployment. To retire the worker,
stop and disable nash-runner, revoke both target keys and PVE token/ACLs and retain state.
Verify with python3 test_runner.py from console/, check both preview types and discard each.
Do not run a live apply as a smoke test.

## Deploy

Use the [Terraform guest workflow](../terraform/README.md#create-a-guest-and-install-its-application)
with the application identifier `nash_cloud`, name `nash-cloud`, two cores, 2048 MiB RAM and an
8 GiB disk. Verify the allocated static address, guest identity, template and provider permissions.
Review the creation-only plan. Never apply a full plan that changes unrelated guests.

Prepare the following protected inputs under
`terraform/proxmox/artifacts/deploy/nash-cloud/private/` with directory mode 0700 and files 0600.

| Input | Purpose |
| --- | --- |
| cloud.json | Private settings described below |
| ca.pem | PVE cluster CA for the API endpoints |
| pbs.pem | Trusted PBS certificate for its DNS name |
| tls.crt, tls.key | Guest HTTPS certificate for DNS name nash-cloud and its private key |

Register a standard public Pocket ID client with mandatory S256 PKCE, consent and the exact
`https://console.example.org/callback` URL. Set `CLIENT_ID`, `ISSUER`, `ORIGIN` (HTTPS without a trailing slash),
`SUBJECT` (owner's immutable Pocket ID subject), `PROXY` (the proxy source IP),
and a randomly generated `SECRET_KEY` of at least 32 bytes in the JSON. Only this subject can use the console.
Session cookies are host-only, secure and valid for four hours. Sign out clears the application session.

Set `PVE_HOSTS` to an array of management addresses covered by the cluster certificates.
Use a dedicated privilege-separated token in `PVE_TOKEN` with the PVE token ID, equals sign and secret.
Grant both principals PVEAuditor at root, plus VM.Audit, VM.PowerMgmt, VM.Console, VM.Migrate, VM.Snapshot and VM.Backup on
each explicitly approved guest path. On the Mnemosyne storage path only,
grant both principals non-propagating PVEDatastoreUser for manual backups.
The token can delete local snapshots. The dashboard requires separate confirmation.
Review group membership, privilege separation and protected IDs after changes.
The guest-level ACL replaces inherited permissions. Set `PROTECTED` to an array of excluded integer VMIDs.
List each approved infrastructure guest in `MANAGED_GUESTS` with its exact identity.
Put its integer VMID in `ACCESS_SERVICES` for the additional lockout acknowledgment.
Remove only those approved VMIDs from `PROTECTED`. Check both PVE principals.
The controller stays outside dashboard management. Never grant the role at the cluster root.
Restrict PVE firewall access to TCP 8006 from the console address.

Set `PBS_HOST`, `PBS_IP`, `PBS_STORE`, `PBS_NS` and `PBS_TOKEN` (token ID, colon and secret).
Grant the PBS user and token DatastoreAudit only at the selected namespace.
Allow TCP 8007 from the console address. This keeps backup listing independent of PVE disk allocation privileges.

Build on the controller with Node.js 22.12+ and npm. From the repository root run:

```sh
cd console
npm ci
npm test
npm run build
python3 test_collect.py
python3 test_guest.py
python3 test_guest_edit.py
python3 test_guest_copy.py
cd ../terraform/proxmox
python3 scripts/deploy_guest.py nash-cloud.profile.json --plan-only
```

For a new guest, review the plan before running the same command without `--plan-only`.
For software updates on a provisioned guest use:

```sh
cd ../../proxmox
ansible-playbook -i ../terraform/proxmox/artifacts/deploy/nash-cloud/inventory.yml nash-cloud-guests.yml --check --diff
ansible-playbook -i ../terraform/proxmox/artifacts/deploy/nash-cloud/inventory.yml nash-cloud-guests.yml
```

Follow the [private proxy instructions](../proxmox/docs/local-services.md#nash-cloud).
Verify systemd status and zero unexpected restarts. Repeat the playbook and check for zero changes.
Run `python3 test_console.py` in an isolated Debian test directory with server.py, host_updates.py and collect.py.
This exercises Gunicorn over loopback with fake PVE data and no production credentials.
Run `python3 test_server.py` with the Debian runtime dependencies or pipe the test via
SSH to `cd /opt/nash-cloud && python3 -` on the guest. The test uses dummy credentials and a mocked power endpoint.
Verify that anonymous API requests fail and that the owner can view guest data.
Compare restore point counts with PVE. Do not power-cycle workloads during verification.

To suspend access, stop the Nash Cloud unit and revoke its API tokens. For software rollback,
rebuild the last known working revision and reapply the guest playbook. Keep credentials private.
