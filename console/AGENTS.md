# Nash Cloud

Follow the [deployment and test guide](README.md). Keep the collector read-only.
Keep host package writes in the separate host worker. Require one session-bound
review, typed host name, exact package plan, quorum and both hosts online.
For Update and reboot only, require one session-bound evacuation plan before
installing. Require separate acknowledgment for each access service. Exclude
stopped guests. Block the entire plan on any refusal or aggregate shortfall.
Recheck every move, serialize submissions and verify task and placement.
Never repeat an uncertain submission. Recheck packages and the empty host.
Only offer a reboot after a successful opted-in install. Require a separate
single-use confirmation in the original session. Check both hosts for active
tasks. Verify a changed boot ID, quorum and services before releasing the queue.
Never replay a reboot or install, remove packages or update guests. Preserve
the single web process, persistent queue and per-host HTTPS credentials.
Run test_host_updates.py with simulated installation and reboot.
Limit PVE API writes to managed guest console connections, power, reviewed single-guest migration, approved host evacuation, snapshot creation and deletion,
one Mnemosyne backup, individually approved controller jobs and the separate
worker's approved single-create plans.
For interactive consoles require exact Origin, Pocket ID owner, running state,
MANAGED_GUESTS, live identity and VM.Console. Use the guest VNC proxy only.
Keep disruptive controls separate from routine actions. Preserve their
individual reviews. Log line highlights must never decide task status.
Share action eligibility between the instance menu and guest panel. Bind
review shortcuts to a unique ID, type, name and host. Only preselect the
action. Never submit from navigation, skip access acknowledgment or carry
a review handle in the URL. Preserve instance filters when returning to the list.
Use the Nash Cloud brand links for home navigation.
Keep resource and task details on bookmarkable pages with navigation and
Live tasks available. Keep role comparisons and replication backup output
inline. Check browser Back, focus return, filters and archive links.
Bind detached console links to a unique VMID, type, name and host. Require
a new acknowledgment for access services in each tab. Never copy session
data, authorization or connection secrets into the link. Test navigation
and disconnection with simulated guests.
Never expose PVE tickets or API tokens. Mock all console connections to PVE.
Test keyboard and pointer blocking in View only, full-screen exit, shortcut
modifier release and reconnect with a simulated RFB endpoint. Never capture
console contents or forward shortcuts while input is disabled.
Keep noVNC quality, compression and fallback cursor preferences in memory.
Test encoding requests against a simulated RFB peer. Do not resize guests.
Pan only at native scale with View only enabled. Verify the noVNC canvas
scroll container after upgrades. Test drag, touch, wheel and keyboard scroll
against simulated VM and LXC peers. Assert zero guest input during panning
and preserve scroll position when returning to interactive mode.
Keep on-screen modifiers local until a supported key is selected. Release
them in reverse order even on errors. Clear selections on hide, View only
and disconnect. Keep on-screen key labels, US keysyms and physical key
codes aligned. Block Ctrl+Alt+Backspace at both selection and dispatch.
Do not buffer text or copy from the clipboard.
Run test_console.py on Debian. Keep the single-process limit for session revocation.
Keep approved access services in ACCESS_SERVICES and MANAGED_GUESTS.
Require the additional lockout acknowledgment on power, reviewed writes,
guest automation previews and consoles. Preserve the controller exclusion.
Read quorum directly from cluster status. Never calculate it from configured
votes. Match node IDs and names together. Keep failed sections independent,
preserve explicit zero options and exclude private descriptions and location.
Read users, groups and token metadata only through fixed inventory endpoints.
Exclude token values, comments, contact details and personal names. Match
direct assignments by both type and exact ID. Preserve unknown expiry and
unavailable ACL reads. Do not equate assignment counts with access.
Compare exact privilege names between roles. Match assignments by complete
role ID, count distinct paths separately and preserve unavailable reads.
Never infer effective access from comparisons or assignment counts.
For ACLs expose only path, identity type, identity, role and propagation.
Read effective permissions only for the dashboard identity on an inventory
path. Never accept a caller-supplied principal or ACL path. A propagation
flag of zero still grants the privilege. Do not infer grants from role lists.
Keep live identity, permissions, expiration, single-use confirmation and native
migration checks. Never forward arbitrary PVE paths or parameters. Keep Ansible limited to the packaged applications.
Allow raw LXC settings during migration only for exact private CPU and
NUMA profiles, the two approved privileged media profiles or the exact
unprivileged TUN router profile. Verify both hosts and the ordered raw settings.
Never renew the router digest automatically. Require the access warning.
Keep TUN and shared mount exceptions bound to exact private guest and host
profiles. Require native review for all other privileged custom mounts.
Never renew a privileged configuration digest automatically.
Require a single-use review for VM pause and resume. Reject HA guests.
Check live QMP state at review, confirmation and task completion for both.
Use a single-use review and typed guest name for VM hard reset.
Expose only creation seconds and registration time converted from milliseconds
from managed guest meta. Never expose raw metadata or UID. Only creation
time can trigger a pre-creation warning. Keep earlier archives selectable
under existing recovery gates and show the warning in both destination checks.
Match backups to current guests by VMID and guest type. Keep unmatched records
in the global list. Restore links only preselect a unique, exact volume.
For manual backup review, read enabled job membership again at confirmation.
Require exact guest type and VMID, unique device IDs and agreement across
matching reports. Explain missing selections without claiming archive contents.
Keep backup arguments fixed and never derive them from schedule information.
Never substitute another backup when a link becomes stale. Global and guest
history shortcuts must use existing review and approval flows.
Expose only PBS verification state and protection flags for recovery status.
Use native included_volumes for schedule coverage. Show device IDs and allowlisted
reasons only. Treat failed membership reads as unknown and exclude disabled jobs from totals.
Keep task identifiers, comments and owner details out of backup responses.
For retention use GET only on prunebackups. Require one managed guest,
an enabled Mnemosyne job and current included_volumes membership.
Read the policy from Proxmox. Never accept client policy overrides.
Bind results to the exact backup group, timestamps and protection flags.
Reject partial or inconsistent results. Share retention_preview with the CLI.
Never expose deletion or grant additional privileges for this view.
Use PBS snapshot file metadata only. Map known components and disk IDs on
the server. Never expose arbitrary filenames, logs, keys or file contents.
Exclude EFI and TPM from data disk counts. Keep verification independent of payload.
Require a unique archive match. Keep unknown sizes and encryption modes unknown.
Use the same archive component view for restore selection and backup details.
Match comparison records by store, guest type, VMID and unique volume and
time. Compare only known, unique component labels. Do not treat unknown
sizes or encryption modes as equal. Changing the comparison must never
change the recovery target or trigger a destination check.
Compare VM disk IDs only against matching guest type, ID and host. Suppress
comparisons on failed config reads. Never infer per-mount LXC inclusion.
Report a verified backup lock before a transitional power state. Do not
infer guest membership from a host backup task or success from a transfer
percentage. Read backup events through existing task handles. Require an explicit
per-guest finish marker for completion. Link only a unique Mnemosyne
archive match by type, ID and exact timestamp. Never infer schedule
membership or restore success from a task result. For manual backup
completion require the tracked single-guest task, ordered log markers
and a unique matching storage record. Report PBS verification separately.
Never retry a write when confirmation fails.
For restore point lookups search both live and archived vzdump tasks
across hosts, including tasks without a VMID. Require contiguous log
pages and a unique matching archive marker. Keep unfinished attempts,
guest results, batch outcomes and PBS verification distinct. Cancel
requests when the user closes the view or changes the selected point.
Match live guest task suggestions by source host, VMID and compatible
task type. Label batch backups separately and never infer lock ownership.
Keep only recognized LXC sync amounts, durations and phase labels.
Keep processed and uploaded amounts separate and preserve zero in LXC
progress lines. Never derive completion or a percentage from either value. Guest
resume does not mean backup completion or lock release.
Keep VM phases, bitmap states and byte counts scoped to explicit QEMU
attempts. Accept only known device IDs and event formats. A freeze or thaw
request does not confirm guest state. Backup validation does not prove
PBS verification or completion.
For backup selection events, keep only recognized device IDs for the
current guest type and attempt. Deduplicate repeated events across pages.
Never retain storage or mount paths in the summary. Keep reported selection
separate from PBS payload and reject conflicting archive markers.
For Cloud-Init use only the VM cloudinit metadata endpoint, never the generated
dump. Hide login fields, SSH keys and custom snippets. Classify raw LXC mounts
and peripheral options on the server without forwarding their values.
Build snapshot support rows from all instances. Keep failed reads distinct
from empty lists. Match snapshots by host and ID. Reuse guest action gates
and open review forms only. Keep PBS verification separate from local support.
Use current config for snapshot reviews. Keep pending values, paths, ISO
names and raw mount details out of notes. Never infer coverage from backup flags.
Keep memory snapshots opt-in for running VMs. Recheck runtime, storage
and available capacity before submitting. Never create a snapshot for testing.
Check live managed guest identity for each firewall log page. Use PVE's
total to read the latest 200 events. Preserve the exact VMID prefix check
and sensitive-line filter. Stop polling on pause, collapse or navigation.
Resolve named IP sets and firewall groups against their own live scope.
Limit inline group inspection to one level. Read only macro names and
descriptions. Keep implicit ports and unresolved references distinct from
explicit list and range matches. Never infer ports from macro descriptions.
Keep adapter flags separate across datacenter, guest, current and pending
settings. Show unscoped rules alongside exact interface matches. Retain
orphan interface references and distinguish missing reports from empty
lists. Resolve ipfilter-netN only in that guest's IP sets.
Keep rule positions local to each scope. Show partial read failures, keep
group definitions distinct from references and never infer packet delivery
from rule flags. Resolve ambiguous aliases separately for each scope.
Keep comments and digests out of responses. Separate explicit flags from defaults.
Keep reported addresses separate from configured values. Resolve bridge and
VLAN only for a unique MAC within the guest. Preserve partial failure reporting.
Keep live usage on the single allowlisted cluster resources read. Match
VMID, type, name and host. Reset rates after failed reads, pause, moves or
counter resets. Never treat missing values as zero. Stop polling on navigation.
For single-guest I/O, read status/current on the inventory host and
guest type only. Check managed identity, running state, name and VMID.
Keep only numeric counters for recognized disks and the VM's own tap
devices. Show failure counts only when accounting is enabled. Use uptime
deltas and discard stale baselines. Never infer LXC device counters from totals.
Use only status/current for live guest charts. Require the guest identity
and validate numeric balloon fields and pressure percentages. LXC pressure
can arrive as decimal strings. Never expose the raw monitor, device paths
or process IDs. Reset live history on identity or runtime state changes,
nonadvancing uptime, long gaps, pause and failed reads.
For guest CPU comparisons match the current name on the inventory host.
Allowlist numeric affinity and cpuset lists only. Keep pending settings
separate from current pinning. Distinguish unavailable host data from
missing flags or models. Never use the display to bypass migration checks.
Allowlist nested host status fields. Keep free and available memory distinct.
Drop failed host samples and show missing Secure Boot data as unknown.
Keep bridge comparisons read-only. Match the exact bridge on each host,
check complete VLAN ranges and flag unavailable reports separately. Never
use these results to bypass a migration or guest review.
Scope interface dependencies by current host and exact bridge. Trace only
configured members, retain disconnected adapters, count each guest once
per interface and flag failed guest configuration reads. Reuse the selected
host report for cross-host comparisons.
Restrict agent reads to network interfaces, OS metadata and filesystem usage.
Use the shared network field filter for guest settings and comparisons.
Bind network and interface detail reads to the selected host. Match live
addresses in the comparison to current adapters only. Keep pending removals
and omitted settings distinct. Check current and pending bridges separately
and exclude ipconfig entries and removal markers from bridge checks.
Keep operation locks out of snapshot comparisons. Separate pending option
removal from an explicit zero and do not infer omitted defaults.
For pending changes, preserve zero values and removals. Use the settings
allowlist and sanitized device summaries. Count unknown changes without
disclosing keys or values. Never count failed or mismatched reads as clean.
Build the hardware table from one pending configuration read. Check host,
unique keys, VMID, kind and current name. Omit unknown unchanged entries.
Keep row actions inside the existing editor gates. Never queue from a row.
Recheck the selected disk and volume before offering its preview.
Use the settings allowlist and sanitized network and disk fields for
snapshot comparisons. Require unique names on the same guest and host.
Match both selected creation times to inventory and the live snapshot
configurations. Reject busy, duplicate, stale and cross-guest selections.
Never silently substitute current settings for a missing second snapshot.
Use snapshot_impact for read-only recovery checks from both interfaces.
Match managed identity and live snapshot time before comparing attachments.
Exclude optical and unused devices. Never infer disk coverage from a volume
ID. Link only a unique verified newer backup with matching type, VMID and
timestamp. Do not expose raw paths, lock values or pending setting values.
Check saved disk storage and adapter requirements against the current host
only. Reuse the migration bridge and VLAN checks. Keep changed network field
names separate from values. Failed host reads must leave checks unavailable.
Build ancestry from parent names. Preserve all records in a flat view if
parents are missing, names repeat or the graph has cycles. Treat current
as a marker and never offer snapshot operations on it.
Bind deletion links and web reviews to guest identity, host, name and
creation time. Recheck live ancestry and snapshot configuration during
review and confirmation. Preserve typed confirmation and reject stale,
duplicate, missing or busy entries. CLI guest-check remains read-only.
Use simulated deletes only. After snapshot writes, require the stopped OK
task to match the host, operation and guest. Check a unique current marker.
Verify creation against the exact archived task window, saved configuration
and requested RAM mode. Never expose state volume paths or assume success
from missing history. Verify deletion removed parent references as well.
For host storage listings resolve the node from inventory. Return only IDs,
type, content, active, enabled, sharing and byte counts. Keep disabled,
out-of-scope and failed reads distinct. Compare content as unordered values.
Never sum shared capacity across hosts or substitute a different host for
an explicit storage link.
Verify the storage and node pair from inventory before reading status or history.
Use cluster resource pool IDs for guest grouping. Keep them separate from
storage IDs. Match complete tags and count distinct guests across groups.
Keep instance identity, host, state and action access visible at narrow
widths. Search complete records and retain full columns for inspection.
Filters must not change guest identity or authorize guest actions.
Use the existing resource links for tree navigation. Give each tag membership
a separate tree ID. Keep hosts with zero guests and unmatched attachments
visible. Never expose the source paths of bind mounts.
Read PBS pool contents through the selected host and pool. Exclude notes and
verification task IDs. Never infer a datastore match from VMID and time alone.
Keep local pool attachments host-specific. The pool browser uses guest
configurations because storage content listings can hide attached disks.
Link ISO drives only by exact volume ID and matching host or shared storage.
Resolve LXC catalogs through a host and pool that advertise vztmpl. Keep
catalog and storage failures distinct. Match exact volume IDs and never
forward source URLs. Launch links require a unique file and matching
runner placement. Keep the runner in control of media selection.
Show standard Proxmox disk IDs only for recognized volume names. Match
references by exact storage and volume ID on the selected guest and host.
Share disk_check between the CLI and dashboard. Require live managed identity,
a recognized attached data volume, and a different destination on the same
host. Match the dashboard volume ID. Use GET only. A report cannot authorize
a move, stop a container or retire the source disk.
Compare disk capacity only for one unchanged current attachment. Reject
pending replacements and removals. Check content, active status and free
space on the exact host. Never infer move eligibility from free space.
Recheck snapshot creation times and flag incomplete reads. Never infer
that a disk can be removed from missing configuration references.
Compare only allowlisted disk fields. Preserve explicit zeroes, absent
flags and reported units separately. Never infer an effective limit or
backup coverage from missing settings. Scope disk reads to the selected
host and snapshot choices to verified exact volume references.
Never expose host paths or raw disk specifications. Keep unused disks and
optical drives out of migration, memory snapshot and disk growth calculations.
Restrict history to the five PVE periods and AVERAGE or MAX. Pressure
samples are percentages. Leave missing samples and zero capacities blank.
Share one history request and time axis across charts. Retain empty time
slots in the coverage denominator. Expanding a metric must reuse the data.
Expand only configured enabled schedules with Proxmox schedule-analyze.
Keep incomplete calendars and unknown guest selections visible. Never infer
a running job or a lock conflict from coincident planned starts.
Match replication reports against the job ID, VMID, guest type and both
hosts. Treat disabled failure counts as historical. Never infer success
from an enabled schedule. Revalidate managed identity and the source job
before each log read. Keep comments, command lines and credentials hidden.
Only record finished attempts from verified enabled jobs. Require last_try
and duration. Never reuse a previous duration for a running job. Compare
source host task intervals only and keep missing activity distinct from no match.
Do not schedule a sync to test monitoring.
Join live HA status, rules and inventory by full service ID, including the
guest type. Keep requested, observed and inventory fields separate. On a
failed read, remove stale success results. Preserve disabled rule labels.
Flag hosts outside inventory without changing affinity or migration checks.
Include rules without service records. Keep explicit zero host priorities.
Only compare a reported host to an enabled strict node rule. Never substitute
the inventory host for a missing HA report or infer migration eligibility.
For startup order, verify the host in inventory. Read current settings,
host delay and live HA policy. Show failed reads, separate HA-managed guests
and preserve zero priority and delay. Test numeric VMID ties, reverse
shutdown and ignored services. Never call startall or stopall.
For host sequence checks use GET only and collect.review for each managed
guest. Never issue approval tokens or submit operations. Match the returned
identity, state and action before offering individual review links. Clear
old results on retry and count hidden selections.
Read cached packages with GET only. Keep source paths, URIs, options,
free-text messages, subscription keys and server IDs out of responses.
Match repository notices by file and index. Keep absent channel flags
distinct from disabled channels and failed subscription reads.
For service monitoring, match the host and unit name. Separate missing
units from failures. Drop failed hosts from totals and comparisons.
Stop polling on pause, collapse and navigation. Do not fetch host journals.
Build host network paths from the same host response. Handle missing
members and cycles. Exclude free-form options, scripts and comments.
Request every PCI class so bridge functions are visible. Scope IOMMU groups
to one host, preserve group zero and never treat a missing group as zero.
Keep PCI inventory read-only and independent of migration authorization.
Recheck a unique PCI address on its inventory host before reading mediated
device types. Require the displayed IDs to match and preserve zero counts.
Use native check-node reads for PCI, USB and directory mappings. Compare
the full visible ID set and configuration digest per host. Expose only
mapping IDs, explicit flags and classified results. Never forward paths,
digests, descriptions, serial numbers or raw messages. A missing report
does not mean a missing mapping. Never grant Sys.Modify for USB inventory.
For SMART, bind opaque selections to the host, current device path and
hardware identity. Never accept a caller-provided device path. Resolve
ZFS pool names from the live host list. Keep serial numbers, WWNs, by-id
names, raw SMART text, pool messages and file paths out of reports.
Preserve unknown member mappings and missing counters. Do not initiate
a SMART test, scrub or feature upgrade.
Keep inspection routes read-only and field-allowlisted. Resolve hosts and guests
from inventory. Never return raw storage configuration, private keys or passwords.
Require a single-use review and typed confirmation for force stop or deletion
of one local snapshot. Enforce MANAGED_GUESTS and live ACLs. Never force
metadata removal, skip locks, delete a guest, or roll it back.
Run check_guest_actions.py after guest control changes. Inspect all refusals.
Reuse the runner's create-only workflow for both Instances launch forms.
Prepare dashboard ACLs only for explicitly reserved unused VMIDs with
slot_access.py. Never grant permission management to the runner. Verify
both dashboard assignments before preview, apply and enrollment. Require
successful creation, exact live identity, claim and state before publishing.
Keep static identities, protected IDs and the controller exclusion intact.
Never infer enrollment from tags, names, job history or existing state alone.
Expose only slot occupancy and approved placement fields. Keep claimed
or state-bearing slots unavailable at preview and apply. Never clear a claim.
Keep launch estimates advisory. Match local storage and images to the
selected host and count shared images once. Show unknowns for missing data.
Check live quorum, identity, host RAM, disk space, installer and VLAN
before plan and saved apply. Compare launch inputs before claiming a slot.
Strip SSH key comments and omit public keys from history and CLI examples.
Resolve bookmarked jobs by full ID and tool. Permit review actions only
for the current job. Retry failed reads without replaying writes. Match
creation task suggestions to guest identity, host, VMID, type and job
window. Use existing task handles. Keep warnings visible after completion.
Never send credentials to the web process from the worker. Run test_runner.py.
Use only previews on the live worker during verification and discard them. Preserve the proxy,
Pocket ID subject, exact origin, live guest identity, state and action checks.
Keep one Instances page for VMs and LXCs. Preserve old Containers links. Derive the power request type from the selected guest.
Allow only one reviewed user tag addition or removal on a managed guest.
Preserve iptag numeric labels and all unrelated tags. Only the temporary plan
copy may omit tags from that guest's ignore list. Verify exact tag differences,
live tags, drift, identity and the review seal. Never persist the exception.
Check staged lifecycle overrides too. Preserve template ignores, retired guest
filters, replacement triggers and prevent_destroy. Refuse a tag plan when
the indexed resource has another instance. Keep module runtime_tags outside
installer inputs and preserve all other private variable entries.
Match boot sources by VMID, name, host and device. Display only unique
matches from the sanitized inventory. Submit only device IDs.
Read live hardware fields before offering a preview. Keep cores per
socket separate from the total. Match one disk to inventory by guest,
host, device and volume. Exclude optical media. Fail closed on missing
or conflicting settings. Check pending changes again in the controller.
Require the prior Terraform value to match live hardware. Do not change
CPU limits, balloon targets or swap with a hardware edit.
Allow reviewed VM boot_order permutations only. Require matching live,
declared and planned prior order, attached devices and no pending boot or
device changes. Preserve every device and reject changes outside boot_order.
For installed PXE and ISO guests, match both name and VMID. Use the module’s
disk-first default when runtime_boot_order is absent. Never change the boot
method, installation identity, retired entries or installer triggers.
Test previews and mocked applies only. Discard live preview jobs.
For pilot and Minecraft router edits, require the fixed module hostname and
the private VMID. Use only the corresponding runtime variable for memory,
disk growth or startup. Keep installed VM growth and startup outside installer
inputs. Require a single in-place change and preserve the disk backup checks.
Allow onboot edits only for managed non-HA guests with one literal Terraform
boot flag. Reject even ignored HA registrations and changes to running state.
Keep web recovery checks and copy-check read-only. Share clone layout,
destination storage and unique PBS record checks with the controller.
Compare persistent guest UIDs in controller memory only. Bind just the
verdict to the sealed plan. Reject malformed, duplicate or conflicting UIDs.
Warn on missing identity for historical restores. A fresh clone backup must
retain any known source UID. Never expose the UID in events or receipts.
Accept an absent template flag or explicit zero. Reject other values.
Never infer restore capacity from PBS logical size or current guest disks. Only the Mac controller may execute
approved edits and isolated copy jobs. Require the private approval gate or
explicit operator opt-in and a separate approval for every plan. Preserve the
deployment lock, reserved VMIDs, no-overwrite checks, stopped state and disconnected
networking. Never add destructive recovery, fallback IDs or automatic retries.
Preserve the generic HCP guard and the dedicated worker's separate state.
Run test_guest_edit.py, test_guest_copy.py, test_guest.py and test_server.py.
Use the same live capacity reads for migration checks and individual reviews.
Require a unique destination HA manager with both maintenance flags clear.
For active HA registrations match the exact service ID, source and stable
requested and observed state. Block running replication for the guest.
Match replication by job ID, type, guest, source, target and disabled state.
Keep raw errors, timestamps, comments and process IDs out of migration plans.
Read the destination network and storage again at confirmation. Require
each adapter to match one active Linux bridge. Validate every tag and
trunk ID against complete ranges. Flag upstream trunk checks separately.
Reject pending disk or adapter changes and disabled, ambiguous or
incompatible stores. Preserve the exact bind mount exception.
Keep free-space samples outside the approval plan. Recheck every limit during
confirmation. Never count shared volumes toward local disk requirements.
Keep migration selections in memory per source scope. Reconcile each by
unique guest ID, name, type, source, power state and eligible destination.
Never persist approval handles or results with selections. Never silently
replace a stale selection with all eligible routes.
Keep selected routes visible in the counts after filtering. Require all
selected routes to pass before summing capacity. Use minimum free space
per destination and resource. Never submit a batch from the check page.
Use single-use guest reviews for start, shutdown and reboot. Keep the direct
power endpoint retired. Recheck locks, digest, permissions and runtime before
submission. Preserve access-service acknowledgment and task tracking.
Keep guest-check read-only. Validate the guest identity, state, action and
snapshot parameters. Use collect.review without issuing approval tokens.
Generate shell-safe CLI commands. Distinguish a boot order preview from
a read-only check. Copy only changed permutations of existing VM devices.
Bind copied migration commands to the selected VMID, type, host, name,
state and target. Use only shell-safe values. Reject duplicate guests.
Share migration_check with the CLI. Keep aggregate limits consistent with
the browser and return a nonzero exit code for incomplete or short capacity.
Keep migration checks read-only. Use the same live review for each managed
guest and known peer without issuing approval tokens or queuing tasks.
Treat stale inventory and unavailable checks separately from refusals.
A destination link may only preselect a peer. Outside host evacuation, preserve individual review,
access-service acknowledgment and confirmation.
For host CPU VMs, run destination checks before offering shutdown guidance.
Never issue a live migration review for a running host CPU VM. Keep offline
guidance tied to one VM identity and host pair. Require fresh, separate
reviews for shutdown, stopped migration and startup. Never chain writes.
After migration changes, run check_migrations.py against the deployed service.
Account for every guest and peer. Inspect each refusal and recheck temporary
locks. Separate successful reviews from completed migration tasks.
Keep power tracking handles opaque. Never return a raw UPID to the browser.
Bind tab storage to VMID, name and type. Retain the selected log after
completion until hidden or superseded. Verify unique identity, host and
power state after a successful task. Report warning exits separately.
Keep migration summaries on the filtered task stream. Use only reported
disk percentages. Separate VM state, downtime and ZFS estimates. Do not
infer completion from a transfer, a phase marker or end of log.
Keep inline log selection across host refreshes. Retry transient task status
reads only. Require unique guest identity, host and power state for migration
completion. Share verify_placement with guest-check placement. Require a
stopped native task with OK exit, current destination config without a lock,
matching runtime and stable managed HA placement before reporting success.
A matching HA transfer is a log suggestion only.
Download only through the same owner-protected task pages. Freeze the
line count at the click, verify contiguous numbering and never save a
partial file on failure. Keep task references out of filenames and avoid
persisting content in app storage. Test downloads with synthetic logs.
Keep earlier log pages separate from the live cursor and progress parsers.
Classify only native stopped-task exit results. Never expose raw exit text.
Share the existing activity poll with the Live tasks panel. Keep the selected
row in memory across routes, including its non-enumerable reference. Stop
panel reads on collapse and keep the standalone console free of polling.
Keep task logs behind the same owner session. Resolve task references only
from PVE inventory or paginated node task lists. Verify node and guest ID
before registering archived log handles. Never accept a caller-supplied node, task ID or API path.
Resolve archive filters against inventory and fixed task API parameters.
Verify each host and VMID before registering a batch. Never return a partial
archive as complete. Filter sensitive status text as well as output lines.
Reuse the archive filters in resource panels. Keep guest VMID or host fixed
when searching and paging. Clear output on a query change and preserve
the non-enumerable task handle when selecting a row or following a transfer.
Test incremental reads on a live task and verify completed output separately.
Mock every guest write, including power.
Use only read-only preflights for live verification. Keep the single threaded
Gunicorn worker process for in-memory reviews until they have a shared store.
Run the offline tests and production build after changes. Keep guest configuration
allowlisted. Never commit credentials, inventory snapshots or generated builds.

Only the SSH administrator can announce all or guests through poll.
The nash-resize peer UID can poll resize and can only claim, report and
publish fixed progress for the current hardware job after explicit cutover.
Keep the dedicated SSH key on the controller and restrict its forced command
to the queue bridge. Never grant approval via this account.
The dedicated controller now owns state. Keep HCP locked as a recovery
copy. Do not disable the controller or unlock HCP to retry a job. Require
both locked roots in recovery archives, verified pre/post PBS receipts and
a current Proxmox reread. Never use the ignored PBS placeholder for applies.
Repeating an active resize returns the same job without extending its review.
Check effective guest and storage privileges before disk reviews and again
at apply. Require VM.Config.Options for LXC growth per approved guest only.
Non-propagating grants have value zero. Never expose raw apply logs.
Recheck the plan and state after PBS acknowledgment. Preserve pending
mount options and compare live and recorded hardware even on apply failure.
Retry only saved result delivery after a disconnect. Never replay an apply.
Run test_runner, test_controller, test_guest_edit, test_resize_backup and
test_cli with mocked writes.
Use worker monotonic time and expire check-ins after 30 seconds. Polling
must never claim work, renew reviews or persist client details. Distinguish
a claimed job from a recent poll. Keep manual processing available.

For Nash Cloud automation requests from Codex, use `console/nash` from the
repository root. Check `console/nash --json list` first. Review the exact job
before an authorized apply. Use `console/nash follow` and `console/nash approve`
for resizes. Never claim these from a workstation. HCP provisioning and
other HCP edits are paused. Use `console/nash ansible-playbook PLAYBOOK --check`
for registered applications. Preserve all destructive plan guards. Run test_controller.py.
Never import those resources into runner state. Run test_cli.py after CLI changes.

Use the runner for Shlink, Spot Dashboard, LibreSpeed and Show Dashboard.
Keep Spot collector tokens on the target. Run previews with the Mac watcher stopped.
The one-time agent trial used direct HCP submission from the Mac. Keep the
controller in place until dashboard submission has its own scoped identity.
Do not switch HCP execution mode without approval. See the HCP agent assessment in README.md.

Keep notification previews read-only. Use the Proxmox expression GET for
legacy rules. Return only advertised exact fields, severity and logical
operators. Treat unsupported conditions as unknown, including under negation.
Never return destination details, raw expressions or send test messages.

For retired console tests, use synthetic identities and loopback sockets only.
Disk-check exit status reports inspection completion. Inspect blockers separately.
Reject task downloads when the server reports truncated lines.
