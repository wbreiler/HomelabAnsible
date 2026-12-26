import { keyboardRows, keyLabel, sendConsoleKey } from "./consoleKeys.js";
import assert from "node:assert/strict";
import { compareTime, snapshotOverview, storeReports, actionChoices, offlineLink, offlineStep, reviewLink, activeGuestTasks, activityRows, resourceTree, diskFields, attachmentBytes, diskCapacity, concurrentBackups, scheduledStarts, pciRows, hostSummary, archiveReview, clusterMembers, roleRows, roleComparison, identityRows, serviceStatus, guestOptions, hostNetwork, templateRows, guestIO, consoleLink, consoleTarget, bootSource, firewallAdapters, firewallRows, ruleReferences, guestUsage, adapterSettings, bridgeCheck, replicationOverview, haOverview, hostSequence, instanceGroups, matchesInstance, deletionLink, snapshotMatch, snapshotTree, usesImage, poolContents, reportedAddresses, matchesBackup, performanceWindow, performanceValue, nativeLinks, instanceLink, guestKinds, inventory, labels, clusterPages } from "./data.js";

const recent = activityRows([
  { type: "vzdump", starttime: 100, status: "OK", ref: "completed" },
  { type: "qmigrate", starttime: 101, ref: "moving" },
]);
assert.deepEqual(recent.filter(t => t.State === "In progress").map(t => t.ref), ["moving"]);
assert.equal(Object.keys(recent[0]).includes("ref"), false);

assert.deepEqual(activityRows([100, 115, 99, undefined].map(endtime => ({ starttime: 100, endtime })))
  .map(t => t["Duration (s)"]), [0, 15, "—", "—"]);

const slots = scheduledStarts({ starts: { daily: [200], hourly: [100, 200] }, jobs: [
  {kind: "backup", schedule: "daily", guests: [1, 2]}, {kind: "backup", schedule: "daily", guests: null},
  {kind: "replication", schedule: "hourly", guests: [2]}, {kind: "replication", schedule: "hourly", guests: [3]},
] });
assert.deepEqual(slots.map(s => [s.time, s.both, s.shared, s.unknown]), [[100, false, [], false], [200, true, [2], true]]);

const pci = pciRows([["a", [{class: "0x020000", vendor: "0x8086", device: "0x0001", iommugroup: 0},
  {iommugroup: -1}]], ["b", null]]);
assert.equal(pci.length, 2);
assert.equal(pci[0].ID, "8086:0001");
assert.equal(pci[0].Class, "Network 0x020000");
assert.equal(pci[0].IOMMU, 0);
assert.equal(pci[1].IOMMU, null);

const host = hostSummary({cpu: 0, wait: 0.02, memory: {used: 2 ** 30, total: 2 ** 31, available: 2 ** 30, free: 0},
  swap: {total: 0}, "boot-info": {secureboot: 0}});
assert.equal(host["Memory used"], "1 GiB / 2 GiB (50.0%)");
assert.equal(host["Memory available"], "1 GiB");
assert.equal(host["Memory free"], "0 GiB");
assert.equal(host["Swap used"], "No swap");
assert.equal(host["Secure Boot"], "Disabled");
assert.equal(hostSummary({})["Secure Boot"], "—");
assert.equal(host["I/O wait"], "2.0%");

const membership = clusterMembers({ status: [{ type: "node", name: "a", nodeid: 1, online: 0 },
  { type: "node", name: "b", nodeid: 3, online: 1 }], members: [
    { name: "a", nodeid: "1", quorum_votes: 0 }, { name: "b", nodeid: "2", ring0_addr: "old" }] });
assert.deepEqual(membership.map(m => m.Status), ["Offline", "Unknown", "Online"]);
assert.equal(membership[0]["Configured votes"], 0);
assert.equal(membership[2].Links, "—");

const roles = [{ roleid: "Read", special: 0, privs: "VM.Audit,VM.Console,VM.Audit" },
  { roleid: "Reader", special: 1, privs: "VM.Audit,Datastore.Audit" }, { roleid: "None", privs: "" }];
const roleList = roleRows(roles, [{ roleid: "Read", path: "/" }, { roleid: "Read", path: "/" }]);
assert.deepEqual(roleList[0], { name: "Read", Type: "Custom", Assignments: 2, Paths: 1, Privileges: "VM.Audit, VM.Console" });
assert.equal(roleList[1].Assignments, 0);
assert.equal(roleList[2].Privileges, "None");
assert.equal(roleRows(roles, null)[0].Assignments, "Unavailable");
assert.equal(roleComparison(roles[0], {}), null);
assert.deepEqual(roleComparison(roles[0], roles[1]), [
  { Privilege: "Datastore.Audit", Selected: "No", Comparison: "Yes" },
  { Privilege: "VM.Audit", Selected: "Yes", Comparison: "Yes" },
  { Privilege: "VM.Console", Selected: "Yes", Comparison: "No" },
]);

const identities = identityRows("tokens", { checked: 42, rows: [
  { owner: "admin@pam", tokenid: "ops", privsep: 0, expire: 42, ownerExpiry: 0, enabled: 0 }
], assignments: [{ type: "token", ugid: "admin@pam!ops" }, { type: "user", ugid: "admin@pam!ops" },
  { type: "token", ugid: "admin@pam!ops2" }] });
assert.equal(identities[0]["Direct assignments"], 1);
assert.equal(identities[0]["Privilege separation"], "No");
assert.equal(identities[0]["Owner expiry"], "Never");
assert.match(identities[0]["Token expiry"], /expired/);
assert.equal(identityRows("usergroups", { rows: [{ groupid: "ops" }], assignments: null })[0]["Direct assignments"], "Unavailable");

const unit = { name: "daemon", state: "running", "active-state": "active", "unit-state": "enabled" };
const firstServices = serviceStatus([["a", [unit]], ["b", [unit]]]);
const nextServices = serviceStatus([["a", null], ["b", [
  { ...unit, "active-state": "failed" },
  { name: "missing", state: "dead", "unit-state": "not-found" },
  { ...unit, name: "idle", "active-state": "inactive", state: "dead" },
]]], firstServices.rows, "now");
assert.deepEqual(nextServices.unavailable, ["a"]);
assert.deepEqual(nextServices.rows.map(r => r.Status), ["Failed", "Enabled but inactive", "Not installed"]);
assert.deepEqual(nextServices.changes, [{ Time: "now", Host: "b", Service: "daemon", Field: "Active", From: "active", To: "failed" }]);
assert.equal(serviceStatus([["a", [unit]]], nextServices.rows).changes.length, 0);

const options = guestOptions([{ key: "tags", value: "lab", delete: 1 },
  { key: "swap", value: 512, pending: 0 }, { key: "onboot", value: "1", pending: "0" }]);
assert.deepEqual(options.map(o => o.Pending), ["No", "0 MiB", "Remove"]);
assert.equal(options[0].Current, "Yes");

const topology = [
  { iface: "v20", "vlan-id": 20, "vlan-raw-device": "br", active: 1 },
  { iface: "br", bridge_ports: "bond" }, { iface: "bond", slaves: "eth0 eth1" },
  { iface: "eth0", active: "0" }, { iface: "loop", bridge_ports: "loop" },
];
const paths = hostNetwork(topology, [
  { ID: 1, Interface: "net0", Host: "a", Bridge: "br" },
  { ID: 1, Interface: "net1", Host: "a", Bridge: "br", Link: "Disconnected" },
  { ID: 2, Interface: "net0", Host: "b", Bridge: "br" },
  { ID: 3, Interface: "net0", Host: "a", Bridge: "v20" },
  { ID: 4, Interface: "net0", Host: "a", Bridge: "loop" },
  { ID: 5, Interface: "net0", Host: "a", Bridge: "br2" },
], "a");
assert.deepEqual(paths.map(p => p.Guests), [1, 2, 2, 2, 1]);
assert.deepEqual(paths[3].members.map(m => m.ID), [1, 1, 3]);
assert.equal(paths[2].Adapters, 3);
assert.equal(paths[2].Active, "Unknown");
assert.equal(paths[0].Path, "v20 → br → bond → (eth0, eth1 (unlisted))");
assert.equal(paths[0].Active, "Yes");
assert.equal(paths[3].Active, "No");
assert.equal(paths[4].Path, "loop → loop (cycle)");

const source = {
  guests: [
    { vmid: 1, type: "lxc", name: "sample", access_service: true, maxcpu: 2, maxmem: 2 ** 30 },
    { vmid: 4, type: "qemu", name: "machine", qmp: "paused", maxcpu: 4, maxmem: 2 ** 30 },
    { vmid: 2, type: "qemu", name: "template", template: 1 },
  ],
  nodes: [],
  networks: [],
  volumes: [],
  jobs: [{ "prune-backups": { "keep-daily": 7 } }],
  groups: [],
  activity: [],
  snapshots: [],
  replication: [],
  ha: [],
  terraform: [],
  ansible: [],
  images: [],
  backups: [
    { vmid: 1, format: "pbs-ct", ctime: 100 },
    { vmid: 3, ctime: 200, verification: "ok", protected: true },
  ],
  storage: ["a", "b"].flatMap((node) => [
    { node, storage: "local" },
    { node, storage: "shared", shared: 1 },
  ]),
};
const catalog = [{ template: "a.tar.zst" }, { template: "b.tar.zst" }];
const files = ["a", "c"].map(name => ({ volid: "local:vztmpl/" + name + ".tar.zst" }));
assert.deepEqual(templateRows("local", catalog, files).map(r => r.status), ["Stored", "Stored only", "Catalog only"]);
assert.equal(templateRows("local", null, files)[0].status, "Catalog unknown");
assert.equal(templateRows("local", catalog, null)[0].status, "Storage unknown");
assert.equal(templateRows("local", catalog, files.concat(files))[0].status, "Duplicate records");
assert.equal(templateRows("other", catalog, files)[0].status, "Catalog only");
const rows = inventory(source);
const days = [Date.UTC(2025, 3, 5) / 1000, Date.UTC(2025, 3, 17) / 1000];
const dated = activityRows(days.concat(undefined).map(starttime => ({ starttime })));
for (const row of dated) row.Started = row.start === days[0] ? "05/04/2025" : row.start ? "17/04/2025" : "—";
assert.deepEqual(dated.toSorted((a, b) => compareTime(a, b, "Started", false)).map(r => r.start), [...days, undefined]);
assert.deepEqual(dated.toSorted((a, b) => compareTime(a, b, "Started", true)).map(r => r.start), [days[1], days[0], undefined]);
assert.equal(compareTime(dated[0], dated[1], "Task"), null);
assert(!Object.keys(dated[0]).includes("times"));
const datedBackups = inventory({ ...source, backups: days.map(ctime => ({ ctime })) }).backups;
assert(compareTime(datedBackups[0], datedBackups[1], "Created", false) > 0);
assert.deepEqual(inventory({ ...source, nodes: [{ node: "offline" }, { node: "new", uptime: 0 }] })
  .nodes.map(n => n["Uptime (days)"]), ["—", 0]);
const vm = { ID: 4, Name: "machine", Host: "node" };
const consoleVM = { ...vm, Type: "VM", State: "running" };
const runningTasks = activityRows([
  { type: "qmigrate", id: "4" }, { type: "vzdump", id: 4, status: "RUNNING" },
  { type: "vzdump" }, { type: "vzdump", id: 5 }, { type: "vzdump", node: "peer" },
  { type: "vzdump", endtime: 200 }, { type: "vzdump", status: "OK" },
  { type: "vzmigrate", id: "4" }, { type: "qmsnapshot", id: "4", node: "peer" },
  { type: "qmsnapshot", id: "4", ref: "" }, { type: "vncproxy", id: "4" },
].map((t, i) => ({ node: "node", starttime: 100, ref: String(i), ...t })));
assert.deepEqual(activeGuestTasks(consoleVM, runningTasks).map(t => t.ref), ["0", "1"]);
assert.deepEqual(activeGuestTasks(consoleVM, runningTasks, true).map(t => t.ref), ["0", "1", "2"]);
assert.deepEqual(activeGuestTasks({ ...consoleVM, Type: "LXC" }, runningTasks).map(t => t.ref), ["1", "7"]);
const eligible = (changes, snapshots = false) => {
  const { actions, disabled } = actionChoices({ ...consoleVM, Runtime: "running", ...changes }, snapshots);
  return actions.filter(a => !disabled(a));
};
assert.deepEqual(eligible({ Lock: "backup" }), []);
assert.deepEqual(eligible({ State: "stopped" }), ["start", "migrate", "snapshot", "backup"]);
assert.deepEqual(eligible({ Runtime: "paused" }), ["resume", "migrate", "snapshot", "backup", "stop"]);
assert.deepEqual(eligible({ "HA target": "started", Migration: "Blocked", Snapshots: "Unavailable" }, true),
  ["reboot", "shutdown", "reset", "backup", "stop", "delete-snapshot"]);
assert(!eligible({ Type: "LXC" }).includes("reset"));
for (const change of [{ Host: "other" }, { Name: "other" }, { Type: "LXC" }, { ID: 5 }])
  assert.notEqual(reviewLink(consoleVM, "start"), reviewLink({ ...consoleVM, ...change }, "start"));
const offline = offlineLink(consoleVM, "other");
const peers = ["node", "other"].map(Host => ({ Host, State: "online" }));
const stepFor = (change, hosts = peers) => {
  const item = { ...consoleVM, ...change };
  return offlineStep(offline, item, [item], hosts)?.step;
};
assert.equal(stepFor({}), "shutdown");
assert.equal(stepFor({ State: "stopped" }), "migrate");
assert.equal(stepFor({ Host: "other", State: "stopped" }), "start");
assert.equal(stepFor({ Host: "other" }), "running");
for (const change of [{ Runtime: "paused" }, { Host: "third" }, { Lock: "backup" }, { Type: "LXC" },
  { Name: "new" }, { ID: 6 }, { State: "unknown" }]) assert.equal(stepFor(change), undefined);
assert.equal(stepFor({}, peers.slice(1)), undefined);
assert.equal(offlineStep(offline, consoleVM, [consoleVM, consoleVM], peers), null);
const link = consoleLink(consoleVM);
assert.equal(consoleTarget(link, [consoleVM], [4], []), consoleVM);
for (const change of [{ State: "stopped" }, { Lock: "backup" }, { Host: "other" }, { ID: 5 }, { Name: "other" }, { Type: "LXC" }])
  assert.equal(consoleTarget(link, [{ ...consoleVM, ...change }], [4], []), null);
assert.equal(consoleTarget(link, [consoleVM, { ...consoleVM, Host: "old" }], [4], []), null);
assert.equal(consoleTarget(link, [consoleVM], [], []), null);
assert.equal(consoleTarget(link, [consoleVM], [4], [4]), null);
assert.equal(consoleTarget(link + "?ack=yes", [consoleVM], [4], []), null);
const bootInventory = inventory({ ...source,
  volumes: [
    { vmid: 4, node: "node", device: "ide2", role: "CD-ROM", iso: "local:iso/install.iso" },
    { vmid: 4, node: "node", device: "scsi0", storage: "pool", size: "64G" },
  ],
  networks: [{ vmid: 4, node: "node", interface: "net0", bridge: "vmbr0", tag: "40", link_down: "1" }],
});
assert.equal(bootSource(bootInventory, vm, "ide2"), "CD-ROM · local:iso/install.iso");
assert.equal(bootSource(bootInventory, vm, "scsi0"), "Disk · pool · 64G");
assert.equal(bootSource(bootInventory, vm, "net0"), "Network · vmbr0 · VLAN 40 · Disconnected");
assert.equal(bootSource(bootInventory, { ...vm, Host: "other" }, "net0"), "Details unavailable");
bootInventory.bridges.push(bootInventory.bridges[0]);
assert.equal(bootSource(bootInventory, vm, "net0"), "Details unavailable");
assert.deepEqual(
  Object.keys(rows).sort(),
  Object.keys(labels)
    .filter((k) => !["home", "automation"].includes(k) && !Object.hasOwn(clusterPages, k))
    .sort(),
);
assert.equal(rows.instances.find(x => x.ID === 4).Runtime, "paused");
assert.deepEqual(rows.pending.map(g => g.ID), [1, 4]);
assert.equal(rows.storage.length, 3);
assert.equal(rows.instances[0].Access, "Access service");
assert.equal(rows.instances[1].Access, undefined);
assert.equal(rows.jobs[0].Retention, "keep-daily=7");
assert.equal(rows.backups[0].Verification, "Verified");
assert.equal(rows.backups[0].Protected, "Yes");
assert.equal(rows.backups[1].Verification, "No result");
assert.equal(rows.backups[1].Protected, "Unknown");
assert.equal(inventory({ ...source, backups: [{ verification: "failed" }] }).backups[0].Verification, "Failed");
assert.equal(rows.images.length, 1);
assert.deepEqual(
  rows.instances.map(({ ID, Type }) => [ID, Type, guestKinds[Type]]),
  [[1, "LXC", "lxc"], [4, "VM", "qemu"]],
);
assert.equal("containers" in labels, false);
const capabilities = inventory({
  ...source,
  guests: [
    { ...source.guests[0], snapshot_capable: false, lock: "backup", custom_mounts: true },
    { ...source.guests[1], snapshot_capable: true, host_cpu: true, status: "running" },
  ],
  snapshots: [{ vmid: 4, name: "before-change", created: 1234 }],
});
assert.equal(capabilities.instances[0].Snapshots, "Unavailable");
assert.equal(capabilities.instances[0].Lock, "backup");
assert.match(capabilities.instances[0].Migration, /custom mounts/);
assert.equal(capabilities.instances[1].Snapshots, "Supported");
assert.match(capabilities.instances[1].Migration, /Shut down/);
assert.equal(capabilities.snapshots[0].State, "available");
assert.equal(capabilities.snapshots[0].Created, new Date(1234000).toLocaleString());
assert.equal("containers" in rows, false);
assert.equal(instanceLink("#containers"), "#instances");
assert.equal(instanceLink("#containers/1"), "#instances/1");
assert.equal(instanceLink("#nodes/1"), "#nodes/1");
assert.equal(rows.types[0].Guests, 1);
assert.deepEqual(
  rows.backups.map((b) => b.Guest),
  ["Guest 3", "sample"],
);

for (const guest of rows.instances) {
  const url = new URL(nativeLinks("192.0.2.4", guest)[0].href);
  const parts = url.hash.split(":");
  assert.equal(decodeURIComponent(parts[2]), "=" + guestKinds[guest.Type] + "/" + guest.ID);
  assert.equal(guest.Type === "VM" ? parts[8] : parts[9], guest.Type === "VM" ? "=console" : "=consolejs");
}

const hostLinks = nativeLinks("192.0.2.4", { Host: "node" });
assert.equal(new URL(hostLinks[0].href).hash.split(":")[4], "=jsconsole");
assert.equal(new URL(hostLinks.find(l => l.label === "HA rules").href).hash.split(":")[10], "=ha-rules");

const history = performanceWindow([{time: 3}, {time: 2, cpu: 0}, {time: 1}, {time: null}]);
assert.deepEqual(history.xDomain.map(Number), [1000, 3000]);
assert.deepEqual(history.data.map(p => performanceValue(p, "cpu")), [null, 0, null]);
assert.equal(performanceWindow([{time: 1}]).xDomain, undefined);
assert.equal(performanceValue({ pressureiosome: 2.7 }, "pressureiosome"), 2.7);
assert.equal(performanceValue({ cpu: .32 }, "cpu"), 32);
assert.equal(performanceValue({ cpu: null }, "cpu"), null);
assert.equal(performanceValue({ mem: 0, maxmem: 512 }, "memory"), 0);
assert.equal(performanceValue({ swapused: 0, swaptotal: 0 }, "swap"), null);
assert.equal(performanceValue({ disk: 1, maxdisk: 4 }, "diskUsage"), 25);
assert.equal(performanceValue({ loadavg: 3.5 }, "loadavg"), 3.5);

const archivedVM = { ID: 4, Format: "pbs-vm" };
const vmInventory = { instances: [{ ID: 4, Type: "VM", Host: "a" }],
  volumes: ["scsi0", "efidisk0", "ide2", "unused0"].map((Device, i) =>
    ({ ID: 4, Host: "a", Device, Role: ["Attached", "Attached", "CD-ROM", "Unused disk"][i] })) };
const parts = ["VM configuration", "efidisk0", "scsi1"].map(part => ({ part }));
const warnings = archiveReview(archivedVM, parts, vmInventory);
assert.equal(warnings.length, 2);
assert.match(warnings[0], /scsi0$/);
assert.match(warnings[1], /scsi1$/);
assert.deepEqual(archiveReview(archivedVM, parts, vmInventory, ["/nodes/a/qemu/4/config"]),
  ["No reliable current device list for comparison."]);
assert.deepEqual(archiveReview({ ID: 4, Format: "pbs-ct" }, [{ part: "Filesystem payload" }],
  { instances: [{ ID: 4, Type: "LXC", Host: "a" }], volumes: [{ ID: 4, Host: "a", Device: "mp0", Role: "Bind mount" }] }),
  ["Guest configuration is not listed.", "Filesystem payload is listed without its metadata.", "Check these current mounts separately · mp0"]);

const archive = inventory({ ...source, backups: [
  { vmid: 1, format: "pbs-vm", ctime: 10 },
  { vmid: 4, format: "pbs-vm", ctime: 20 },
  { vmid: 4, format: "pbs-ct", ctime: 30 },
  { vmid: 1, format: "pbs-ct", ctime: 40 },
] });
assert.deepEqual(archive.backups.map(b => b.Guest), ["sample", "Guest 4", "machine", "Guest 1"]);
for (const guest of archive.instances) {
  assert.deepEqual(archive.backups.filter(b => matchesBackup(guest, b)).map(b => b.Guest), [guest.Name]);
}

const nic = { ID: 1, Interface: "net0", MAC: "02:00:00:00:00:AA", VLAN: "12", Bridge: "br0" };
const observed = [{ name: "eth0", "hardware-address": nic.MAC.toLowerCase(), "ip-address": "2001:db8::2", prefix: 64 }];
const addresses = reportedAddresses(rows.instances[0], observed, [nic, { ...nic, ID: 2 }]);
assert.equal(addresses[0].IPv6, "2001:db8::2");
assert.equal(addresses[0].VLAN, "12");
assert.equal(reportedAddresses(rows.instances[0], observed, [nic, nic])[0].VLAN, undefined);
assert.equal(reportedAddresses(rows.instances[0], [{ inet: "192.0.2.1" }], [nic])[0].IPv4, "192.0.2.1");

assert.deepEqual(inventory({ ...source, networks: [{}, { firewall: "0" }, { firewall: "1" }] })
  .networks.map(n => n.Firewall), ["Not set", "Disabled", "Enabled"]);

const attached = { Role: "Attached", Storage: "a", Volume: "a:vm-101-disk-0", Device: "scsi0", Size: "1.5G" };
const currentDisk = { State: "Current", Device: attached.Device, Volume: attached.Volume, size: attached.Size };
const bytes = attachmentBytes(attached, [currentDisk]);
assert.equal(bytes, 1.5 * 2 ** 30);
for (const extra of [{ Device: "scsi0", State: "Pending removal" }, { ...currentDisk, State: "Pending", Volume: "b:vm-101-disk-1" },
  { ...currentDisk, Device: "unused0" }]) assert.equal(attachmentBytes(attached, [currentDisk, extra]), null);
assert.equal(attachmentBytes({...attached, Role: "Unused disk"}, [currentDisk]), null);
assert.equal(attachmentBytes(attached, [{...currentDisk, size: "2G"}]), null);
const diskStore = {content: "images", enabled: 1, active: 1, avail: 2 ** 30};
assert.equal(diskCapacity(diskStore, "images", bytes), "0.5 GiB short");
assert.equal(diskCapacity({...diskStore, avail: bytes}, "images", bytes), "0 GiB remaining");
assert.equal(diskCapacity(diskStore, "rootdir", bytes), "Wrong content type");
assert.equal(diskCapacity({...diskStore, enabled: 0}, "images", bytes), "Disabled");
assert.equal(diskCapacity({...diskStore, avail: null}, "images", bytes), "Unknown");
assert.equal(diskCapacity(null, "images", bytes), "Unavailable");

const pools = inventory({ ...source, volumes: [
  { vmid: 1, node: "a", storage: "local", device: "rootfs" },
  { vmid: 4, node: "b", storage: "local", device: "scsi0" },
  { vmid: 4, node: "a", storage: "shared", device: "scsi1" },
  { vmid: 1, node: "b", storage: "shared", device: "mp0" },
], images: [{ node: "Shared", storage: "shared", volid: "shared:iso/a.iso", format: "iso" }] });
assert.deepEqual(poolContents({ Pool: "local", Host: "a" }, pools).map(i => i.href), ["#volumes/1%7Crootfs"]);
assert.deepEqual(poolContents({ Pool: "shared", Host: "Shared" }, pools).map(i => i.Name), ["machine", "sample", "a.iso"]);
const storageBranches = resourceTree(pools, "Storage");
assert.equal(storageBranches.length, 3);
const unlisted = resourceTree({ ...pools, storage: [] }, "Storage");
assert.equal(unlisted[0].href, "#volumes");
assert.equal(unlisted[0].children.length, pools.volumes.length);
assert.deepEqual(storageBranches.find(g => g.href === "#storage/local%7Ca").children.map(x => x.href), ["#volumes/1%7Crootfs"]);
assert.equal(resourceTree(pools, "Storage", "A.ISO")[0].children[0].href, "#images/Shared%7Cshared%3Aiso%2Fa.iso%7Ca.iso");
const byTag = resourceTree({instances: [{ID: 100, Tags: "blue;green;blue", Name: "demo"}]}, "Tag");
assert.equal(new Set(byTag.flatMap(r => r.children.map(c => c.id))).size, 2);
assert.equal(resourceTree({instances: [], nodes: [{Host: "empty"}]}, "Host")[0].href, "#nodes/empty");
assert.equal(resourceTree({instances: [{ID: 100, Pool:"a+b"}]}, "Pool")[0].href, "#instances?Pool=a%2Bb");
assert.equal(performanceValue({ used: 3, total: 10 }, "utilization"), 30);
assert.equal(performanceValue({ used: 0, total: 0 }, "utilization"), null);

const members = [{ vmid: 1, type: "lxc", disks: [
  { device: "rootfs", included: true }, { device: "mp0", included: false },
] }];
const scheduled = { ...source, jobs: [
  { enabled: 1, schedule: "hourly", members },
  { enabled: 0, members: [{ vmid: 4, type: "qemu", disks: [] }] },
], backups: [
  { vmid: 1, format: "pbs-ct", ctime: 100, verification: "ok" },
  { vmid: 1, format: "pbs-ct", ctime: 200, verification: "failed" },
  { vmid: 1, format: "pbs-vm", ctime: 300, verification: "ok" },
] };
const coverage = inventory(scheduled).coverage;
assert.equal(coverage[0].Schedule, "hourly");
assert.equal(coverage[0].Included, "rootfs");
assert.equal(coverage[0].Excluded, "mp0");
assert.equal(coverage[0].Verification, "Failed");
assert.equal(coverage[0]["Latest verified backup"], new Date(100000).toLocaleString());
assert.equal(coverage[1].Schedule, "No enabled job");
const partial = inventory({ ...scheduled, errors: ["/cluster/backup", "PBS backup inventory"] }).coverage;
assert.equal(partial[0].Schedule, "Unknown");
assert.equal(partial[0].Verification, "Unavailable");
assert.equal(inventory({ ...source, jobs: [{ enabled: 1 }] }).coverage[0].Included, "Unknown");

const sent = [];
const viewer = { sendKey: (...args) => sent.push(args) };
sendConsoleKey({ ...viewer, viewOnly: true }, "Escape");
sendConsoleKey(viewer, "vt-Delete");
sendConsoleKey(viewer, "vt-Tab");
assert.deepEqual(sent, []);
sendConsoleKey(viewer, "Tab");
sendConsoleKey(viewer, "vt-F12");
assert.deepEqual(sent, [[0xff09, "Tab"], [0xffe3, "ControlLeft", true], [0xffe9, "AltLeft", true],
  [0xffc9, "F12"], [0xffe9, "AltLeft", false], [0xffe3, "ControlLeft", false]]);

const routes = inventory({ ...source, nodes: [{node:"a"}, {node:"b"}, {node:"c"}],
  guests: source.guests.map(g => ({ ...g, node: g.vmid === 1 ? "a" : "b" })),
  managed: [1, 4], protected: [4] }).migrations;
assert.deepEqual(routes.map(r => [r.guest.ID, r.target, r.eligible]), [
  [1, "b", true], [1, "c", true], [4, "a", false], [4, "c", false],
]);

const currentPoint = { name: "current", parent: "base" };
const basePoint = { name: "base", snaptime: 10 };
const branch = { name: "fork", snaptime: 20, parent: "base" };
const tree = snapshotTree([currentPoint, branch, basePoint]);
assert.deepEqual(tree.roots, [basePoint]);
assert.deepEqual(tree.children.get("base"), [branch, currentPoint]);
assert.deepEqual(snapshotTree([{ name: "current" }]).roots, [{ name: "current" }]);
assert.equal(snapshotTree([currentPoint]), null);
assert.equal(snapshotTree([currentPoint, basePoint, basePoint]), null);
assert.equal(snapshotTree([currentPoint, branch, { ...basePoint, parent: "fork" }]), null);
assert.equal(snapshotTree([basePoint]), null);

const grouped = inventory({ ...source, guests: [
  { ...source.guests[0], node: "src", status: "running", pool: "games", tags: "app;app;db" },
  { ...source.guests[1], node: "dst", status: "stopped", tags: "app2;db" },
  { ...source.guests[0], vmid: 3, node: "src", tags: "" },
] }).instances;
assert.deepEqual(instanceGroups(grouped, "Tag").map(g => [g.Name, g.members.length]),
  [["app", 1], ["app2", 1], ["db", 2], ["Untagged", 1]]);
assert.deepEqual(instanceGroups(grouped, "Pool").map(g => g.members.length), [1, 2]);
const matching = query => grouped.filter(g => matchesInstance(g, new URLSearchParams(query))).map(g => g.ID);
assert.deepEqual(matching("Tag=app"), [1]);
assert.deepEqual(matching("Type=LXC&Pool=games&State=running&Host=src&Tag=db"), [1]);
assert.deepEqual(matching("Host=dst&Tag=app"), []);
assert.deepEqual(matching("Tag="), [3]);
assert.deepEqual(matching("Pool="), [4, 3]);

const startupGuests = [
  { vmid: 12, onboot: true }, { vmid: 7, order: 1, onboot: true }, { vmid: 4, order: 1, onboot: true },
  { vmid: 99, order: 0, onboot: true }, { vmid: 1, ha: "stopped", onboot: true },
  { vmid: 2, unavailable: true }, { vmid: 3, onboot: false }, { vmid: 5, ignored: true, onboot: true },
];
const sequence = stop => hostSequence(startupGuests, stop).filter(g => g.position).map(g => g.vmid);
assert.deepEqual(sequence(false), [99, 4, 7, 5, 12]);
assert.deepEqual(sequence(true), [12, 5, 3, 7, 4, 99]);
assert.equal(hostSequence(startupGuests, false).length, startupGuests.length);

const haInventory = { ...rows, nodes: [{ Host: "a" }], ha: [
  { Resource: "ct:1", Target: "started" }, { Resource: "vm:4", Target: "stopped" }, { Resource: "vm:1" },
] };
const haLive = [
  { type: "service", id: "service:ct:1", node: "a", request_state: "started", crm_state: "started", max_restart: 0 },
  { type: "service", id: "service:vm:4", node: "a", request_state: "stopped", crm_state: "started" },
  { type: "service", id: "service:ct:7", node: "a" },
  { type: "master", node: "a" },
];
const localManager = { type: "lrm", id: "lrm:a", node: "a", "maintenance-requested": 0, "maintenance-request-queued": 0 };
const maintenanceState = (...reports) => haOverview(haInventory, reports).maintenance[0].state;
assert.equal(maintenanceState(localManager), "No request");
assert.equal(maintenanceState({ ...localManager, "maintenance-request-queued": 1 }), "Queued");
assert.equal(maintenanceState({ ...localManager, "maintenance-requested": 1 }), "Requested");
assert.equal(maintenanceState(localManager, localManager), "Unverified");
assert.equal(maintenanceState({ ...localManager, node: "b" }), "Unverified");
assert.equal(haOverview(haInventory, [{ ...haLive[0], failback: 0 }]).rows[0].Failback, "Disabled");
const haReport = haOverview(haInventory, haLive, [
  { rule: "specific", resources: "ct:10", nodes: "other" },
  { rule: "valid", resources: "ct:1,vm:4", nodes: "a:100,b:15", strict: 1, type: "node-affinity" },
  { rule: "inactive", resources: "vm:4", nodes: "third", disable: 1 },
]);
assert.deepEqual(haReport.missing, ["other", "b"]);
assert.equal(haReport.placements[0].members[0].configured, false);
assert.equal(haReport.placements[0].members[0].guest, undefined);
assert.equal(haReport.placements[1].nodes[1].state, "Outside inventory");
assert.equal(haReport.placements[1].nodes[0].priority, "100");
assert.equal(haReport.placements[2].enabled, false);
const strictRule = { rule: "local", resources: "ct:1", type: "node-affinity", nodes: "b:0", strict: 1 };
const placement = haOverview(haInventory, haLive, [strictRule]);
assert.equal(placement.placements[0].nodes[0].priority, "0");
assert.match(placement.rows[0].Attention, /outside strict rule/);
for (const change of [{ disable: 1 }, { strict: 0 }, { type: "resource-affinity" }])
  assert.doesNotMatch(haOverview(haInventory, haLive, [{ ...strictRule, ...change }]).rows[0].Attention, /outside strict rule/);
assert.equal(haOverview(haInventory, undefined, [strictRule]).placements[0].members[0].live, undefined);
assert.match(haReport.rows[0].Attention, /outside inventory: b/);
assert.deepEqual(haReport.rows.map(r => r.Result), ["At target", "Review", "No service report", "Missing configuration"]);
assert.equal(haReport.rows[0].Rules, "valid · strict · a:100, b:15");
assert.equal(haReport.rows[0]["Max restarts"], 0);
assert.equal(haReport.rows[2].Guest, "vm:1");
assert.equal(haOverview(haInventory).rows[0].Result, "Unavailable");
assert.throws(() => haOverview(haInventory, [...haLive, haLive[0]]));

const job = { id: "101-0", guest: 101, source: "one", vmtype: "lxc", target: "two", last_sync: 120, next_sync: 240 };
const repInventory = { instances: [{ ID: 101, Name: "ct", Host: "one", Type: "LXC" }],
  replication: [{ Job: "101-0", ID: 101, Target: "two", Guest: "ct" }] };
const rep = (...jobs) => replicationOverview(repInventory, [["one", jobs]]).rows[0];
const observedAttempts = (overrides, history) => replicationOverview(repInventory, [["one", [
  { ...job, last_try: 120, duration: 2.5, ...overrides },
]]], history).attempts;
const firstAttempt = observedAttempts({});
assert.equal(observedAttempts({}, firstAttempt).length, 1);
assert.equal(observedAttempts({last_try: 150, failed: true}, firstAttempt)[0].result, "Failed");
for (const override of [{disabled: true}, {running: true}, {last_sync: 110}, {duration: null}, {source: "two"}])
  assert.deepEqual(observedAttempts(override), []);
const dump = {type: "vzdump", node: "one", starttime: 122, endtime: 123, ref: "task"};
assert.deepEqual(concurrentBackups(firstAttempt[0], [dump, {...dump, node:"two"}, {...dump, starttime: 123},
  {...dump, starttime: 119, endtime: 120}, {...dump, endtime: undefined}, {...dump, type:"qmstart"}]), [dump]);
assert.equal(rep().Result, "Unavailable");
assert.equal(rep(job).Result, "Last sync succeeded");
assert.equal(rep(job, job).Result, "Refresh inventory");
assert.equal(rep({ ...job, vmtype: "qemu" }).Result, "Refresh inventory");
assert.equal(rep({ ...job, target: "three" }).Result, "Refresh inventory");
assert.equal(rep({ ...job, failed: true }).Result, "Failed");
assert.equal(rep({ ...job, failed: true, running: true }).Result, "Running");
assert.equal(rep({ ...job, last_sync: 0 }).Result, "No successful sync");
const disabled = rep({ ...job, disabled: true, failed: true, fail_count: 4 });
assert.equal(disabled.Result, "Disabled");
assert.equal(disabled["Next sync"], "—");
assert.equal(disabled["Consecutive failures"], 4);

import { backupChunk, backupResults, backupOrigin } from "./backupRun.js";
const runLines = texts => texts.map((text, n) => ({ text, n }));
const started = backupChunk({ entries: [] }, runLines([
  "INFO: starting new backup job: vzdump --storage mnemosyne",
  "INFO: Starting Backup of VM 101 (lxc)",
  "INFO: backup mode: snapshot",
  "WARN: test",
  "INFO: creating Proxmox Backup Server archive 'ct/101/2026-01-01T00:00:00Z'",
]));
assert.equal(backupResults(started, false, [])[0].result, "In progress");
const syncing = backupChunk(started, runLines([
  "INFO: starting first sync /private to /other",
  "INFO: first sync finished - transferred 49.16G bytes in 269s",
  "INFO: suspending guest",
  "INFO: starting final sync /private to /other",
]));
assert.equal(syncing.entries[0].phase, "Final sync");
const uploading = backupChunk(syncing, runLines([
  "INFO: final sync finished - transferred 200 bytes in 2s",
  "INFO: resuming guest", "INFO: guest is online again after 2 seconds",
  "INFO: Upload directory /private to /other",
  "INFO: Starting Backup of VM 102 (qemu)", "INFO: starting first sync /private to /other",
]));
assert.equal(uploading.entries[0].firstSync, "49.16G bytes in 269s");
assert.equal(uploading.entries[0].finalSync, "200 bytes in 2s");
assert.equal(uploading.entries[0].resumedAfter, "2s");
assert.equal(uploading.entries[0].phase, "Directory upload");
assert.equal(uploading.entries[1].phase, undefined);
assert(!JSON.stringify(uploading).includes("private"));
assert.equal(backupResults(uploading, false, [])[0].result, "Incomplete");
const processed = backupChunk(started, runLines(["INFO: processed 5.846 GiB in 1m, uploaded 0 B"]));
assert.deepEqual(processed.entries[0].upload, { processed: "5.846 GiB", elapsed: "1m", uploaded: "0 B" });
const moreBytes = backupChunk(processed, runLines([
  "INFO: processed 48.685 GiB in 8m 2s, uploaded 4.5 MiB",
  "INFO: processed 1 GiB in 9m, uploaded 2 B /private",
  "INFO: Starting Backup of VM 102 (qemu)",
  "INFO: processed 1 GiB in 1m, uploaded 0 B",
]));
assert.deepEqual(moreBytes.entries[0].upload, { processed: "48.685 GiB", elapsed: "8m 2s", uploaded: "4.5 MiB" });
assert.equal(moreBytes.entries[1].upload, undefined);
assert.equal(backupResults(moreBytes, true, [])[0].result, "Incomplete");
const selectedDevices = backupChunk(started, runLines([
  "INFO: including mount point rootfs ('/') in backup",
  "INFO: including mount point rootfs ('/') in backup",
  "INFO: excluding bind mount point mp0 ('/private') from backup (not a volume)",
  "INFO: excluding volume mount point mp1 ('/data') from backup (disabled)",
  "INFO: including mount point mp2 ('/data') from backup (disabled)",
  "INFO: include disk 'sata0' 'private'",
]));
assert.equal(started.entries[0].included, undefined);
assert.deepEqual(selectedDevices.entries[0].included, ["rootfs"]);
assert.deepEqual(selectedDevices.entries[0].excluded, ["mp0", "mp1"]);
assert(!JSON.stringify(selectedDevices).includes("private"));
const vmDevices = backupChunk(selectedDevices, runLines([
  "INFO: Starting Backup of VM 111 (qemu)",
  "INFO: include disk 'efidisk0' 'pool:disk' 4M",
  "INFO: include disk 'scsi0' 'pool:disk'",
  "INFO: exclude disk 'scsi1' 'pool:old' (disabled)",
  "INFO: including mount point rootfs ('/') in backup",
  "INFO: Finished Backup of VM 111 (00:02:03)",
  "INFO: include disk 'scsi2' 'pool:disk'",
]));
assert.deepEqual(vmDevices.entries[1].included, ["efidisk0", "scsi0"]);
assert.deepEqual(vmDevices.entries[1].excluded, ["scsi1"]);
for (const archive of ["ct/101/2026-01-01T00:00:01Z", "vm/101/2026-01-01T00:00:00Z", "ct/101/2026-02-30T00:00:00Z"]) {
  const conflict = backupChunk(started, runLines(["INFO: creating Proxmox Backup Server archive '" + archive + "'"]));
  assert.equal(conflict.entries[0].archive, null);
}
const batch = backupChunk(started, runLines([
  "INFO: Finished Backup of VM 101 (00:10:30)",
  "INFO: Starting Backup of VM 102 (qemu)",
  "ERROR: Backup of VM 102 failed - test",
  "INFO: Starting Backup of VM 103 (lxc)",
]));
const point = { ID: 101, Format: "pbs-ct", Volume: "store/ct/101/1767225600" };
const attempts = backupResults(batch, true, [point]);
assert.deepEqual(attempts.map(a => a.result), ["Finished", "Failed", "Incomplete"]);
assert.equal(attempts[0].point, point);
assert.equal(attempts[0].warnings, 1);
assert.equal(attempts[0].mode, "snapshot");
assert.equal(attempts[0].duration, "00:10:30");
assert.equal(started.entries[0].result, undefined);
for (const unmatched of [[point, point], [{ ...point, Format: "pbs-vm" }], [{ ...point, ID: 102 }],
                         [{ ...point, Volume: "store/ct/101/1767225601" }]]) {
  assert.equal(backupResults(batch, true, unmatched)[0].point, null);
}
const untrusted = backupChunk({ entries: [] }, runLines([
  "INFO: starting new backup job: vzdump --storage elsewhere",
  "INFO: Starting Backup of VM 101 (lxc)",
  "INFO: creating Proxmox Backup Server archive 'ct/101/2026-01-01T00:00:00Z'",
  "INFO: Finished Backup of VM 101 (00:00:30)",
]));
assert.equal(backupResults(untrusted, true, [point])[0].point, null);

const sourcePoint = { ...point, Storage: "store" };
const originTask = { type: "vzdump", node: "a", starttime: 1767225000, endtime: 1767225900, ref: "batch", status: "ERROR" };
const eventLines = [
  "INFO: starting new backup job: vzdump --storage mnemosyne",
  "INFO: Starting Backup of VM 101 (lxc)",
  ...Array(198).fill("INFO: reading"),
  "INFO: creating Proxmox Backup Server archive 'ct/101/2026-01-01T00:00:00Z'",
  "INFO: Finished Backup of VM 101 (00:01:20)",
  "INFO: Starting Backup of VM 102 (qemu)",
  "ERROR: Backup of VM 102 failed",
];
const readRun = (lines = eventLines) => (ref, start) => ({
  lines: lines.slice(start, start + 200).map((text, i) => ({ text, n: start + i + 1 })),
  more: start + 200 <= lines.length, running: false,
});
const retained = () => ({ rows: [originTask], more: false });
const origin = await backupOrigin(sourcePoint, [], params => {
  assert.equal(params.get("until"), "1767225600");
  assert.equal(params.has("vmid"), false);
  assert.equal(params.get("type"), "vzdump");
  return params.get("page") === "0" ? { rows: [{ ...originTask, id: "102", ref: "foreign" },
    { ...originTask, endtime: 1767225599, ref: "earlier" }], more: true } : retained();
}, (ref, start) => {
  assert.equal(ref, "batch");
  return readRun()(ref, start);
});
assert.equal(origin.task.status, "ERROR");
assert.equal(origin.entry.result, "Finished");
const unfinished = await backupOrigin(sourcePoint, [], retained, readRun(eventLines.slice(0, 201)));
assert.equal(unfinished.entry.result, "Incomplete");
assert.equal(unfinished.entry.point, null);
const ongoing = await backupOrigin(sourcePoint, [{ ...originTask, endtime: undefined, status: undefined }],
  () => ({ rows: [], more: false }), (ref, start) => ({ ...readRun(eventLines.slice(0, 201))(ref, start), running: true }));
assert.equal(ongoing.entry.result, "In progress");
assert.equal(ongoing.entry.point, null);
assert.equal(await backupOrigin(sourcePoint, [], retained, readRun(eventLines.map(l => l.replace("mnemosyne", "other")))), null);
await assert.rejects(backupOrigin(sourcePoint, [], () => ({ rows: [originTask, { ...originTask, ref: "duplicate" }], more: false }), readRun()));
await assert.rejects(backupOrigin(sourcePoint, [], retained, () => ({ lines: [{ n: 2, text: "" }], more: false, running: false })));
await assert.rejects(backupOrigin(sourcePoint, [], retained, () => ({ ...readRun()("batch", 0), running: true })));

const restorePoint = { storage: "store", vmid: 1, format: "pbs-ct", volid: "store/ct/1/100", ctime: 100 };
import { archiveGroup, compareArchiveFiles } from "./data.js";
const comparisonData = [restorePoint, { ...restorePoint, ctime: 90, volid: "store/ct/1/90" },
  { ...restorePoint, format: "pbs-vm", volid: "store/vm/1/100" },
  { ...restorePoint, storage: "other", ctime: 80, volid: "other/ct/1/80" },
  { ...restorePoint, vmid: 2, volid: "store/ct/2/100" }];
const comparisonPoints = inventory({ ...source, backups: comparisonData }).backups;
const selectedPoint = comparisonPoints.find(p => p.Volume === restorePoint.volid);
const groupOf = data => archiveGroup(selectedPoint, data, comparisonPoints);
assert.deepEqual([...groupOf(comparisonData).keys()], ["store/ct/1/100", "store/ct/1/90"]);
assert(!groupOf([...comparisonData, restorePoint]).has(restorePoint.volid));
assert(!groupOf([...comparisonData, { ...restorePoint, volid: "bad" }]).has(restorePoint.volid));
assert(!groupOf(comparisonData.slice(1)).has(restorePoint.volid));
const configFile = { part: "VM configuration", size: 0, mode: "none" };
const diskFile = { part: "scsi0", size: 1024, mode: "encrypt" };
assert.deepEqual(compareArchiveFiles([configFile, diskFile, { part: "Other file" }, { part: "scsi1" }],
  [diskFile, { ...configFile, mode: "sign-only" }, { part: "scsi2" }]).map(r => r.result),
  ["Encryption changed", "Same metadata", "Ambiguous", "Selected only", "Comparison only"]);
assert.equal(compareArchiveFiles([configFile], [{ ...configFile, size: null }])[0].result, "Unknown");
assert.equal(compareArchiveFiles([configFile], [{ ...configFile, size: 1 }])[0].result, "Size changed");
assert.equal(compareArchiveFiles([diskFile, diskFile], [diskFile])[0].result, "Ambiguous");
const recoveryStatus = (changes, overrides = {}) => inventory({
  ...source, managed: [1], backups: [{ ...restorePoint, ...changes }], ...overrides,
}).backups[0].Recovery;
const payload = (format, ...files) => inventory({ ...source, backups: [
  { ...restorePoint, format, files: files.map(part => ({part})) },
] }).backups[0].Payload;
assert.equal(payload("pbs-vm", "efidisk0", "tpmstate0"), "No disk image listed");
assert.equal(payload("pbs-vm", "scsi0"), "Disk image");
assert.equal(payload("pbs-ct", "Filesystem metadata"), "No filesystem listed");
assert.equal(payload("pbs-ct", "Container filesystem"), "Filesystem");
assert.equal(payload("pbs-vm", "Other file"), "Unknown");
assert.equal(payload("pbs-ct"), "Unknown");
assert.equal(recoveryStatus({}), "Check destination");
assert.equal(recoveryStatus({ verification: "failed" }), "Verification failed");
assert.equal(recoveryStatus({ format: "pbs-vm" }), "No matching instance");
assert.equal(recoveryStatus({ volid: "store/ct/1/101" }), "Invalid backup identity");
assert.equal(recoveryStatus({}, { protected: [1] }), "Outside management");
assert.equal(recoveryStatus({}, { managed: [] }), "Outside management");
assert.equal(recoveryStatus({}, { errors: ["PBS backup inventory"] }), "Inventory unavailable");
assert.equal(recoveryStatus({}, { guests: [{ ...source.guests[0], lock: "backup" }] }), "Instance locked");
assert.equal(recoveryStatus({}, { backups: [restorePoint, restorePoint] }), "Invalid backup identity");

const iso = "local:iso/live.iso";
const media = inventory({ ...source, volumes: [
  { vmid: 4, node: "b", storage: "local", device: "ide2", role: "CD-ROM", iso },
], images: ["a", "b"].map(node => ({ node, content: "iso", storage: "local", volid: iso })) });
assert.deepEqual(media.images.slice(0, 2).map(i => i["Configured drives"]), [0, 1]);
assert.equal(usesImage(media.volumes[0], { ...media.images[0], Host: "Shared" }), true);
assert.equal(usesImage(media.volumes[0], { ...media.images[1], Volume: iso + ".old" }), false);
assert.equal(poolContents({ Pool: "local", Host: "b" }, media)[0].ISO, iso);

const bridge = { iface: "vmbr0", type: "bridge", active: 1, bridge_ports: "nic2", bridge_vlan_aware: 1, bridge_vids: "2-40 52,60-90" };
const adapter = { Bridge: "vmbr0", VLAN: "40" };
const check = (host, nic = {}) => bridgeCheck({ ...adapter, ...nic }, [{ ...bridge, ...host }]);
for (const VLAN of ["2", "40", "52", "60", "90"]) assert.equal(check({}, { VLAN }).type, "success");
for (const VLAN of ["1", "41", "53", "91", "0", "4e1"]) assert.equal(check({}, { VLAN }).type, "warning");
for (const bridge_vids of [null, "40-1", "2-40-90", "2-4095", "40 bad", "2e1-41"])
  assert.equal(check({ bridge_vids }).type, "warning");
assert.equal(check({ bridge_vlan_aware: 0 }, { VLAN: "Untagged" }).type, "success");
for (const host of [{ iface: "vmbr1" }, { active: 0 }, { bridge_vlan_aware: 0 }, { type: "eth" }, { bridge_ports: "none" }])
  assert.equal(check(host).type, "warning");
for (const bad of [null, [], [null], [bridge, bridge]]) assert.equal(bridgeCheck(adapter, bad).type, "warning");
for (const nic of [{ Trunks: "20;30" }, { Link: "Disconnected" }, { Bridge: undefined }])
  assert.equal(check({}, nic).type, "warning");
assert.match(check({}, { Trunks: "20;52;60" }).text, /Configured VLANs match/);
assert.match(check({}, { Trunks: "20;53;60" }).text, /outside.*53/);
assert.match(check({}, { Trunks: "20;;60" }).text, /Invalid/);
assert.match(check({}, { VLAN: "Untagged", Trunks: "41" }).text, /outside.*41/);
const mapped = inventory({ ...source, networks: [{ vmid: 1, node: "a", interface: "net0", bridge: "vmbr0", tag: "40", link_down: "1", trunks: "20;30" }] });
assert.equal(mapped.bridges[0].Link, "Disconnected");
assert.equal(mapped.bridges[0].Trunks, "20;30");

const resource = { vmid: 1, name: "guest", type: "lxc", node: "a", status: "running",
  cpu: 0, mem: 512, maxmem: 1024, disk: 32, maxdisk: 128, uptime: 120, netin: 5000, netout: 0 };
const baseline = { ...resource, uptime: 110, netin: 3000 };
const target = [{ ID: 1, Name: "guest", Host: "a", Type: "LXC" }];
const sampleIO = (uptime, n) => ({ ...resource, uptime, diskread: n, adapters: { net0: { netin: n } },
  disks: { scsi0: { rd_bytes: n * 10, rd_operations: n, rd_total_time_ns: n * 2000000, failed_rd_operations: 0 } } });
const ioNow = sampleIO(110, 100);
const io = guestIO(target[0], ioNow, sampleIO(105, 90));
assert.equal(io.disks[0].rate, 2);
assert.equal(io.disks[2].rate, 20);
assert.equal(io.disks[2].iops, 2);
assert.equal(io.disks[2].latency, 2);
assert.equal(io.disks[2].failed, 0);
assert.equal(io.disks[3].rate, null);
assert.equal(io.adapters[2].rate, 2);
for (const old of [undefined, sampleIO(111, 50), sampleIO(108, 101), sampleIO(75, 70), { ...sampleIO(105, 1), node: "b" }])
  assert.equal(guestIO(target[0], ioNow, old).disks[2].rate, null);
assert.equal(guestIO(target[0], ioNow, sampleIO(105, 100)).disks[2].latency, null);
assert.throws(() => guestIO(target[0], { ...ioNow, name: "other" }));
const [usage] = guestUsage(target, [resource], [baseline]);
assert.equal(usage.cpu, 0);
assert.equal(usage.memory, .5);
assert.equal(usage.disk, .25);
assert.equal(usage.netin, 200);
assert.equal(usage.netout, 0);
assert.equal(usage.diskread, undefined);
for (const prior of [[], [baseline, baseline], [resource], [{ ...baseline, uptime: 200 }], [{ ...baseline, uptime: 2 }],
  [{ ...baseline, status: "stopped" }], [{ ...baseline, netin: 7000 }], [{ ...baseline, node: "b" }]])
  assert.equal(guestUsage(target, [resource], prior)[0].netin, undefined);
for (const live of [[], [resource, resource], [{ ...resource, name: "other" }], [{ ...resource, node: "b" }],
  [{ ...resource, type: "qemu" }], [{ ...resource, template: 1 }]])
  assert.equal(guestUsage(target, live, [baseline])[0].state, "Unavailable");
assert.equal(guestUsage(target, [{ ...resource, status: "stopped" }])[0].cpu, undefined);
assert.equal(guestUsage(target, [{ ...resource, maxmem: 0 }])[0].memory, undefined);
assert.equal(guestUsage([{ ...target[0], Type: "VM" }], [{ ...resource, type: "qemu" }])[0].disk, undefined);

const ruleGuest = rows.firewallRules.find(t => t.guest === 1);
assert.equal(ruleGuest.url, "/inspect/guest/1/rules");
assert.equal(rows.firewallRules.length, 3);
const rules = firewallRows([{ ...ruleGuest, rules: [
  { pos: 2, type: "in", action: "ACCEPT", enable: 0, dport: "443", comment: "hidden" },
  { pos: 0, type: "group", action: "web", enable: 1 },
]}, { label: "other", rules: [{ pos: 0, action: "DROP" }] }, { label: "missing", rules: null }]);
assert.deepEqual(rules.map(r => r.Position), [0, 2, 0]);
assert.deepEqual(rules.map(r => r.State), ["Enabled", "Disabled", "Not set"]);
assert.equal(rules[1]["Destination port"], "443");
assert(!JSON.stringify(rules).includes("hidden"));
const refs = ruleReferences("local,+dc/global,+guest/guestSet,local,192.0.2.1,::1,../path", ruleGuest);
assert.deepEqual(refs.map(r => r.lookups.map(l => l.url)), [
  ["/inspect/guest/1/aliases", "/cluster/aliases"], ["/cluster/ipsets?name=global"], ["/inspect/guest/1/ipsets?name=guestSet"],
]);
assert.equal(ruleReferences("+guest/guestSet", { label: "Host" }).length, 0);

import { launchReview, launchSlots, launchStatus, launchCapacity } from "./launch.js";
const worker = { slots: { 101: "192.0.2.1/24", 102: "192.0.2.2/24", 103: "192.0.2.3/24", 104: "192.0.2.4/24" }, occupied: ["101"] };
const guests = { guests: [{ vmid: 102, name: "nc-used" }], networks: [{ ip: "192.0.2.3/32" }] };
const choices = launchSlots(worker, guests);
assert.deepEqual(choices.map(o => o.disabled), [true, true, true, false]);
assert.deepEqual(launchSlots({ slots: worker.slots }, guests).map(o => o.disabled), [true, true, true, true]);
assert.deepEqual(launchSlots(worker, null).map(o => o.disabled), [true, true, true, true]);
const form = { tool: "terraform", kind: "vm", slot: "104", name: "nc-demo", cores: "2", memory: "2048", disk: "24", key: "ignored" };
const launchTarget = { node: "a", placement: { storage: "local", vm: "s:iso/os.iso", lxc: "s:vztmpl/os.tar" } };
const launchInventory = {
  nodes: [{ node: "a", status: "online", maxmem: 8 * 2 ** 30, mem: 3 * 2 ** 30 }],
  storage: [{ node: "b", storage: "local", status: "available", maxdisk: 2 ** 40, disk: 0, content: "images" },
    { node: "a", storage: "local", status: "available", maxdisk: 32 * 2 ** 30, disk: 8 * 2 ** 30, content: "images,rootdir" }],
  images: [{ node: "Shared", volid: launchTarget.placement.vm, content: "iso", size: 100 },
    { node: "b", volid: launchTarget.placement.lxc, content: "vztmpl", size: 100 }],
};
const estimate = launchCapacity(form, launchTarget, launchInventory);
assert.equal(estimate.media, true);
assert.deepEqual(estimate.rows.map(r => r.remaining), [3 * 2 ** 30, -4 * 2 ** 20]);
const ctEstimate = launchCapacity({ ...form, kind: "lxc", disk: "8" }, launchTarget, launchInventory);
assert.equal(ctEstimate.media, false);
assert.equal(ctEstimate.rows[1].remaining, 16 * 2 ** 30);
assert.equal(launchCapacity({ ...form, disk: "" }, launchTarget, launchInventory).rows[1].remaining, null);
assert.deepEqual(launchCapacity(form, launchTarget, null).rows.map(r => r.remaining), [null, null]);
assert.deepEqual(launchCapacity(form, launchTarget, { ...launchInventory, nodes: [], storage: launchInventory.storage.slice(0, 1) })
  .rows.map(r => r.free), [null, null]);
const launch = changes => launchReview({ ...form, ...changes }, choices, guests);
assert.equal(launch({}).command, "console/nash plan vm 104 nc-demo --cores 2 --memory 2048 --disk 24");
assert.equal(launch({}).spec.key, "");
for (const change of [{ name: "nc-used" }, { name: "nc-unsafe;cmd" }, { disk: "23" }, { disk: "65" },
  { disk: "2e1" }, { slot: "101" }, { slot: "105" }, { kind: "lxc", key: "private" }])
  assert(!launch(change).spec);
const publicKey = "ssh-ed25519 " + Buffer.concat([Buffer.from("\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"), Buffer.alloc(32)]).toString("base64");
const lxcPlan = launch({ kind: "lxc", disk: "8", key: publicKey + " private-comment" });
assert.equal(lxcPlan.spec.key, publicKey);
assert.equal(lxcPlan.spec.disk, 8);
assert(lxcPlan.command.endsWith("--key PATH.pub"));

const createJob = { spec: form, created: 100, updated: 120, status: "completed" };
const createdGuest = { vmid: 104, type: "qemu", name: form.name, node: "a", status: "running" };
const task = { type: "qmcreate", node: "a", starttime: 110, id: "104", ref: "create" };
const launchTasks = [task, { ...task, type: "qmstart", ref: "start" }, { ...task, type: "vzcreate" },
  { ...task, node: "b" }, { ...task, starttime: 99 }, { ...task, starttime: 121 }, { ...task, id: "105" }];
assert.deepEqual(launchStatus(createJob, "a", [createdGuest], launchTasks).tasks.map(t => t.ref), ["create", "start"]);
for (const changed of [[], [createdGuest, createdGuest], [{ ...createdGuest, name: "reused" }],
  [{ ...createdGuest, type: "lxc" }], [{ ...createdGuest, node: "b" }], [{ ...createdGuest, template: 1 }]])
  assert(!launchStatus(createJob, "a", changed, launchTasks).guest);

const progressLine = "INFO:  13% (33.4 GiB of 256.0 GiB) in 1m 40s, read: 366.9 MiB/s, write: 0 B/s";
const partialRun = backupChunk({ entries: [] }, runLines(["INFO: Starting Backup of VM 111 (qemu)", progressLine]));
assert.deepEqual(partialRun.entries[0].transfer, { percent: 13, size: "33.4 GiB of 256.0 GiB", elapsed: "1m 40s",
  read: "366.9 MiB/s", write: "0 B/s" });
const fullRun = backupChunk(partialRun, runLines([progressLine.replace("13%", "100%"), progressLine.replace("13%", "101%")]));
assert.equal(fullRun.entries[0].transfer.percent, 100);
assert.equal(backupResults(fullRun, false, [])[0].result, "In progress");
assert.equal(backupResults(fullRun, true, [])[0].result, "Incomplete");
assert.equal(backupChunk(started, runLines([progressLine])).entries[0].transfer, undefined);

const validating = backupChunk(fullRun, runLines([
  "INFO: scsi0: dirty-bitmap status: OK (1.0 GiB of 256.0 GiB dirty)",
  "INFO: using fast incremental mode (dirty-bitmap), 1.0 GiB dirty of 256.0 GiB total",
  "INFO: Waiting for server to finish backup validation...",
  "INFO: backup was done incrementally, reused 255.0 GiB (99%)",
  "INFO: backup was done incrementally, reused 256.0 GiB (101%)",
  "INFO: scsi1: dirty-bitmap status: /private/path",
]));
assert.deepEqual(validating.entries[0].vm, {
  Phase: "Waiting for server validation", "scsi0 bitmap": "OK (1.0 GiB of 256.0 GiB dirty)",
  "Changed blocks": "1.0 GiB of 256.0 GiB", Reused: "255.0 GiB (99%)",
});
assert.equal(backupResults(validating, false, [])[0].result, "In progress");
const finishing = backupChunk(validating, runLines(["INFO: transferred 1.0 GiB in 10 seconds (102.4 MiB/s)",
  "INFO: stopping kvm after backup task", "INFO: Finished Backup of VM 111 (00:01:44)",
  "INFO: aborting backup job", "INFO: Starting Backup of VM 111 (lxc)", "INFO: starting kvm to execute backup task"]));
assert.equal(finishing.entries[0].vm.Transferred, "1.0 GiB in 10s · 102.4 MiB/s");
assert.equal(finishing.entries[0].vm.Phase, "Stopping backup process");
assert.equal(finishing.entries[1].vm, undefined);

const withFiles = { ...restorePoint, files: [{ part: "Container filesystem" }] };
assert.match(inventory({ ...source, backups: [withFiles] }).backups[0]["Recovery checks"], /configuration is not listed/);
assert.equal(inventory({ ...source, backups: [withFiles, withFiles] }).backups[0]["Recovery checks"], "Unavailable");

import { migrationChunk } from "./migrationRun.js";
const transferLines = (...lines) => lines.map(text => ({ text }));
const mirrored = migrationChunk({}, transferLines(
  "2026-12-20 00:02:56 starting migration of VM 123 to node 'target' (192.0.2.3)",
  "mirror-scsi0: transferred 716.0 MiB of 32.0 GiB (2.19%) in 1s",
  "mirror-efidisk0: transferred 528.0 KiB of 528.0 KiB (100.00%) in 1s, ready",
  "migration active, transferred 366.4 MiB of 2.0 GiB VM-state, 4.1 GiB/s"));
assert.equal(mirrored.target, "target");
assert.equal(mirrored.disks.scsi0.percent, 2.19);
assert.equal(mirrored.disks.efidisk0.percent, 100);
assert.equal(mirrored.phase, "Transferring VM state");
const ended = migrationChunk(mirrored, transferLines(
  "average migration speed: 1.0 GiB/s - downtime 65 ms",
  "migration completed, transferred 538.5 MiB VM-state", "TASK ERROR: failure"));
assert.equal(ended.phase, "Task error");
assert.match(ended.average, /65 ms/);
assert.equal(ended.memory, "538.5 MiB transferred");
assert.equal(mirrored.phase, "Transferring VM state");
const sentEstimate = migrationChunk({}, transferLines("total estimated size is 189M",
  "transferred 1.0 B of 1.0 B (110.00%)", "[sensitive line hidden]"));
assert.equal(sentEstimate.estimate, "189M");
assert.deepEqual(sentEstimate.disks, {});
assert.equal(migrationChunk({}, transferLines("transferred 0.0 B of 4.0 MiB (0.00%)")).disks["Disk copy"].percent, 0);

const diskMove = migrationChunk({}, transferLines("create full clone of drive efidisk0 (pool:disk)",
  "adding source volume 'pool:disk' as 'unused0' to config", "TASK OK"));
assert.equal(diskMove.phase, "Updating disk configuration");
assert.deepEqual(diskMove.disks, {});
assert.equal(migrationChunk(diskMove, transferLines("transferred 2.0 MiB of 4.0 MiB (50.00%)")).disks.efidisk0.percent, 50);

import { bootCommand, guestCommand, migrationCommand, migrationTotals, reconcileMoves } from "./data.js";
const cliRoute = { guest: { ID: 101, Name: "guest-1", Host: "one", State: "running", Type: "LXC" }, target: "two" };
const bootVm = { ...cliRoute.guest, Type: "VM", "Boot order": "sata0 → net0" };
assert.equal(bootCommand(bootVm, ["net0", "sata0"]), "console/nash edit 101 qemu one guest-1 boot_order net0,sata0");
for (const devices of [["net0"], ["net0", "net0"], ["net0", "ide2"], ["sata0", "net0"]])
  assert.equal(bootCommand(bootVm, devices), null);
assert.equal(bootCommand({ ...bootVm, "Boot order": "net0 → sata0;id" }, ["sata0;id", "net0"]), null);
assert.equal(guestCommand({ ...cliRoute.guest, Host: "two" }, "placement"), "console/nash guest-check 101 lxc two guest-1 running placement");
assert.equal(guestCommand(cliRoute.guest, "backup"), "console/nash guest-check 101 lxc one guest-1 running backup");
assert.equal(guestCommand(cliRoute.guest, "migrate", "", false, "two"), migrationCommand([cliRoute]));
assert.equal(guestCommand({ ...cliRoute.guest, Type: "VM" }, "snapshot", "before", true),
  "console/nash guest-check 101 qemu one guest-1 running snapshot --snapshot before --memory");
for (const snap of ["", "current", "foo;id", "oops\n", "$(echo)"])
  assert.equal(guestCommand(cliRoute.guest, "delete-snapshot", snap), null);
assert.equal(guestCommand(cliRoute.guest, "snapshot", "before", true), null);
assert.equal(guestCommand(cliRoute.guest, "apply"), null);
assert.equal(guestCommand({ ...cliRoute.guest, Host: "one;id" }, "backup"), null);
assert.equal(migrationCommand([cliRoute]), "console/nash migration-check --route 101 lxc one guest-1 running two");
assert.equal(migrationCommand([{ ...cliRoute, target: "two;reboot" }]), null);
assert.equal(migrationCommand([{ ...cliRoute, guest: { ...cliRoute.guest, Name: "$(echo bad)" } }]), null);
const savedRoute = { ID: 42, Type: "LXC", Name: "example", Host: "a", State: "running", target: "b" };
const matchMove = (instances, eligible = true) => reconcileMoves([savedRoute], instances,
  [{ guest: savedRoute, target: "b", eligible }]);
assert.deepEqual(matchMove([savedRoute]).selection, ["42/b"]);
assert.equal(matchMove([{ ...savedRoute, Host: "b" }]).changed[0].status, "At destination");
for (const delta of [{ ID: 43 }, { Type: "VM" }, { Name: "other" }, { Host: "c" }, { State: "stopped" }])
  assert.equal(matchMove([{ ...savedRoute, ...delta }]).selection.length, 0);
assert.equal(matchMove([savedRoute, savedRoute]).selection.length, 0);
assert.equal(matchMove([savedRoute], false).selection.length, 0);

const routeSample = (ID, target, free) => ({ guest: { ID, State: "running" }, result: "Passed", target,
  capacity: [{ resource: "RAM", required: 3, free }, { resource: "RAM", devices: ["rootfs"], required: 5, free: 30 },
    { resource: "shared", devices: ["mp1"], shared: true, required: null }] });
const moves = [routeSample(1, "a", 10), routeSample(2, "a", 5), routeSample(3, "b", 12)];
assert.deepEqual(migrationTotals(moves).map(r => [r.target, r.resource, r.required, r.free]), [
  ["a", "RAM", 6, 5], ["a", "Storage · RAM", 10, 30], ["b", "RAM", 3, 12], ["b", "Storage · RAM", 5, 30],
]);
assert.equal(migrationTotals([...moves, { result: "Blocked" }]), null);
assert.equal(migrationTotals([routeSample(4, "a", null)]), null);
assert.equal(migrationTotals([{ ...moves[0], capacity: [] }]), null);

const events = [];
const keyboard = { sendKey: (...args) => events.push(args) };
sendConsoleKey(keyboard, "Delete", ["Ctrl", "Alt"]);
sendConsoleKey(keyboard, "F1", ["Unknown"]);
sendConsoleKey({ ...keyboard, viewOnly: true }, "A", ["Super"]);
assert.deepEqual(events, []);
sendConsoleKey(keyboard, "C", ["Ctrl", "Shift"]);
assert.deepEqual(events, [[0xffe3, "ControlLeft", true], [0xffe1, "ShiftLeft", true], [67, "KeyC"],
  [0xffe1, "ShiftLeft", false], [0xffe3, "ControlLeft", false]]);
events.length = 0;
assert.throws(() => sendConsoleKey({ sendKey: (...args) => {
  if (args[1] === "AltLeft") throw Error("disconnected");
  events.push(args);
} }, "Tab", ["Ctrl", "Alt"]));
assert.deepEqual(events.at(-1), [0xffe3, "ControlLeft", false]);
for (const id of keyboardRows.flat()) {
  events.length = 0;
  sendConsoleKey(keyboard, id);
  assert.equal(events.length, 1, id);
  assert.ok(Number.isInteger(events[0][0]));
}

const printable = new Set();
for (const id of keyboardRows.flat()) {
  for (const modifiers of [[], ["Shift"]]) {
    const label = keyLabel(id, modifiers);
    if (label.length !== 1) continue;
    printable.add(label);
    events.length = 0;
    sendConsoleKey(keyboard, id, modifiers);
    assert.equal(events[modifiers.length][0], label.charCodeAt(0));
  }
}
assert.equal([...printable].sort().join(""), Array.from({ length: 94 }, (_, i) => String.fromCharCode(i + 33)).join(""));
events.length = 0;
sendConsoleKey(keyboard, "Backspace", ["Alt", "Ctrl"]);
sendConsoleKey(keyboard, "Backspace");
sendConsoleKey(keyboard, "\\", ["Shift"]);
sendConsoleKey(keyboard, "/");
assert.deepEqual(events, [[0xff08, "Backspace"], [0xffe1, "ShiftLeft", true], [124, "Backslash"],
  [0xffe1, "ShiftLeft", false], [47, "Slash"]]);

import { taskDownload } from "./taskDownload.js";
const logPage = start => ({ more: start === 0, lines: [1, 2].map(i => ({
  n: start + i, text: i === 1 ? "[sensitive line hidden]" : "sample · Δ",
})) });
const progress = [];
const savedLog = await taskDownload(3, logPage, n => progress.push(n));
assert.deepEqual(progress, [2, 3]);
assert.equal(await savedLog.text(), "1\t[sensitive line hidden]\n2\tsample · Δ\n3\t[sensitive line hidden]\n");
for (const page of [{ lines: [] }, logPage(1), { ...logPage(0), more: false }])
  await assert.rejects(taskDownload(3, () => page, () => {}), /incomplete/);

await assert.rejects(taskDownload(1, () => ({ lines: [{ n: 1, text: "partial", truncated: true }] }), () => {}), /truncated/);

const storeConfig = { storage: "data", type: "dir", nodes: "a,b", content: "iso,images", shared: 0 };
const liveStore = { ...storeConfig, content: "images,iso", enabled: 1, active: 1, total: 1024, avail: 0 };
const reportStores = (rows, extra = {}) => storeReports([{ ...storeConfig, ...extra }], [["a", rows], ["b", null], ["c", []]]);
const [onlinePool, failedPool, outsidePool] = reportStores([liveStore]);
assert.equal(onlinePool.Review, "");
assert.equal(onlinePool.Free, "0 GiB");
assert.equal(failedPool.Review, "Unavailable");
assert.equal(outsidePool.Expected, "Outside scope");
assert.equal(outsidePool.Review, "");
assert.equal(reportStores([liveStore], { disable: 1 })[0].Review, "Unexpectedly active");
assert.equal(reportStores([{ ...liveStore, active: 0, enabled: 0 }], { disable: 1 })[0].Review, "");
assert.equal(reportStores([{ ...liveStore, active: 0 }])[0].Review, "Inactive");
assert.equal(reportStores([liveStore, liveStore])[0].Review, "Ambiguous");
assert.equal(reportStores([{ ...liveStore, total: 0 }])[0].Capacity, "—");
assert.equal(reportStores([liveStore], { nodes: "a,old" }).at(-1).Review, "Unknown host");
assert.match(reportStores([liveStore], { shared: 1, type: "pbs", content: "backup" })[0].Review, /Type differs.*Sharing differs.*Content differs/);
assert.match(storeReports([], [["a", [liveStore]]])[0].Review, /Check definition/);

import { componentRows, hardwareEdit } from "./data.js";
const hwRows = [{ key: "name", value: bootVm.Name }, { key: "cores", value: 2 }, { key: "sockets", value: 2 },
  { key: "cpulimit", value: "4" }, { key: "memory", value: "8192" }, { key: "balloon", value: 4096 }];
const cpuEdit = hardwareEdit(bootVm, "cores", hwRows, "4");
assert.equal(cpuEdit.summary, "2 → 4 cores per socket · 4 → 8 total vCPUs");
assert.match(cpuEdit.context, /CPU limit · 4/);
assert.equal(cpuEdit.command, "console/nash edit 101 qemu one guest-1 cores 4");
for (const n of [null, "2", "65", "1.5", "1;id"]) assert.equal(hardwareEdit(bootVm, "cores", hwRows, n).valid, false);
assert.match(hardwareEdit(bootVm, "memory", hwRows, "4096").context, /4096 MiB/);
assert.equal(hardwareEdit(bootVm, "memory", hwRows, "4097").valid, false);
assert.match(hardwareEdit(bootVm, "cores", hwRows.slice(1), "3").error, /identity/);
assert.match(hardwareEdit(bootVm, "memory", [...hwRows, { key: "swap", pending: 0 }], "4096").error, /pending/);
const hwDisk = { State: "Current", Device: "scsi0", Volume: "fast:disk", size: "32G", Storage: "fast" };
const hwVolumes = [{ ...hwDisk, ID: bootVm.ID, Guest: bootVm.Name, Host: bootVm.Host, Role: "Attached" }];
const hardwareReport = { id: bootVm.ID, host: bootVm.Host, name: bootVm.Name, kind: "qemu", disks: [hwDisk],
  components: [...hwRows, { key: "scsi0", value: "fast" }, { key: "boot", value: "order=sata0;net0" }]
    .map(r => ({ Setting: r.key, Current: r.value, Change: "None", Pending: null })) };
const components = changes => componentRows(bootVm, { ...hardwareReport, ...changes }, hwVolumes);
assert.deepEqual(components({}).filter(r => r.edit).map(r => r.edit).sort(), ["disk", "hardware", "hardware", "order"]);
assert.equal(components({ host: "other" }), null);
assert.equal(components({ kind: "lxc" }), null);
assert(!components({ locked: true }).some(r => r.edit));
assert(!components({ disks: [hwDisk, hwDisk] }).some(r => r.edit === "disk"));
const pendingHardware = components({ components: [...hardwareReport.components,
  { Setting: "swap", Current: 256, Pending: 0, Change: "Modify" }, { Setting: "net0", Change: "Remove" }] });
assert.equal(pendingHardware.find(r => r.Key === "swap").Pending, "0 MiB");
assert.equal(pendingHardware.find(r => r.Key === "memory").edit, undefined);
assert.equal(pendingHardware.find(r => r.Key === "net0").Pending, "Remove");
const grow = (value, rows = [hwDisk], volumes = hwVolumes) => hardwareEdit(bootVm, "disk", rows, value, volumes);
assert.equal(grow("40", [hwDisk, { State: "Current", Device: "ide2", media: "cdrom" }]).summary, "32 → 40 GiB (+8 GiB)");
assert.equal(grow("30").valid, false);
assert.equal(grow("1100", [{ ...hwDisk, size: "1T" }]).summary, "1024 → 1100 GiB (+76 GiB)");
assert.equal(grow("1024", [{ ...hwDisk, size: "1T" }]).valid, false);
assert.match(grow("1024", [{ ...hwDisk, size: "0.5T" }]).error, /verify/);
assert.match(grow("40", [hwDisk], []).error, /inventory/);
assert.match(grow("40", [hwDisk, hwDisk]).error, /one eligible/);
assert.match(grow("40", [{ ...hwDisk, backup: "0" }]).error, /excluded/);
assert.match(grow("40", [{ ...hwDisk, State: "Pending removal" }]).error, /pending/);

import { retentionCommand } from "./data.js";
assert.equal(retentionCommand(cliRoute.guest, "night"), "console/nash retention 101 lxc one guest-1 night");
assert.equal(retentionCommand(cliRoute.guest, "night;id"), null);

import { runtimeSample, runtimeSummary } from "./data.js";
const liveVM = { ID: 133, Type: "VM", Name: "demo", Host: "one" };
const livePoint = { vmid: 133, type: "qemu", name: "demo", node: "one", status: "running", qmpstatus: "running",
  cpu: 0.25, mem: 1024, maxmem: 2048, memhost: 1024, pressurecpusome: 1.2, pressurecpufull: 0,
  uptime: 20, time: 100, netin: 500, netout: 200, diskread: 123 };
const firstPoint = runtimeSample(liveVM, livePoint);
assert.equal(firstPoint.history[0].netin, undefined);
const secondPoint = { ...livePoint, time: 105, uptime: 25, netin: 600, diskread: 10 };
const liveSeries = runtimeSample(liveVM, secondPoint, firstPoint);
assert.equal(liveSeries.history[1].netin, 20);
assert.equal(liveSeries.history[1].netout, 0);
assert.equal(liveSeries.history[1].diskread, undefined);
assert.equal(liveSeries.current.netin, 600);
for (const patch of [{ uptime: 0 }, { time: 150 }, { qmpstatus: "paused" }, { time: 99 }])
  assert.equal(runtimeSample(liveVM, { ...secondPoint, ...patch }, firstPoint).history.length, 1);
assert.equal(runtimeSample(liveVM, { ...livePoint, status: "stopped" }, firstPoint).history.length, 0);
for (const patch of [{ name: "other" }, { vmid: 10 }, { type: "lxc" }, { node: "two" }])
  assert.throws(() => runtimeSample(liveVM, { ...livePoint, ...patch }, firstPoint));
let rolling;
for (let i = 0; i < 100; i++) rolling = runtimeSample(liveVM, { ...livePoint, time: 100 + i * 5, uptime: i * 5 }, rolling);
assert.equal(rolling.history.length, 61);
assert.equal(runtimeSummary(livePoint)["Memory source"], "Host accounting");
assert.equal(runtimeSummary(livePoint)["CPU pressure (some / full)"], "1.20% / 0.00%");
assert.equal(runtimeSummary({ ...livePoint, ballooninfo: { total_mem: 1024, free_mem: 0 } })["Memory source"], "Guest balloon driver");
assert.equal(runtimeSummary({ ...livePoint, type: "lxc", maxswap: 0 })["Swap used"], "No swap");
assert.equal(runtimeSummary({ ...livePoint, status: "stopped" })["Memory used"], undefined);

import { snapshotImpact } from "./data.js";
const impactPoint = { name: "base", vmid: 101, node: "one", created: 10 };
const impactReport = { id: 101, host: "one", kind: "lxc", name: "guest-1", snapshot: "base", created: 10, verified: 20 };
const impactBackup = { ID: 101, Format: "pbs-ct", Storage: "pool", Volume: "pool/ct/101/20", Verification: "Verified" };
const impactCheck = (report, backups) => snapshotImpact(cliRoute.guest, impactPoint, report, backups);
assert.deepEqual(impactCheck(impactReport, [impactBackup]), {
  archive: "#backups/pool%2Fct%2F101%2F20", command: "console/nash snapshot-impact 101 lxc one guest-1 base 10" });
for (const patch of [{ id: 104 }, { host: "two" }, { name: "new" }, { created: 12 }, { snapshot: "other" }, { kind: "qemu" }])
  assert.equal(impactCheck({ ...impactReport, ...patch }, []), null);
for (const points of [[], [impactBackup, impactBackup], [{ ...impactBackup, Format: "pbs-vm" }],
                      [{ ...impactBackup, Verification: "Failed" }], [{ ...impactBackup, Volume: "pool/ct/101/21" }]])
  assert.equal(impactCheck(impactReport, points).archive, null);

import { notificationMatch, notificationRows } from "./data.js";
const severityRule = { op: "severity", values: ["error"] }, unsupported = { op: "regex" };
const routeRule = { op: "all-of", args: [severityRule, { op: "type", values: ["vzdump"] }] };
const exampleEvent = { severity: "error", type: "vzdump" };
const notificationFixture = { targets: [{ name: "hook" }, { name: "mail", disable: 1 }, { name: "other" }],
  matchers: [{ name: "backup", target: ["hook", "mail", "gone"], rule: routeRule }] };
assert.deepEqual(notificationRows(notificationFixture, exampleEvent, true).map(r => r.Preview),
  ["Target unavailable", "Would route", "Target disabled", "Unreferenced"]);
assert.equal(notificationRows(notificationFixture, { severity: "warning" }, false)[0].Preview, "No match");
assert.equal(notificationMatch(routeRule, { severity: "error" })[0], null);
for (const [op, args, expected] of [["not", [unsupported], null], ["any-of", [unsupported, routeRule], true],
  ["one-of", [unsupported, routeRule], null], ["one-of", [routeRule, severityRule, unsupported], false]]) {
  assert.equal(notificationMatch({ op, args }, exampleEvent)[0], expected);
}

for (const action of ["start", "shutdown", "reboot"]) {
  const State = action === "start" ? "stopped" : "running";
  assert.equal(guestCommand({ ...cliRoute.guest, State }, action),
    `console/nash guest-check 101 lxc one guest-1 ${State} ${action}`);
}

import { sequenceCheck } from "./data.js";
const seqRow = { name: "demo", vmid: 110, type: "lxc", status: "running", position: 1, managed: true };
const seqReport = { spec: { name: "demo", id: 110, kind: "lxc", state: "running", host: "src", action: "shutdown" },
  result: "Passed", notes: ["Downtime"] };
assert.equal(sequenceCheck(seqRow, "src", true, seqReport).href, "#instances/110/review/shutdown/lxc/src/demo");
assert.equal(sequenceCheck(seqRow, "src", false), null);
for (const change of [{ position: null }, { managed: false }, { status: "stopped" }])
  assert.equal(sequenceCheck({ ...seqRow, ...change }, "src", true), null);
for (const change of [{ id: 111 }, { host: "dst" }, { kind: "qemu" }, { name: "other" }, { state: "stopped" }, { action: "stop" }])
  assert.equal(sequenceCheck(seqRow, "src", true, { ...seqReport, spec: { ...seqReport.spec, ...change } }).result, "Unavailable");
assert.equal(sequenceCheck(seqRow, "src", true, { ...seqReport, result: "Blocked" }).href, null);
assert.equal(sequenceCheck({ ...seqRow, status: "stopped" }, "src", false).command,
  "console/nash guest-check 110 lxc src demo stopped start");

import { copyCommand } from "./data.js";
assert.equal(copyCommand(cliRoute.guest, "clone", "dst"), "console/nash copy-check clone 101 lxc one guest-1 dst");
assert.equal(copyCommand(cliRoute.guest, "restore", "dst", 100, "pool"), "console/nash copy restore 101 lxc one guest-1 dst pool --time 100");
assert.equal(copyCommand(cliRoute.guest, "restore", "dst"), null);
assert.equal(copyCommand(cliRoute.guest, "clone", "dst;id"), null);
assert.equal(copyCommand(cliRoute.guest, "clone", "dst", null, "x;id"), null);

import { firewallPort } from "./data.js";
const checkPort = (value, port, extra) => firewallPort({ "Destination port": value, ...extra }, "Destination port", port);
for (const port of [0, 80, 8000, 8080, 8100, 65535]) {
  assert.equal(checkPort("0,80,8000:8100,65535", port), "Explicit match");
}
for (const port of [8, 79, 81, 7999, 8101]) assert.equal(checkPort("80,8000:8100", port), null);
assert.equal(checkPort("https,80", 443), "Check manually");
assert.equal(checkPort("443:80", 100), "Check manually");
assert.equal(checkPort("1:65536", 80), "Check manually");
assert.equal(checkPort(null, 443), "No port specified");
assert.equal(checkPort(null, 443, { Macro: "HTTPS" }), "Inspect reference");
assert.equal(checkPort(null, 443, { Direction: "group" }), "Inspect reference");
assert.equal(checkPort("8", 8, { Protocol: "icmp" }), null);
assert.equal(firewallPort({ "Destination port": "80", "Source port": "53" }, "Source port", 80), null);

import { processorRows } from "./data.js";
const cpuTable = processorRows({ host: "one", settings: [{ key: "cpu", value: "cputype=host,flags=+aes" }],
  hosts: [{ host: "one", flags: ["aes", "avx"], models: [{ name: "host", custom: 0 }] },
    { host: "two", flags: ["aes"], models: [] }, { host: "three" }] });
assert.deepEqual(cpuTable.differences, ["avx"]);
assert.equal(cpuTable.models[0].Guest, "Configured");
assert.equal(cpuTable.models[0].two, "Not listed");
assert.equal(cpuTable.flags[1].three, "Unavailable");
assert.equal(cpuTable.hardware[0].Placement, "Current");

const diskOptions = diskFields({ Device: "scsi0", replicate: "0", iops: "0", serial: "hidden", queues: "4" },
  { Device: "scsi0", queues: "4", bps_rd_max_length: "3", mbps_wr_max: "12.5", snapshot: "1", point: { name: "hidden" } });
assert.deepEqual(diskOptions.find(f => f.label === "Replication"), {label: "Replication", left: "Disabled", right: "—", changed: true});
assert.equal(diskOptions.find(f => f.label === "Combined limit (IOPS)").left, "0");
assert.equal(diskOptions.find(f => f.label === "Read bandwidth burst duration (s)").right, "3");
assert.equal(diskOptions.find(f => f.label === "Write burst (MB/s)").right, "12.5");
assert.equal(diskOptions.find(f => f.label === "Queues").changed, false);
assert(!JSON.stringify(diskOptions).includes("hidden"));
assert(!diskFields({ Device: "rootfs" })[0].changed);

const networkGuest = { ID: 1, Host: "one", Name: "guest" };
const settings = adapterSettings(networkGuest, [
  { Setting: "net0", State: "Current", hwaddr: nic.MAC, bridge: "old", tag: "12", firewall: "1", rate: "0" },
  { Setting: "net0", State: "Pending", hwaddr: nic.MAC, bridge: "new", firewall: "0", link_down: "1", rate: "0" },
  { Setting: "ipconfig0", State: "Current", ip: "dhcp" },
  { Setting: "ipconfig0", State: "Pending removal" },
  { Setting: "net1", State: "Pending", bridge: "extra", tag: "80", trunks: "40;60" },
]);
const option = (setting, label) => settings.fields.find(f => f.setting === setting && f.label === label);
assert.equal(option("net0", "VLAN tag").pending, "Omitted");
assert.equal(option("net0", "Firewall").pending, "No");
assert.equal(option("net0", "Rate limit (MB/s)").changed, false);
assert.equal(option("ipconfig0", "IPv4").pending, "Remove");
assert.equal(option("net1", "Configuration").pending, "Add");
assert.equal(settings.adapters.length, 3);
assert.equal(settings.adapters[1].Link, "Disconnected");
assert.equal(settings.adapters[2].Trunks, "40;60");
assert.equal(reportedAddresses(networkGuest, observed, settings.adapters.filter(a => a.State === "Current"))[0].Bridge, "old");

const scoped = { ...ruleGuest, rules: [{ iface: "net0", pos: 3 }, { type: "group", pos: 1 },
  { iface: "net2", pos: 5, enable: 0 }] };
const adapterFlags = [{ Scope: "Datacenter", Firewall: "Enabled" }, { Scope: "Guest", Firewall: "Not set" },
  { Scope: "net0", State: "Current", Firewall: "Disabled" }, { Scope: "net0", State: "Pending", Firewall: "Enabled" },
  { Scope: "net1", State: "Current", Firewall: "Enabled" }, { Scope: "net1", State: "Pending removal" }];
const byAdapter = firewallAdapters(scoped, adapterFlags, [{ name: "ipfilter-net1" }, { name: "ipfilter-net3" }, { name: "custom" }]);
assert.deepEqual(byAdapter.map(a => a.name), ["net0", "net1", "net2", "net3"]);
assert.deepEqual(byAdapter.map(a => [a.exact, a.unscoped]), [[1,1], [0,1], [1,1], [0,1]]);
assert.equal(byAdapter[0].current, "Disabled");
assert.equal(byAdapter[0].pending, "Enabled");
assert.equal(byAdapter[1].pending, "Remove");
assert.equal(byAdapter[1].set, "ipfilter-net1");
assert.equal(byAdapter[2].current, "Not listed");
assert.equal(byAdapter[3].guest, "Not set");
assert.equal(firewallAdapters(scoped, null, null)[0].current, "Unavailable");
assert.equal(firewallAdapters({ rules: null }, adapterFlags, null)[0].exact, undefined);

const deletePoint = { name: "before", snaptime: 100 };
const deleteRecord = { vmid: consoleVM.ID, node: consoleVM.Host, name: "before", created: 100 };
assert.equal(snapshotMatch(consoleVM, deletePoint, [deleteRecord]), deleteRecord);
for (const delta of [{ node: "other" }, { vmid: 3 }, { name: "other" }, { state: "delete" }, { created: 101 }])
  assert.equal(snapshotMatch(consoleVM, deletePoint, [{ ...deleteRecord, ...delta }]), null);
assert.equal(snapshotMatch(consoleVM, deletePoint, [deleteRecord, deleteRecord]), null);
assert.equal(snapshotMatch(consoleVM, { ...deletePoint, snapstate: "delete" }, [deleteRecord]), null);
assert.equal(deletionLink(consoleVM, "before", 100), "#instances/4/review/delete-snapshot/qemu/node/machine/before/100");
assert.equal(guestCommand(cliRoute.guest, "delete-snapshot", "before", false, null, 100),
  "console/nash guest-check 101 lxc one guest-1 running delete-snapshot --snapshot before --created 100");

{
  const guest = { ID: 112, Type: "VM", Host: "a", Snapshots: "Unavailable" };
  const sample = { instances: [guest], snapshots: [{ ...guest, Host: "b" }],
    volumes: [{ ...guest, Role: "Attached", Device: "scsi0", Storage: "shared" },
      { ...guest, Role: "CD-ROM", Device: "ide2", Storage: "iso" }],
    coverage: [{ ...guest, Type: "LXC", "Latest verified backup": "wrong" }] };
  assert.deepEqual(snapshotOverview(sample), [{ guest, support: "Unavailable", count: 0, devices: "scsi0 · shared", verified: "Unknown" }]);
  sample.snapshots.push(guest);
  sample.coverage.push({ ...guest, "Latest verified backup": "today" });
  assert.equal(snapshotOverview(sample)[0].verified, "today");
  assert.equal(snapshotOverview(sample)[0].count, 1);
  const [failed] = snapshotOverview(sample, ["/nodes/a/qemu/112/config", "/nodes/a/qemu/112/snapshot"]);
  assert.equal(failed.count, "Unknown");
  assert.equal(failed.devices, "Unknown");
}

{
  const dated = created => inventory({ ...source, managed: [1], guests: [{ ...source.guests[0], created, registered: 200 }],
    backups: [{ ...withFiles, verification: "ok" }, { ...withFiles, format: "pbs-vm", volid: "store/vm/1/100" }] });
  const prior = dated(101);
  assert.equal(prior.backups[0].Timing, "Predates guest creation");
  assert.equal(prior.backups[0].Recovery, "Check destination");
  assert.equal(prior.backups[1].Timing, undefined);
  assert.equal(prior.coverage[0]["Earlier backups"], 1);
  assert.match(prior.coverage[0]["Latest verified backup"], /Predates guest creation/);
  assert.equal(dated(100).backups[0].Timing, undefined);
  assert.equal(dated(undefined).coverage[0]["Earlier backups"], "Unknown");
  assert.equal(dated(undefined).backups[0].Timing, undefined);
}

import { instanceColumns } from "./instanceColumns.js";
assert.deepEqual(instanceColumns(278, false), ["Name"]);
assert.deepEqual(instanceColumns(348, false), ["Name", "State"]);
assert.deepEqual(instanceColumns(994, false), ["Name", "State", "Host", "CPU", "Memory used", "Tags"]);
assert(!instanceColumns(994, true).includes("Tags"));
assert(instanceColumns(1250, true).includes("Root disk"));
