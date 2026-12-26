export const guestKinds = { VM: "qemu", LXC: "lxc" };
export function consoleLink(item) {
  return "#console/" + [item.ID, guestKinds[item.Type], item.Host, item.Name].map(encodeURIComponent).join("/");
}

export function consoleTarget(hash, instances, managed, protectedIds) {
  const id = hash.split("/")[1];
  const matches = instances.filter(item => String(item.ID) === id);
  const guest = matches[0];
  return matches.length === 1 && consoleLink(guest) === hash && guest.State === "running" && !guest.Lock &&
    managed?.includes(guest.ID) && protectedIds && !protectedIds.includes(guest.ID) ? guest : null;
}

export function actionChoices(item, hasSnapshots) {
  const vmActions = item.Type === "VM" && item.State === "running"
    ? item.Runtime === "paused" ? ["resume"] : item.Runtime === "running" ? ["pause", "reset"] : []
    : [];
  const power = item.Runtime === "paused" ? [] : item.State === "running" ? ["reboot", "shutdown"] :
    item.State === "stopped" ? ["start"] : [];
  const actions = [...power, ...vmActions, "migrate", "snapshot", "backup",
    ...(item.State === "running" ? ["stop"] : []), ...(hasSnapshots ? ["delete-snapshot"] : [])];
  const disabled = a => !!item.Lock || (["pause", "resume"].includes(a) && !!item["HA target"]) ||
    (a === "migrate" && !!item.Migration) || (a === "snapshot" && item.Snapshots === "Unavailable");
  return { power, vmActions, actions, disabled };
}

export function snapshotOverview({ instances, snapshots, volumes, coverage }, errors = []) {
  return instances.map(guest => {
    const { ID, Host, Type } = guest;
    const here = row => row.ID === ID && row.Host === Host;
    const path = "/nodes/" + Host + "/" + guestKinds[Type] + "/" + ID;
    const disks = volumes.filter(v => here(v) && ["Attached", "Bind mount"].includes(v.Role));
    const backup = coverage.find(c => here(c) && c.Type === Type);
    return {
      guest, support: guest.Snapshots || "Unknown",
      count: errors.includes(path + "/snapshot") ? "Unknown" : snapshots.filter(here).length,
      devices: errors.includes(path + "/config") ? "Unknown" :
        disks.map(v => v.Device + " · " + v.Storage).join(", ") || "None listed",
      verified: backup?.["Latest verified backup"] || "Unknown",
    };
  });
}

export const reviewLink = (item, action) => "#instances/" + item.ID + "/review/" + action + "/" +
  [guestKinds[item.Type], item.Host, item.Name].map(encodeURIComponent).join("/");

export const offlineLink = (guest, target) => reviewLink(guest, "offline") + "/" + encodeURIComponent(target);

export function offlineStep(path, item, instances, nodes) {
  if (item.Type !== "VM" || instances.filter(g => g.ID === item.ID).length !== 1) return null;
  const [, , , , , source, , target] = path.split("/");
  if (!target || source === target || ![source, target].includes(item.Host) ||
      ![source, target].every(host => nodes.filter(n => n.Host === host && n.State === "online").length === 1) ||
      path !== offlineLink({ ...item, Host: source }, target)) return null;
  const atTarget = item.Host === target;
  const step = item.State === "stopped" ? (atTarget ? "start" : "migrate") :
    item.State === "running" && item.Runtime !== "paused" ? (atTarget ? "running" : "shutdown") : null;
  return step && !item.Lock ? { source, target, step } : null;
}

export function instanceLink(hash) {
  return hash.replace(/^#containers(?=\/|$)/, "#instances");
}

export const clusterPages = {
  schedules: "Upcoming jobs", quorum: "Cluster status", options: "Datacenter options", hastatus: "HA status", affinity: "HA rules", pools: "Resource pools",
  stores: "Storage configuration", firewall: "Cluster firewall", defaults: "Firewall options",
  macros: "Firewall macros", aliases: "Firewall aliases", ipsets: "IP sets", zones: "SDN zones", vnets: "Virtual networks",
  pci: "PCI mappings", usb: "USB mappings", directories: "Directory mappings", permissions: "Permissions",
  users: "Users", usergroups: "User groups", tokens: "API tokens", roles: "Roles", domains: "Realms",
  targets: "Notification targets", matchers: "Notification matchers",
};
export const sections = {
  Compute: {
    instances: "Instances",
    usage: "Live resource usage",
    nodes: "Hosts",
    migrations: "Migration checks",
    pending: "Pending changes",
    images: "Images",
    templates: "LXC templates",
    types: "Instance types",
  },
  Storage: {
    volumes: "Volumes",
    storage: "Storage pools",
    snapshots: "Snapshots",
    backups: "Backups",
    jobs: "Backup jobs",
    runs: "Backup runs",
    coverage: "Backup coverage",
  },
  Networking: {
    networks: "Networks",
    bridges: "Bridge checks",
    firewallRules: "Firewall rules",
    groups: "Security groups",
    addresses: "IP addresses",
  },
  Operations: {
    ha: "High availability",
    replication: "Replication",
    activity: "Activity log",
  },
  Datacenter: clusterPages,
  Automation: { automation: "Automation jobs", terraform: "Terraform", ansible: "Ansible" },
};
export const labels = {
  home: "Dashboard",
  ...Object.assign({}, ...Object.values(sections)),
};
export const gib = (n) =>
  n == null
    ? "—"
    : (n / 2 ** 30).toLocaleString("en-US", { maximumFractionDigits: 2 }) +
      " GiB";
export const pct = (n) => (n == null ? "—" : (100 * n).toFixed(1) + "%");
export const uptime = seconds => seconds == null ? "—" : Math.floor(seconds / 86400) + "d " + Math.floor(seconds % 86400 / 3600) + "h " + Math.floor(seconds % 3600 / 60) + "m";
export function scheduledStarts(report) {
  const slots = new Map();
  for (const job of report.jobs) {
    for (const time of report.starts[job.schedule]) {
      if (!slots.has(time)) slots.set(time, { time, backup: [], replication: [] });
      slots.get(time)[job.kind].push(job);
    }
  }
  return [...slots.values()].sort((a, b) => a.time - b.time).map(slot => {
    const backup = new Set(slot.backup.flatMap(j => j.guests || []));
    const shared = [...new Set(slot.replication.flatMap(j => j.guests || []).filter(id => backup.has(id)))];
    const both = slot.backup.length > 0 && slot.replication.length > 0;
    const unknown = both && [...slot.backup, ...slot.replication].some(j => j.guests == null);
    return { ...slot, both, shared, unknown };
  });
}

export function pciRows(reports) {
  const classes = { "01": "Storage", "02": "Network", "03": "Display", "04": "Multimedia",
    "05": "Memory", "06": "Bridge", "07": "Communication", "08": "System", "0b": "Processor",
    "0c": "Serial bus", "11": "Signal processing", "12": "Accelerator", ff: "Vendor specific" };
  const pair = (a, b) => a && b ? [a, b].map(x => x.replace(/^0x/, "")).join(":") : "—";
  return reports.flatMap(([Host, rows]) => (rows || []).map(r => ({
    Host, Address: r.id, Class: [classes[r.class?.slice(2, 4)], r.class].filter(Boolean).join(" "),
    Vendor: r.vendor_name, Device: r.device_name, ID: pair(r.vendor, r.device),
    Subsystem: pair(r.subsystem_vendor, r.subsystem_device), Model: r.subsystem_device_name,
    IOMMU: Number.isInteger(r.iommugroup) && r.iommugroup >= 0 ? r.iommugroup : null,
  })));
}

export function hostSummary(r) {
  const cpu = r.cpuinfo || {}, boot = r["boot-info"] || {}, kernel = r["current-kernel"] || {};
  const usage = v => v?.total > 0 && v.used != null
    ? gib(v.used) + " / " + gib(v.total) + " (" + pct(v.used / v.total) + ")" : "—";
  return {
    "CPU usage": pct(r.cpu), "I/O wait": pct(r.wait), "Load (1, 5, 15 min)": r.loadavg?.join(" · "),
    "Memory used": usage(r.memory), "Memory available": gib(r.memory?.available), "Memory free": gib(r.memory?.free),
    "KSM shared": gib(r.ksm?.shared), "Swap used": r.swap?.total === 0 ? "No swap" : usage(r.swap),
    "Root disk used": usage(r.rootfs), "Root disk available": gib(r.rootfs?.avail),
    Processor: cpu.model, Sockets: cpu.sockets, "Physical cores": cpu.cores, "Logical CPUs": cpu.cpus,
    "Frequency (MHz)": cpu.mhz, Architecture: kernel.machine, Kernel: kernel.release || r.kversion,
    Proxmox: r.pveversion, "Boot mode": boot.mode === "efi" ? "UEFI" : boot.mode,
    "Secure Boot": boot.secureboot == null ? "—" : Number(boot.secureboot) ? "Enabled" : "Disabled",
    Uptime: uptime(r.uptime),
  };
}
export const date = (t) => (t ? new Date(t * 1000).toLocaleString() : "—");
// Keep numeric timestamps out of display columns and text filters.
function timed(row, times) {
  return Object.defineProperty(row, "times", { value: times });
}

export function compareTime(a, b, key, descending) {
  if (!Object.hasOwn(a.times || {}, key) && !Object.hasOwn(b.times || {}, key)) return null;
  const x = a.times?.[key], y = b.times?.[key];
  const missing = t => !Number.isFinite(t) || t <= 0;
  if (missing(x) || missing(y)) return Number(missing(x)) - Number(missing(y));
  return descending ? y - x : x - y;
}

export function backupMember(job, guest) {
  return job.members?.find(m => m.vmid === guest.ID && m.type === guestKinds[guest.Type]);
}

export function archiveGroup(item, backups, points) {
  const group = new Map();
  if (!["pbs-ct", "pbs-vm"].includes(item.Format) || item.Recovery === "Inventory unavailable") return group;
  const records = new Map(), times = new Set(), duplicates = new Set();
  for (const b of backups) {
    if (records.has(b.volid)) duplicates.add(b.volid);
    records.set(b.volid, b);
    if (b.vmid !== item.ID || b.format !== item.Format) continue;
    if (times.has(b.ctime)) duplicates.add(b.ctime);
    times.add(b.ctime);
  }
  for (const point of points) {
    if (point.ID !== item.ID || point.Format !== item.Format || point.Storage !== item.Storage) continue;
    const b = records.get(point.Volume);
    if (!b || b.vmid !== item.ID || b.format !== item.Format || b.storage !== item.Storage ||
      duplicates.has(b.volid) || duplicates.has(b.ctime) || !Number.isSafeInteger(b.ctime) || b.ctime <= 0 ||
      b.volid !== [b.storage, b.format.slice(4), b.vmid, b.ctime].join("/")) continue;
    group.set(point.Volume, { point, files: b.files });
  }
  return group;
}

export function compareArchiveFiles(left, right) {
  const parts = new Set([...left, ...right].map(f => f.part));
  return Array.from(parts, part => {
    const a = left.filter(f => f.part === part), b = right.filter(f => f.part === part);
    const different = key => a[0][key] != null && b[0][key] != null && a[0][key] !== b[0][key];
    const result = part === "Other file" || a.length > 1 || b.length > 1 ? "Ambiguous" :
      !a.length ? "Comparison only" : !b.length ? "Selected only" :
      different("size") ? different("mode") ? "Size and encryption changed" : "Size changed" :
      different("mode") ? "Encryption changed" :
      [...a, ...b].some(f => f.size == null || f.mode == null) ? "Unknown" : "Same metadata";
    return { part, left: a, right: b, result };
  });
}

export function archiveReview(item, files, inventory, errors = []) {
  const vm = item.Format === "pbs-vm";
  const parts = files.map(f => f.part);
  const notes = [];
  if (!parts.includes(vm ? "VM configuration" : "Container configuration"))
    notes.push("Guest configuration is not listed.");
  if (!vm && parts.includes("Filesystem payload") && !parts.includes("Filesystem metadata"))
    notes.push("Filesystem payload is listed without its metadata.");
  if (parts.includes("Other file")) notes.push("Some archive components could not be identified.");
  const guests = inventory.instances.filter(g => matchesBackup(g, item));
  const guest = guests[0];
  if (guests.length !== 1 || errors.includes(`/nodes/${guest.Host}/${guestKinds[guest.Type]}/${guest.ID}/config`))
    return [...notes, "No reliable current device list for comparison."];
  const devices = inventory.volumes.filter(v => v.ID === guest.ID && v.Host === guest.Host &&
    ["Attached", "Bind mount"].includes(v.Role)).map(v => v.Device);
  if (!devices.length) return [...notes, "Current device list unavailable."];
  if (vm) {
    const saved = parts.filter(p => /^(?:scsi|sata|virtio|ide|efidisk|tpmstate)\d+$/.test(p));
    const missing = devices.filter(d => !saved.includes(d));
    const extra = saved.filter(d => !devices.includes(d));
    if (missing.length) notes.push("Current devices absent from the archive list · " + missing.join(", "));
    if (extra.length) notes.push("Archived devices absent from current attachments · " + extra.join(", "));
  } else {
    const mounts = devices.filter(d => /^mp\d+$/.test(d));
    if (mounts.length) notes.push("Check these current mounts separately · " + mounts.join(", "));
  }
  return notes;
}

export const backupLabel = b => [b.Created, b.Timing].filter(Boolean).join(" · ");

export function matchesBackup(guest, backup) {
  return backup.ID === guest.ID && backup.Format === ({ LXC: "pbs-ct", VM: "pbs-vm" })[guest.Type];
}

export function usesImage(drive, image) {
  return !!drive.ISO && drive.ISO === image.Volume && drive.Storage === image.Storage &&
    (image.Host === "Shared" || image.Host === drive.Host);
}

export function bootSource(inventory, guest, device) {
  const network = device.startsWith("net");
  const matches = (network ? inventory.bridges : inventory.volumes).filter(row =>
    row.ID === guest.ID && row.Guest === guest.Name && row.Host === guest.Host &&
    (network ? row.Interface : row.Device) === device);
  if (matches.length !== 1) return "Details unavailable";
  const row = matches[0];
  return (network
    ? ["Network", row.Bridge, row.VLAN === "Untagged" ? row.VLAN : "VLAN " + row.VLAN, row.Link]
    : [row.Role === "Attached" ? "Disk" : row.Role, row.ISO || row.Storage, row.Size]
  ).filter(Boolean).join(" · ");
}

export function attachmentBytes(item, devices) {
  if (item.Role !== "Attached" || !item.Volume?.startsWith(item.Storage + ":")) return null;
  const matches = devices.filter(r => r.Device === item.Device || r.Volume === item.Volume);
  const [disk] = matches;
  if (matches.length !== 1 || disk.State !== "Current" || disk.Device !== item.Device ||
      disk.Volume !== item.Volume || disk.size !== item.Size) return null;
  const size = /^(\d+(?:\.\d+)?)([KMGT]?)$/.exec(disk.size);
  const bytes = size && Math.ceil(Number(size[1]) * 1024 ** " KMGT".indexOf(size[2]));
  return Number.isSafeInteger(bytes) && bytes > 0 ? bytes : null;
}

export function diskCapacity(status, content, bytes) {
  if (!status) return "Unavailable";
  if (status.enabled === 0) return "Disabled";
  if (status.active === 0) return "Inactive";
  if (status.active !== 1 || status.enabled !== 1 || !status.content) return "Unknown";
  if (!status.content.split(",").includes(content)) return "Wrong content type";
  if (!Number.isSafeInteger(status.avail) || status.avail < 0 || !bytes) return "Unknown";
  const difference = status.avail - bytes;
  return gib(Math.abs(difference)) + (difference < 0 ? " short" : " remaining");
}

export function poolContents(pool, inventory) {
  const inPool = x => x.Storage === pool.Pool && (pool.Host === "Shared" || pool.Host === x.Host);
  return [
    ...inventory.volumes.filter(inPool).map(x => ({
      Name: x.Guest, ID: x.ID, Device: x.Device, Role: x.Role, Volume: x.Volume, ISO: x.ISO, Size: x.Size, Host: x.Host,
      href: "#volumes/" + encodeURIComponent(x.ID + "|" + x.Device),
    })),
    ...inventory.images.filter(inPool).map(x => ({
      Name: x.Name, Device: x.Format, Role: "Image", Size: x.Size, Host: x.Host,
      href: "#images/" + encodeURIComponent([x.Host, x.Volume, x.Name].join("|")),
    })),
  ];
}

export function activeGuestTasks(guest, tasks, includeHostBackup = false) {
  return tasks.filter(t => {
    if (!t.ref || t.Host !== guest.Host || t.State !== "In progress") return false;
    if (t.Task === "vzdump" && !t.Resource) return includeHostBackup;
    if (String(t.Resource) !== String(guest.ID)) return false;
    return t.Task === "vzdump" || t.Task === "hamigrate" || (guest.Type === "VM" ?
      /^qm(?:igrate|move|start|stop|shutdown|reboot|suspend|resume|reset|snapshot|delsnapshot|clone|restore|rollback|config)$/.test(t.Task) :
      /^(?:move_volume|vz(?:migrate|start|stop|shutdown|reboot|snapshot|delsnapshot|clone|restore|rollback))$/.test(t.Task));
  });
}

export function activityRows(records) {
  return records
    .toSorted((a, b) => b.starttime - a.starttime)
    .map((x) => Object.defineProperties({
      Task: x.type,
      State: x.endtime ? x.status || "Unknown" : !x.status || x.status === "RUNNING" ? "In progress" : x.status,
      Host: x.node,
      Resource: x.id,
      Started: date(x.starttime),
      Ended: date(x.endtime),
      "Duration (s)": Number.isSafeInteger(x.endtime) && Number.isSafeInteger(x.starttime) &&
        x.endtime >= x.starttime ? x.endtime - x.starttime : "—",
    }, { ref: { value: x.ref }, start: { value: x.starttime },
      times: { value: { Started: x.starttime, Ended: x.endtime } } }));
}

export function templateRows(pool, catalog, stored) {
  const rows = new Map();
  function add(name, field, value) {
    if (!rows.has(name)) rows.set(name, { name });
    const row = rows.get(name);
    if (row[field]) row.ambiguous = true;
    row[field] = value;
  }
  for (const entry of catalog || []) add(entry.template, "entry", entry);
  const prefix = pool + ":vztmpl/";
  for (const file of stored || []) {
    if (file.volid.startsWith(prefix)) add(file.volid.slice(prefix.length), "file", file);
  }
  return Array.from(rows.values(), row => ({ ...row,
    status: row.ambiguous ? "Duplicate records" : row.file ?
      (row.entry ? "Stored" : catalog ? "Stored only" : "Catalog unknown") :
      stored ? "Catalog only" : "Storage unknown",
  })).sort((a, b) => Number(!!b.file) - Number(!!a.file) || a.name.localeCompare(b.name));
}

export function inventory(d) {
  const guests = d.guests.filter((x) => !x.template);
  const name = (id) => guests.find((g) => g.vmid == id)?.name || "Guest " + id;
  const compute = (x) => timed({
    Name: x.name,
    ID: x.vmid,
    Type: x.type === "qemu" ? "VM" : "LXC",
    State: x.status,
    ...(x.created && { "Guest created": date(x.created) }),
    ...(x.registered && { "Cluster registration": date(x.registered) }),
    ...(x.access_service && { Access: "Access service" }),
    ...(x.qmp && { Runtime: x.qmp }),
    Host: x.node,
    vCPUs: x.maxcpu,
    ...(x.snapshot_capable != null && { Snapshots: x.snapshot_capable ? "Supported" : "Unavailable" }),
    ...(x.lock && { Lock: x.lock }),
    ...(x.custom_mounts && { Migration: "Review custom mounts in Proxmox" }),
    ...(x.host_cpu && x.status === "running" && { Migration: "Shut down before moving this host CPU guest" }),
    Memory: gib(x.maxmem),
    CPU: pct(x.cpu),
    "Memory used": gib(x.mem),
    "Root disk": gib(x.maxdisk),
    "HA target": x.hastate,
    ...(x.type === "qemu" && x.boot_order?.length > 1 && { "Boot order": x.boot_order.join(" → ") }),
    ...(x.onboot != null && { "Start at boot": x.onboot ? "Enabled" : "Disabled" }),
    Tags: x.tags,
    ...(x.pool && { Pool: x.pool }),
  }, { "Guest created": x.created, "Cluster registration": x.registered });
  const types = {};
  for (const g of guests) {
    const key = g.maxcpu + " vCPU / " + g.maxmem / 2 ** 30 + " GiB";
    types[key] ??= {
      Configuration: key,
      vCPUs: g.maxcpu,
      Memory: gib(g.maxmem),
      Guests: 0,
      Members: [],
    };
    types[key].Guests++;
    types[key].Members.push(g.name);
  }
  const volumes = d.volumes.map((x) => ({
    Guest: name(x.vmid),
    ID: x.vmid,
    Device: x.device,
    Role: x.role || (x.storage === "Bind mount" ? "Bind mount" : "Attached"),
    ...(x.iso && { ISO: x.iso }),
    ...(x.volume && { Volume: x.volume }),
    Storage: x.storage,
    Size: x.size,
    Host: x.node,
  }));
  const nics = d.networks.map((x) => ({
    Guest: name(x.vmid),
    ID: x.vmid,
    Interface: x.interface,
    Device: x.name,
    MAC: x.hwaddr,
    Bridge: x.bridge,
    VLAN: x.tag || "Untagged",
    ...(x.trunks && { Trunks: x.trunks }),
    ...(x.link_down === "1" && { Link: "Disconnected" }),
    IPv4: x.ip,
    IPv6: x.ip6,
    Gateway: x.gw,
    "IPv6 gateway": x.gw6,
    Firewall: x.firewall == null ? "Not set" : x.firewall === "1" ? "Enabled" : x.firewall === "0" ? "Disabled" : "Unknown",
    Host: x.node,
  }));
  const file = (p) => ({
    File: p.split("/").pop(),
    Project: p.split("/")[0],
    Path: p,
  });
  const stored = (x) => timed({
    Name: x.volid.split("/").pop(),
    Format: x.format,
    Storage: x.storage,
    Size: gib(x.size),
    Created: date(x.ctime),
    Host: x.node,
    Volume: x.volid,
    ...(x.content === "iso" && { "Configured drives": volumes.filter(v =>
      usesImage(v, { Volume: x.volid, Host: x.node, Storage: x.storage })).length }),
  }, { Created: x.ctime });
  const instances = guests
    .filter((x) => Object.values(guestKinds).includes(x.type))
    .map(compute);
  const unavailable = d.errors?.includes("PBS backup inventory");
  const seenBackups = new Set(), duplicates = new Set();
  for (const b of d.backups) {
    const key = [b.format, b.vmid, b.ctime].join("/");
    if (seenBackups.has(key)) duplicates.add(key);
    seenBackups.add(key);
  }
  const backups = d.backups
    .toSorted((a, b) => b.ctime - a.ctime)
    .map(x => {
      const guest = instances.find(g => matchesBackup(g, { ID: x.vmid, Format: x.format }));
      const created = guest && guests.find(g => g.vmid === guest.ID && g.type === guestKinds[guest.Type])?.created;
      const expected = [x.storage, x.format?.slice(4), x.vmid, x.ctime].join("/");
      const vm = x.format === "pbs-vm";
      const payload = vm ? /^(?:scsi|sata|virtio|ide)\d+$/ : /^(?:Container filesystem|Filesystem payload)$/;
      const Payload = unavailable || !x.files?.length ? "Unknown" :
        x.files.some(f => payload.test(f.part)) ? (vm ? "Disk image" : "Filesystem") :
        x.files.some(f => f.part === "Other file") ? "Unknown" :
        vm ? "No disk image listed" : "No filesystem listed";
      const invalid = !x.storage || expected !== x.volid || duplicates.has([x.format, x.vmid, x.ctime].join("/")) ||
        !Number.isSafeInteger(x.ctime) || x.ctime < 1;
      const checks = unavailable || invalid || !x.files?.length ? "Unavailable" :
        archiveReview({ ID: x.vmid, Format: x.format }, x.files, { instances, volumes }, d.errors).join(" • ");
      const Recovery = unavailable ? "Inventory unavailable" :
        !guest ? "No matching instance" :
        !d.managed?.includes(guest.ID) || d.protected?.includes(guest.ID) ? "Outside management" :
        invalid ?
          "Invalid backup identity" :
        x.verification === "failed" ? "Verification failed" : guest.Lock ? "Instance locked" : "Check destination";
      return timed({
        Guest: guest?.Name || "Guest " + x.vmid,
        ...(!invalid && created && x.ctime < created && { Timing: "Predates guest creation" }),
        ID: x.vmid,
        Created: date(x.ctime),
        Recovery,
        Payload,
        "Recovery checks": checks || "—",
        Storage: x.storage,
        Size: gib(x.size),
        Format: x.format,
        Verification: x.verification === "ok" ? "Verified" : x.verification === "failed" ? "Failed" :
          x.verification || "No result",
        Protected: x.protected == null ? "Unknown" : x.protected ? "Yes" : "No",
        Volume: x.volid,
      }, { Created: x.ctime });
    });
  const enabled = d.jobs.filter(j => j.enabled);
  const missing = d.errors?.includes("/cluster/backup") || enabled.some(j => !j.members);
  return {
    instances,
    pending: instances,
    usage: instances,
    migrations: instances.flatMap(guest => d.nodes.filter(n => n.node !== guest.Host).map(n => ({
      guest, target: n.node, eligible: d.managed?.includes(guest.ID) && !d.protected?.includes(guest.ID),
    }))),
    nodes: d.nodes.map((x) => ({
      Host: x.node,
      State: x.status,
      Guests: guests.filter((g) => g.node === x.node).length,
      CPU: pct(x.cpu),
      Threads: x.maxcpu,
      Memory: gib(x.maxmem),
      "Memory used": gib(x.mem),
      "Uptime (days)": Number.isFinite(x.uptime) ? Math.floor(x.uptime / 86400) : "—",
    })),
    types: Object.values(types).map((t) => ({
      ...t,
      Members: t.Members.join(", "),
    })),
    templates: d.storage.filter(r => r.content?.split(",").includes("vztmpl"))
      .sort((a, b) => Number(!!b.shared) - Number(!!a.shared) || a.storage.localeCompare(b.storage) || a.node.localeCompare(b.node)),
    images: [
      ...d.images.map(stored),
      ...d.guests
        .filter((x) => x.template)
        .map((x) => ({
          Name: x.name,
          Format: x.type,
          Host: x.node,
          Size: gib(x.maxdisk),
        })),
    ],
    volumes,
    storage: d.storage
      .filter(
        (x, i, a) =>
          !x.shared || a.findIndex((y) => y.storage === x.storage) === i,
      )
      .map((x) => ({
        Pool: x.storage,
        Host: x.shared ? "Shared" : x.node,
        State: x.status,
        Type: x.plugintype,
        Used: gib(x.disk),
        Capacity: gib(x.maxdisk),
        Content: x.content,
      })),
    snapshots: d.snapshots.map((x) => Object.defineProperties({
      Snapshot: x.name,
      Contents: x.memory ? "Disk and memory" : "Disk only",
      Created: date(x.created),
      State: x.state || "available",
      Guest: name(x.vmid),
      ID: x.vmid,
      Host: x.node,
    }, { epoch: { value: x.created }, times: { value: { Created: x.created } } })),
    backups,
    coverage: instances.map(guest => {
      const points = backups.filter(b => matchesBackup(guest, b));
      const earlier = points.filter(b => b.Timing);
      const scheduled = enabled.filter(j => backupMember(j, guest));
      const disks = scheduled.flatMap(j => backupMember(j, guest).disks);
      const verified = points.find(b => b.Verification === "Verified");
      return timed({
        Guest: guest.Name, ID: guest.ID, Type: guest.Type, Host: guest.Host,
        Schedule: missing ? "Unknown" : scheduled.length ? scheduled.map(j => j.schedule || j.id).join(", ") : "No enabled job",
        Included: missing ? "Unknown" : [...new Set(disks.filter(d => d.included).map(d => d.device))].join(", ") || "None",
        Excluded: missing ? "Unknown" : [...new Set(disks.filter(d => !d.included).map(d => d.device))].join(", ") || "None",
        "Earlier backups": unavailable || !guest["Guest created"] ? "Unknown" : earlier.length,
        "Latest backup": unavailable ? "Unavailable" : points[0] ? backupLabel(points[0]) : "None found",
        Verification: unavailable ? "Unavailable" : points[0]?.Verification || "—",
        "Latest verified backup": unavailable ? "Unavailable" : verified ? backupLabel(verified) : "None found",
      }, {
        "Latest backup": unavailable ? null : points[0]?.times.Created,
        "Latest verified backup": unavailable ? null : verified?.times.Created,
      });
    }),
    jobs: d.jobs.map((x) => timed({
      Job: x.id,
      Guests: x.members?.length ?? "Unknown",
      State: x.enabled ? "Enabled" : "Disabled",
      Schedule: x.schedule,
      "Next run": date(x["next-run"]),
      Selection: x.all ? "All guests" : x.pool ? "Pool " + x.pool : x.vmid || "—",
      Excluded: x.exclude,
      Compression: x.compress,
      Retention: Object.entries(x["prune-backups"] || {}).map(([key, count]) => key + "=" + count)
        .join(", ") || "Storage default",
      Storage: x.storage,
      Mode: x.mode,
      Host: x.node || "All",
    }, { "Next run": x["next-run"] })),
    bridges: nics.filter(a => instances.some(g => g.ID === a.ID)),
    networks: nics.map(
      ({ Bridge, VLAN, Guest, Interface, MAC, Firewall, Host, ID }) => ({
        Bridge,
        VLAN,
        Guest,
        Interface,
        MAC,
        Firewall,
        Host,
        ID,
      }),
    ),
    addresses: nics,
    firewallRules: [
      { label: "Datacenter", url: "/cluster/firewall", href: "#firewall" },
      ...d.nodes.map(n => ({ label: "Host " + n.node, url: "/inspect/host/" + encodeURIComponent(n.node) + "/rules",
        href: "#nodes/" + encodeURIComponent(n.node) })),
      ...instances.map(g => ({ label: g.Name + " (" + g.ID + ")", guest: g.ID, url: "/inspect/guest/" + g.ID + "/rules",
        href: "#instances/" + g.ID })),
      ...d.groups.map(g => ({ label: "Group " + g.group, url: "/cluster/groups?name=" + encodeURIComponent(g.group),
        href: "#groups/" + encodeURIComponent(g.group) })),
    ].map((s, order) => ({ ...s, order })),
    groups: d.groups.map((x) => ({ Group: x.group })),
    ha: d.ha.map((x) => ({
      Guest: name(x.sid.split(":")[1]),
      Resource: x.sid,
      Target: x.state,
      Group: x.group,
      "Max restarts": x.max_restart,
      "Max relocations": x.max_relocate,
    })),
    replication: d.replication.map((x) => ({
      Guest: name(x.guest),
      ID: Number(x.guest),
      Job: x.id,
      Target: x.target,
      State: x.disable ? "Disabled" : "Enabled",
      Schedule: x.schedule || "Default",
    })),
    activity: activityRows(d.activity),
    runs: activityRows(d.activity.filter(t => t.type === "vzdump")),
    terraform: d.terraform.map(file),
    ansible: d.ansible.map(file),
  };
}

// PVE 9 encodes view, resource, log, node, storage, SDN, pool, VM, LXC and datacenter tabs.
export function nativeLinks(host, item) {
  const vm = item.Type === "VM";
  const guest = !!item.Type;
  const id = encodeURIComponent(guest ? guestKinds[item.Type] + "/" + item.ID : "node/" + item.Host);
  const tabs = guest ? {
    Console: vm ? "console" : "consolejs",
    [vm ? "Hardware" : "Resources"]: vm ? "hardware" : "resources",
    Options: "options",
    Firewall: "firewall",
    Replication: "replication",
    "Backup & restore": "backup",
    Snapshots: "snapshot",
    Tasks: "tasks",
  } : {
    Shell: "jsconsole", Services: "services", Network: "network", Updates: "apt",
    Disks: "storage", Firewall: "firewall", "System log": "syslog", Tasks: "tasks",
  };
  const cluster = { Cluster: "cluster", "HA rules": "ha-rules", Storage: "storage",
    "Backup jobs": "backup", Replication: "replication", Users: "users" };
  function link(resource, index, label, tab) {
    const values = ["v1", "0", resource, "4", "", "", "", "", "", "", ""];
    values[index] = "=" + tab;
    return { label, href: "https://" + host + ":8006/#" + values.join(":") };

  }
  const links = Object.entries(tabs).map(([label, tab]) =>
    link("=" + id, guest ? (vm ? 8 : 9) : 4, label, tab));
  if (!guest) {
    for (const [label, tab] of Object.entries(cluster)) links.push(link("18", 10, label, tab));
  }
  return links;
}

export function performanceWindow(rows) {
  const data = rows.filter(r => Number.isFinite(r.time)).toSorted((a, b) => a.time - b.time);
  const first = data[0]?.time, last = data.at(-1)?.time;
  return { data, xDomain: first < last ? [new Date(first * 1000), new Date(last * 1000)] : undefined };
}

export function performanceValue(p, key) {
  if (key === "cpu" || key === "iowait") return p[key] == null ? null : p[key] * 100;
  const usage = {
    utilization: [p.used, p.total],
    memory: [p.mem ?? p.memused, p.maxmem ?? p.memtotal],
    diskUsage: [p.disk, p.maxdisk], root: [p.rootused, p.roottotal], swap: [p.swapused, p.swaptotal],
  }[key];
  if (!usage) return p[key]; // Pressure samples already use percent.
  const [used, total] = usage;
  return used != null && total > 0 ? used / total * 100 : null;
}

export function reportedAddresses(guest, interfaces, configured) {
  return interfaces.map(nic => {
    const mac = nic.hwaddr || nic["hardware-address"];
    const matches = configured.filter(n => n.ID === guest.ID && mac && n.MAC?.toLowerCase() === mac.toLowerCase());
    const adapter = matches.length === 1 ? matches[0] : null;
    const ip = nic["ip-address"];
    return {
      Guest: guest.Name, ID: guest.ID, Device: nic.name, MAC: mac,
      IPv4: nic.inet || (ip && !ip.includes(":") ? ip : undefined),
      IPv6: nic.inet6 || (ip?.includes(":") ? ip : undefined),
      Prefix: nic.prefix, Adapter: adapter?.Interface, Bridge: adapter?.Bridge, VLAN: adapter?.VLAN, Host: guest.Host,
    };
  });
}

// Return the original records as a flat view if ancestry cannot be proven.
export function snapshotTree(rows) {
  const children = new Map(rows.map(r => [r.name, []]));
  if (children.size !== rows.length || !children.has("current")) return null;
  const roots = [];
  for (const row of rows) {
    if (!row.name || row.parent === "current") return null;
    if (!row.parent) roots.push(row);
    else if (!children.has(row.parent)) return null;
    else children.get(row.parent).push(row);
  }
  const pending = [...roots];
  let seen = 0;
  while (pending.length) {
    const row = pending.pop();
    seen++;
    pending.push(...children.get(row.name));
  }
  if (seen !== rows.length) return null;
  for (const group of [roots, ...children.values()]) {
    group.sort((a, b) => (a.snaptime ?? Infinity) - (b.snaptime ?? Infinity));
  }
  return { roots, children };
}

export const instanceFields = ["Host", "Type", "State", "Pool", "Tag"];

export function instanceTags(guest) {
  return [...new Set((guest.Tags || "").split(";").filter(Boolean))];
}

function memberships(guest, field) {
  if (field === "Tag") {
    const tags = instanceTags(guest);
    return tags.length ? tags : [""];
  }
  return [guest[field] ?? ""];
}

export function matchesInstance(guest, params) {
  return instanceFields.every(field => !params.has(field) || memberships(guest, field).includes(params.get(field)));
}

export function instanceGroups(rows, field) {
  const groups = new Map();
  for (const guest of rows) {
    for (const value of memberships(guest, field)) {
      if (!groups.has(value)) groups.set(value, {
        value, Name: value || (field === "Tag" ? "Untagged" : "No " + field.toLowerCase() + " reported"), members: [],
      });
      groups.get(value).members.push(guest);
    }
  }
  return [...groups.values()].sort((a, b) => a.Name.localeCompare(b.Name, "en", { numeric: true }));
}

export function resourceTree(inventory, view, query = "") {
  const needle = query.trim().toLowerCase();
  const groups = [];
  if (view === "Storage") {
    for (const p of inventory.storage) {
      const href = "#storage/" + encodeURIComponent(p.Pool + "|" + p.Host);
      groups.push({ id: href, href, label: p.Pool + " · " + p.Host, detail: p.State,
        children: poolContents(p, inventory).map(x => ({
          href: x.href, label: x.ID ? x.ID + " · " + x.Name + " · " + x.Device : x.Name,
          detail: [x.Host, x.Role, x.Size].filter(Boolean).join(" · "), search: x.Volume,
        })) });
    }
    const listed = new Set(groups.flatMap(group => group.children.map(x => x.href)));
    const other = inventory.volumes.map(v => ({
      href: "#volumes/" + encodeURIComponent(v.ID + "|" + v.Device),
      label: v.ID + " · " + v.Guest + " · " + v.Device,
      detail: v.Host + " · " + v.Role, search: v.Volume,
    })).filter(x => !listed.has(x.href));
    if (other.length) groups.push({ id: "#volumes", href: "#volumes", label: "No matching pool", children: other });
  } else {
    const grouped = instanceGroups(inventory.instances, view);
    if (view === "Host") {
      for (const node of inventory.nodes) {
        if (!grouped.some(g => g.value === node.Host)) grouped.push({ value: node.Host, Name: node.Host, members: [] });
      }
    }
    for (const g of grouped) {
      const node = view === "Host" && inventory.nodes.find(n => n.Host === g.value);
      const href = node ? "#nodes/" + encodeURIComponent(node.Host) : "#instances?" + new URLSearchParams({ [view]: g.value });
      groups.push({ id: href, href, label: g.Name, detail: node?.State,
        children: g.members.toSorted((a, b) => a.ID - b.ID).map(x => ({
          href: "#instances/" + x.ID, label: x.ID + " · " + x.Name,
          detail: [x.Type, x.Runtime || x.State, view !== "Host" && x.Host, x.Lock].filter(Boolean).join(" · "),
          search: [x.Tags, x.Pool].join(" "),
        })) });
    }
  }
  const matches = item => [item.label, item.detail, item.search].join(" ").toLowerCase().includes(needle);
  return groups.sort((a, b) => a.label.localeCompare(b.label, "en", { numeric: true })).flatMap(group => {
    const all = matches(group);
    const children = group.children.filter(x => all || matches(x)).map(x => ({ ...x, id: group.id + "/" + x.href }));
    return all || children.length ? [{ ...group, children }] : [];
  });
}

export function hostSequence(guests, shutdown) {
  const local = guests.filter(g => !g.unavailable && !g.ha && (shutdown || g.onboot));
  local.sort((a, b) => (a.order ?? Infinity) - (b.order ?? Infinity) || a.vmid - b.vmid);
  if (shutdown) local.reverse();
  const separate = guests.filter(g => !local.includes(g)).sort((a, b) => a.vmid - b.vmid);
  return [...local, ...separate].map((guest, i) => ({
    ...guest, position: i < local.length ? i + 1 : null,
    reason: guest.ha ? "HA · " + guest.ha : guest.unavailable ? "Unavailable" : !guest.onboot ? "Manual start" : "",
  }));
}

export function haResource(guest) {
  return (guest.Type === "VM" ? "vm:" : "ct:") + guest.ID;
}

export function haOverview(inventory, status, rules) {
  const maintenance = inventory.nodes.map(({ Host }) => {
    const reports = status?.filter(r => r.type === "lrm" && r.id === "lrm:" + Host && r.node === Host);
    const manager = reports?.length === 1 ? reports[0] : null;
    const requested = manager?.["maintenance-requested"], queued = manager?.["maintenance-request-queued"];
    return { host: Host, state: requested === 1 ? "Requested" : queued === 1 ? "Queued" :
      requested === 0 && queued === 0 ? "No request" : "Unverified" };
  });
  const services = new Map();
  for (const row of status || []) {
    if (row.type !== "service") continue;
    if (!/^service:(ct|vm):[0-9]+$/.test(row.id) || services.has(row.id.slice(8)))
      throw Error("Unexpected HA service identity");
    services.set(row.id.slice(8), row);
  }
  const configured = new Map(inventory.ha.map(r => [r.Resource, r]));
  const resources = new Set([...configured.keys(), ...services.keys()]);
  const split = value => (value || "").split(/[\s,;]+/).filter(Boolean);
  const hosts = new Map(inventory.nodes.map(n => [n.Host, n.State]));
  const missing = new Set();
  const placements = rules?.map(rule => {
    const enabled = !Number(rule.disable);
    const nodes = split(rule.nodes).map(entry => {
      const [host, priority] = entry.split(":");
      if (enabled && !hosts.has(host)) missing.add(host);
      return { host, priority, state: hosts.has(host) ? hosts.get(host) || "Unknown" : "Outside inventory" };
    });
    const members = split(rule.resources).map(resource => {
      const guest = inventory.instances.find(g => haResource(g) === resource);
      const live = services.get(resource);
      const outside = enabled && rule.type === "node-affinity" && Number(rule.strict) === 1 &&
        live?.node && nodes.length > 0 && !nodes.some(n => n.host === live.node);
      return { resource, guest, live, outside, configured: configured.has(resource) };
    });
    return { rule, enabled, nodes, members };
  });
  const rows = [...resources].map(resource => {
    const config = configured.get(resource);
    const live = services.get(resource);
    const guest = inventory.instances.find(g => haResource(g) === resource);
    const target = live?.request_state;
    const observed = live?.crm_state;
    const state = !status ? "Unavailable" : !live ? "No service report" : !config ? "Missing configuration" :
      !guest ? "Missing instance" : !target || !observed ? "Unknown" :
      target === "ignored" ? "Ignored" : target !== observed ? "Review" :
      target === "started" || target === "stopped" ? "At target" : "Review";
    const warnings = new Set();
    if (live?.node && guest && guest.Host !== live.node) warnings.add("Host differs from inventory");
    if (target && config?.Target && config.Target !== target) warnings.add("Target differs from inventory");
    if (!rules) warnings.add("Rules unavailable");
    const matches = placements?.filter(p => p.members.some(m => m.resource === resource)).map(placement => {
      const { rule, enabled, members } = placement;
      const nodes = split(rule.nodes);
      if (enabled) {
        for (const { host } of placement.nodes) {
          if (!hosts.has(host)) warnings.add("Host outside inventory: " + host);
        }
        if (members.some(m => m.resource === resource && m.outside))
          warnings.add("Reported host outside strict rule: " + rule.rule);
      }
      return [rule.rule, Number(rule.disable) ? "disabled" : Number(rule.strict) ? "strict" : rule.affinity,
        rule.type === "node-affinity" ? nodes.join(", ") : rule.resources].filter(Boolean).join(" · ");
    });
    return {
      Guest: guest?.Name || resource, Resource: resource, Result: state,
      Host: live?.node, Requested: target, Observed: observed,
      Attention: [...warnings].join(" · "), "Service state": live?.state, "Inventory target": config?.Target, "Inventory host": guest?.Host,
      Failback: live?.failback === 1 ? "Enabled" : live?.failback === 0 ? "Disabled" : "Unknown",
      "Automatic rebalancing": live?.["auto-rebalance"] === 1 ? "Enabled" : live?.["auto-rebalance"] === 0 ? "Disabled" : "Unknown",
      "Max restarts": live?.max_restart ?? config?.["Max restarts"],
      "Max relocations": live?.max_relocate ?? config?.["Max relocations"],
      Group: config?.Group, Rules: matches ? matches.join(" / ") || "None" : "Unavailable",
      Status: live?.status,
    };
  });
  return { rows, placements, maintenance, missing: [...missing] };
}

export function concurrentBackups(attempt, tasks) {
  return tasks.filter(t => t.type === "vzdump" && t.node === attempt.source && t.ref &&
    Number.isFinite(t.starttime) && Number.isFinite(t.endtime) && t.endtime > t.starttime &&
    t.starttime < attempt.start + attempt.duration && t.endtime > attempt.start);
}

export function replicationOverview(inventory, reports, history = []) {
  const live = new Map();
  for (const [host, jobs] of reports) {
    for (const job of jobs) {
      const matches = live.get(job.id) || [];
      matches.push({ ...job, host });
      live.set(job.id, matches);
    }
  }
  const configured = new Map(inventory.replication.map(r => [r.Job, r]));
  const attempts = new Map(history.map(a => [a.key, a]));
  const rows = [...new Set([...configured.keys(), ...live.keys()])].map(Job => {
    const saved = configured.get(Job);
    const matches = live.get(Job) || [];
    const r = matches.length === 1 ? matches[0] : null;
    const ID = saved?.ID ?? Number(r?.guest);
    const guest = inventory.instances.find(g => g.ID === ID);
    const verified = r && saved && guest && r.source === r.host && r.target === saved.Target &&
      r.source === guest.Host && r.vmtype === guestKinds[guest.Type] && Number(r.guest) === ID &&
      Job.split("-")[0] === String(ID);
    const result = !matches.length ? "Unavailable" : !verified ? "Refresh inventory" :
      r.running ? "Running" : r.disabled ? "Disabled" : r.failed ? "Failed" :
      r.last_sync > 0 ? "Last sync succeeded" : "No successful sync";
    if (verified && !r.running && !r.disabled && Number.isInteger(r.last_try) && r.last_try > 0 &&
        Number.isFinite(r.duration) && r.duration > 0 && (r.failed || r.last_sync === r.last_try)) {
      const key = [Job, r.source, r.target, r.last_try].join("/");
      attempts.set(key, { key, job: Job, source: r.source, target: r.target, start: r.last_try,
        duration: r.duration, result: r.failed ? "Failed" : "Succeeded" });
    }
    return timed({
      Guest: verified ? guest.Name : saved?.Guest || Job, Job, Result: result,
      Source: r?.source, Target: r?.target ?? saved?.Target, ID: Number.isInteger(ID) ? ID : null,
      Schedule: r?.schedule || saved?.Schedule || "Default",
      "Last success": r ? date(r.last_sync) : "—", "Last attempt": r ? date(r.last_try) : "—",
      "Next sync": r && !r.disabled ? date(r.next_sync) : "—",
      "Consecutive failures": r?.fail_count ?? "—",
      "Duration (s)": r?.duration == null ? "—" : Number(r.duration.toFixed(2)),
      "Rate limit (MB/s)": r?.rate ?? "—",
      "Inventory state": saved?.State || "Unknown",
    }, { "Last success": r?.last_sync, "Last attempt": r?.last_try, "Next sync": r?.disabled ? null : r?.next_sync });
  });
  return { rows, attempts: [...attempts.values()].sort((a, b) => b.start - a.start).slice(0, 50) };
}

const optionNames = {
  name: "Name", hostname: "Hostname", onboot: "Start at boot", startup: "Start and shutdown order",
  protection: "Protection", template: "Template", tags: "Tags", lock: "Operation lock",
  vcpus: "Enabled vCPUs", cpulimit: "CPU limit", cpuunits: "CPU units", cpu: "Processor type", cores: "Cores", sockets: "Sockets",
  memory: "Memory", balloon: "Balloon target", swap: "Swap", agent: "QEMU guest agent",
  unprivileged: "Unprivileged container", features: "Container features", timezone: "Time zone",
  ostype: "Operating system", boot: "Boot order", nameserver: "DNS servers", searchdomain: "DNS search domain",
};

export function guestOptions(rows) {
  return rows.map(({ key, value, pending, delete: removal }) => {
    function format(v) {
      if (v == null) return "—";
      if (["protection", "template", "onboot", "unprivileged", "tablet", "acpi", "kvm", "ciupgrade"].includes(key)
        && /^[01]$/.test(String(v))) return Number(v) ? "Yes" : "No";
      if (["memory", "balloon", "swap"].includes(key) && /^\d+$/.test(String(v))) return v + " MiB";
      return v;
    }
    return { Option: optionNames[key] || key, Key: key, Current: format(value),
      Pending: Number(removal) ? "Remove" : format(pending) };
  }).sort((a, b) => a.Option.localeCompare(b.Option));
}

export function reconcileMoves(saved, instances, pairs) {
  const selection = [], changed = [];
  for (const route of saved) {
    const matches = instances.filter(g => g.ID === route.ID);
    const guest = matches.length === 1 && matches[0];
    const routes = pairs.filter(p => p.guest.ID === route.ID && p.target === route.target && p.eligible);
    let status;
    if (!guest || guest.Name !== route.Name || guest.Type !== route.Type) status = "Identity unavailable or changed";
    else if (guest.State !== route.State) status = "Power state changed";
    else if (guest.Host === route.target) status = "At destination";
    else if (guest.Host !== route.Host) status = "Source changed";
    else if (routes.length !== 1) status = "Route unavailable";
    else selection.push(route.ID + "/" + route.target);
    if (status) changed.push({ ...route, status });
  }
  return { selection, changed };
}

const safeArgument = v => typeof v === "string" && /^[a-zA-Z0-9][a-zA-Z0-9._-]*$/.test(v);
function guestArguments(g) {
  if (!/^[1-9][0-9]{2,8}$/.test(g.ID) || !Object.hasOwn(guestKinds, g.Type) ||
      !["running", "stopped"].includes(g.State) || ![g.Name, g.Host].every(safeArgument)) return null;
  return [g.ID, guestKinds[g.Type], g.Host, g.Name, g.State];
}

export function snapshotImpact(guest, point, report, backups) {
  if (!guest || !point || report?.id !== guest.ID || report.kind !== guestKinds[guest.Type] ||
      report.name !== guest.Name || report.host !== guest.Host || point.node !== guest.Host || point.vmid !== guest.ID ||
      report.snapshot !== point.name || report.created !== point.created || point.state ||
      !Number.isSafeInteger(point.created) || point.created <= 0) return null;
  const args = guestArguments(guest);
  const matches = backups.filter(b => matchesBackup(guest, b) && report.verified > point.created &&
    b.Verification === "Verified" && b.Volume === [b.Storage, b.Format.slice(4), guest.ID, report.verified].join("/"));
  return {
    command: args && safeArgument(point.name) ? ["console/nash snapshot-impact", ...args.slice(0, 4), point.name, point.created].join(" ") : null,
    archive: matches.length === 1 ? "#backups/" + encodeURIComponent(matches[0].Volume) : null,
  };
}

export function retentionCommand(guest, job) {
  const args = guestArguments(guest);
  return args && safeArgument(job) ? ["console/nash retention", ...args.slice(0, 4), job].join(" ") : null;
}

export function copyCommand(guest, mode, target, time, storage) {
  const args = guestArguments(guest);
  if (!args || !["clone", "restore"].includes(mode) || !safeArgument(target) ||
      (storage !== undefined && !safeArgument(storage)) ||
      (mode === "restore" && (!Number.isSafeInteger(time) || time <= 0))) return null;
  return ["console/nash", storage ? "copy" : "copy-check", mode, ...args.slice(0, 4), target,
    ...(storage ? [storage] : []), ...(mode === "restore" ? ["--time", time] : [])].join(" ");
}

export function bootCommand(guest, devices) {
  const args = guestArguments(guest);
  const prior = guest["Boot order"]?.split(" → ") || [];
  if (!args || guest.Type !== "VM" || devices.length < 2 || devices.length > 128 ||
      devices.length !== prior.length || new Set(devices).size !== devices.length ||
      devices.join(" → ") === guest["Boot order"] || !devices.every(d => prior.includes(d) &&
        /^(ide|scsi|sata|virtio|net|hostpci|usb)[0-9]{1,3}$/.test(d))) return null;
  return ["console/nash edit", ...args.slice(0, 4), "boot_order", devices.join(",")].join(" ");
}

export const deletionLink = (guest, name, created) =>
  reviewLink(guest, "delete-snapshot") + "/" + encodeURIComponent(name) + "/" + created;

export function snapshotMatch(guest, row, inventory) {
  if (!row || row.name === "current" || row.snapstate || !Number.isSafeInteger(row.snaptime) || row.snaptime <= 0) return null;
  const points = inventory.filter(s => s.vmid === guest.ID && s.name === row.name);
  const [point] = points;
  return points.length === 1 && point.node === guest.Host && !point.state && point.created === row.snaptime ? point : null;
}

export function guestCommand(guest, action, snapshot, memory, target, created) {
  if (action === "migrate") return migrationCommand([{ guest, target }]);
  const args = guestArguments(guest);
  if (!args || !["placement", "start", "shutdown", "reboot", "backup", "snapshot", "delete-snapshot", "stop", "pause", "resume", "reset"].includes(action)) return null;
  const parts = ["console/nash guest-check", ...args, action];
  if (action === "snapshot" || action === "delete-snapshot") {
    if (typeof snapshot !== "string" || !/^[a-zA-Z][a-zA-Z0-9_-]{0,39}$/.test(snapshot) ||
        ["current", "pending", "vzdump"].includes(snapshot)) return null;
    parts.push("--snapshot", snapshot);
    if (action === "delete-snapshot" && created != null) {
      if (!Number.isSafeInteger(created) || created <= 0) return null;
      parts.push("--created", created);
    }
  }
  if (memory) {
    if (action !== "snapshot" || guest.Type !== "VM") return null;
    parts.push("--memory");
  }
  return parts.join(" ");
}

export function migrationCommand(routes) {
  const parts = ["console/nash migration-check"];
  for (const { guest, target } of routes) {
    const args = guestArguments(guest);
    if (!args || target === guest.Host || !safeArgument(target)) return null;
    parts.push("--route", ...args, target);
  }
  return parts.join(" ");
}

export function migrationTotals(routes) {
  if (!routes.length || routes.some(r => r.result !== "Passed" || !r.capacity?.length)) return null;
  const totals = new Map();
  for (const { target, capacity, guest } of routes) {
    if (guest.State === "running" && !capacity.some(c => !c.devices && c.resource === "RAM")) return null;
    for (const c of capacity) {
      if (c.shared) continue;
      if (!Number.isFinite(c.required) || c.required < 0 || !Number.isFinite(c.free) || c.free < 0) return null;
      const key = JSON.stringify([target, !!c.devices, c.resource]);
      const row = totals.get(key) || { target, resource: c.devices ? "Storage · " + c.resource : "RAM",
        required: 0, free: c.free, guests: [] };
      row.required += c.required;
      row.free = Math.min(row.free, c.free);
      row.guests.push(guest.ID);
      totals.set(key, row);
    }
  }
  return [...totals.values()].sort((a, b) => a.target.localeCompare(b.target) || a.resource.localeCompare(b.resource));
}

export function clusterMembers({ status, members }) {
  const nodes = status?.filter(r => r.type === "node") || [];
  const same = (a, b) => a.name === b.name && a.nodeid != null && String(a.nodeid) === String(b.nodeid);
  const extra = nodes.filter(n => !members?.some(m => same(n, m)));
  return [...(members || []), ...extra].map(m => {
    const matches = nodes.filter(n => same(n, m));
    const node = matches.length === 1 ? matches[0] : null;
    const links = Object.entries(m).filter(([k]) => /^ring[0-7]_addr$/.test(k))
      .sort().map(([k, v]) => k[4] + " · " + v);
    return { Host: m.name, ID: m.nodeid,
      Status: node?.online === 1 ? "Online" : node?.online === 0 ? "Offline" : "Unknown",
      Address: node?.ip, "Configured votes": m.quorum_votes, Links: links.join(", ") || "—" };
  });
}

const privileges = role => typeof role?.privs === "string" ? new Set(role.privs.split(",").filter(Boolean)) : null;

export function roleRows(roles, assignments) {
  return roles.map(({ roleid, special, privs }) => {
    const direct = assignments?.filter(a => a.roleid === roleid);
    const rights = privileges({ privs });
    return { name: roleid, Type: special === 1 ? "Built-in" : special === 0 ? "Custom" : "Unknown",
      Assignments: direct?.length ?? "Unavailable",
      Paths: direct ? new Set(direct.map(a => a.path)).size : "Unavailable",
      Privileges: rights ? [...rights].sort().join(", ") || "None" : "Unavailable" };
  });
}

export function roleComparison(left, right) {
  const a = privileges(left), b = privileges(right);
  if (!a || !b) return null;
  return [...new Set([...a, ...b])].sort().map(Privilege => ({
    Privilege, Selected: a.has(Privilege) ? "Yes" : "No", Comparison: b.has(Privilege) ? "Yes" : "No",
  }));
}

export function identityRows(view, { rows, assignments, checked }) {
  const type = { users: "user", tokens: "token", usergroups: "group" }[view];
  const expiry = t => t == null ? "Unknown" : Number(t) === 0 ? "Never" :
    date(t) + (Number(t) <= checked ? " (expired)" : "");
  const enabled = flag => flag == null ? "Unknown" : Number(flag) ? "Yes" : "No";
  return rows.map(r => {
    const name = type === "token" ? r.owner + "!" + r.tokenid : type === "user" ? r.userid : r.groupid;
    const direct = assignments?.filter(a => a.type === type && a.ugid === name);
    const fields = type === "token" ? { Owner: r.owner, "Owner enabled": enabled(r.enabled),
      "Owner expiry": expiry(r.ownerExpiry), "Token expiry": expiry(r.expire), "Privilege separation": enabled(r.privsep) } :
      type === "user" ? { Enabled: enabled(r.enable), Expires: expiry(r.expire), Groups: r.groups, "Realm type": r["realm-type"] } :
        { Members: r.users };
    return { name, ...fields, "Direct assignments": direct?.length ?? "Unavailable" };
  });
}

export function serviceStatus(reports, previous = [], time) {
  const rows = [], changes = [], unavailable = [];
  const old = new Map(previous.map(r => [r.Host + "/" + r.Service, r]));
  for (const [Host, services] of reports) {
    if (!services?.length) {
      unavailable.push(Host);
      continue;
    }
    for (const s of services) {
      const Active = s["active-state"] || "unknown", Startup = s["unit-state"] || "unknown";
      const State = s.state || "unknown";
      const Status = Active === "failed" || State === "failed" ? "Failed" :
        Startup === "not-found" ? "Not installed" : Active === "inactive" && Startup === "enabled" ?
          "Enabled but inactive" : State;
      const row = { Host, Service: s.name, Status, State, Active, Startup, Description: s.desc };
      rows.push(row);
      const before = old.get(Host + "/" + s.name);
      for (const field of ["State", "Active", "Startup"]) {
        if (before && before[field] !== row[field])
          changes.push({ Time: time, Host, Service: s.name, Field: field, From: before[field], To: row[field] });
      }
    }
  }
  rows.sort((a, b) => a.Service.localeCompare(b.Service) || a.Host.localeCompare(b.Host));
  return { rows, changes, unavailable };
}

export function hostNetwork(rows, adapters = [], host) {
  const byName = new Map(rows.map(r => [r.iface, r]));
  const origins = new Map(rows.map(r => [r.iface, new Set()]));
  function path(name, seen) {
    origins.get(name)?.add(seen[0] ?? name);
    if (seen.includes(name)) return name + " (cycle)";
    const r = byName.get(name);
    if (!r) return name + " (unlisted)";
    const links = r["vlan-raw-device"] || r.bridge_ports || r.slaves || r.ovs_ports || r.ovs_bonds;
    if (!links || links === "none") return name;
    const children = String(links).split(/[,;\s]+/).filter(Boolean).map(n => path(n, [...seen, name]));
    return name + " → " + (children.length > 1 ? "(" + children.join(", ") + ")" : children[0]);
  }
  const paths = rows.map(r => path(r.iface, []));
  const local = adapters.filter(a => a.Host === host);
  const yes = value => value == null ? "Unknown" : Number(value) === 1 ? "Yes" : "No";
  return rows.map((r, i) => {
    const members = local.filter(a => origins.get(r.iface).has(a.Bridge));
    return {
      name: r.iface, Guests: new Set(members.map(a => a.ID)).size, Adapters: members.length, members,
      Type: r.type, Active: yes(r.active), Autostart: yes(r.autostart),
      Path: paths[i], VLAN: r["vlan-id"] ?? r.tag ?? r.bridge_vids, MTU: r.mtu,
      Addresses: [r.cidr, r.cidr6].filter(Boolean).join(", ") || "—",
    };
  });
}

export function bridgeCheck(adapter, interfaces) {
  const warn = text => ({ type: "warning", text });
  if (!Array.isArray(interfaces) || !interfaces.length || interfaces.some(x => !x?.iface))
    return warn("Report unavailable");
  if (!adapter.Bridge) return warn("No configured bridge");
  const matches = interfaces.filter(x => x.iface === adapter.Bridge);
  if (!matches.length) return warn("Bridge not listed");
  if (matches.length !== 1 || matches[0].type !== "bridge") return warn("Verify bridge type");
  const bridge = matches[0];
  const ports = bridge.bridge_ports;
  if (bridge.active !== 1) return warn(bridge.active === 0 ? "Inactive" : "Activity unknown");
  if (adapter.Link === "Disconnected") return warn("Adapter disconnected");
  const tag = adapter.VLAN;
  const tags = tag === "Untagged" ? [] : [tag];
  if (adapter.Trunks) tags.push(...adapter.Trunks.split(";"));
  if (tags.length) {
    if (bridge.bridge_vlan_aware !== 1) return warn("Verify VLAN awareness");
    const entries = String(bridge.bridge_vids || "").trim().split(/[ ,]+/);
    if (entries.some(v => !/^\d{1,4}(-\d{1,4})?$/.test(v))) return warn("VLAN range unknown");
    const ranges = entries.map(v => v.split("-").map(Number));
    const valid = n => Number.isInteger(n) && n >= 1 && n <= 4094;
    if (ranges.some(r => !r.every(valid) || r[0] > r.at(-1))) return warn("VLAN range unknown");
    for (const id of tags) {
      if (!/^\d{1,4}$/.test(id) || !valid(Number(id))) return warn("Invalid VLAN");
      if (!ranges.some(r => r[0] <= Number(id) && Number(id) <= r.at(-1)))
        return warn("VLAN outside " + bridge.bridge_vids + " · " + id);
    }
  }
  if (!ports || ports === "none") return warn("No bridge port reported");
  if (adapter.Trunks) return warn("Configured VLANs match · Verify upstream trunk");
  return { type: "success", text: "Active · " + ports + (tag === "Untagged" ? " · Untagged" : " · VLANs " + bridge.bridge_vids) };
}

function sameGuest(g, r) {
  return r?.vmid === g.ID && r.type === guestKinds[g.Type] && r.node === g.Host && r.name === g.Name && !r.template;
}

export function runtimeSample(guest, sample, previous) {
  if (!sameGuest(guest, sample) || !sample.status || !Number.isSafeInteger(sample.time)) throw Error("Guest changed");
  const prior = previous?.current;
  const continuous = sameGuest(guest, prior) && sample.status === "running" && prior.status === sample.status &&
    sample.qmpstatus === prior.qmpstatus && sample.time > prior.time && sample.time - prior.time <= 30 &&
    Number.isFinite(prior.uptime) && sample.uptime > prior.uptime && sample.uptime - prior.uptime <= 30;
  const [rates] = guestUsage([guest], [sample], continuous ? [prior] : []);
  const point = { ...sample, swapused: sample.swap, swaptotal: sample.maxswap };
  for (const key of ["netin", "netout", "diskread", "diskwrite"]) point[key] = rates[key];
  const history = continuous ? previous.history.filter(p => sample.time - p.time <= 300) : [];
  if (sample.status === "running") history.push(point);
  return { current: sample, history };
}

export function runtimeSummary(r) {
  const vm = r.type === "qemu";
  const info = r.ballooninfo;
  const usage = (used, total) => used != null && total > 0 ?
    gib(used) + " / " + gib(total) + " (" + pct(used / total) + ")" : "—";
  const summary = { State: r.status, ...(vm && { "QEMU state": r.qmpstatus }), Uptime: uptime(r.uptime),
    vCPUs: r.cpus, "Memory capacity": gib(r.maxmem), "Root disk capacity": gib(r.maxdisk) };
  if (r.status !== "running") return summary;
  const pressure = v => v == null ? "—" : v.toFixed(2) + "%";
  const pair = key => pressure(r[key + "some"]) + " / " + pressure(r[key + "full"]);
  return { ...summary, CPU: pct(r.cpu), "Memory used": usage(r.mem, r.maxmem),
    ...(vm ? {
      "Memory source": info?.total_mem != null && info.free_mem != null ? "Guest balloon driver" :
        r.memhost != null && r.mem === r.memhost ? "Host accounting" : "Unknown",
      "Host memory used": gib(r.memhost), "Balloon allocation": gib(r.balloon), "Balloon minimum": gib(r.balloon_min),
      "Guest total memory": gib(info?.total_mem), "Guest free memory": gib(info?.free_mem),
      "Balloon last update": date(info?.last_update),
      "Major page faults": info?.major_page_faults, "Minor page faults": info?.minor_page_faults,
      "Swapped in": gib(info?.mem_swapped_in), "Swapped out": gib(info?.mem_swapped_out),
      Machine: r["running-machine"], QEMU: r["running-qemu"],
    } : { "Swap used": r.maxswap === 0 ? "No swap" : usage(r.swap, r.maxswap),
          "Root disk used": usage(r.disk, r.maxdisk) }),
    "CPU pressure (some / full)": pair("pressurecpu"), "Memory pressure (some / full)": pair("pressurememory"),
    "I/O pressure (some / full)": pair("pressureio"), "Network received": gib(r.netin), "Network sent": gib(r.netout),
    "Disk read": gib(r.diskread), "Disk written": gib(r.diskwrite) };
}

export function guestIO(guest, now, before) {
  const same = r => sameGuest(guest, r);
  if (!same(now)) throw Error("Guest changed");
  const valid = n => Number.isSafeInteger(n) && n >= 0;
  const seconds = same(before) && valid(before.uptime) && valid(now.uptime) ? now.uptime - before.uptime : 0;
  function measure(row, prior, prefix, bytes) {
    const delta = key => seconds > 0 && seconds <= 30 && valid(row[key]) && valid(prior?.[key]) &&
      row[key] >= prior[key] ? row[key] - prior[key] : null;
    const operations = delta(prefix + "_operations");
    const time = delta(prefix + "_total_time_ns");
    const change = delta(bytes);
    return {
      total: row[bytes], rate: change == null ? null : change / seconds,
      iops: operations == null ? null : operations / seconds,
      latency: operations && time != null ? time / operations / 1e6 : null,
      failed: row["failed_" + prefix + "_operations"],
    };
  }
  function rows(group, directions) {
    return [["Guest total", now, before], ...Object.entries(now[group]).map(([key, row]) =>
      [key, row, before?.[group]?.[key]])].flatMap(([device, row, prior]) =>
      directions.map(([direction, prefix, bytes, total]) => ({
        device, direction, ...measure(row, prior, prefix, row === now ? total : bytes),
      })));
  }
  return {
    disks: rows("disks", [["Read", "rd", "rd_bytes", "diskread"], ["Write", "wr", "wr_bytes", "diskwrite"]]),
    adapters: rows("adapters", [["Receive", "rx", "netin", "netin"], ["Send", "tx", "netout", "netout"]]),
  };
}

export function guestUsage(instances, sample, previous = []) {
  const valid = n => Number.isFinite(n) && n >= 0;
  return instances.map(g => {
    const base = { name: g.Name, id: g.ID, host: g.Host, type: g.Type };
    const matches = sample.filter(r => sameGuest(g, r));
    if (matches.length !== 1 || !matches[0].status) return { ...base, state: "Unavailable" };
    const r = matches[0];
    const row = { ...base, state: r.status };
    if (r.status !== "running") return row;
    const prior = previous.filter(p => sameGuest(g, p));
    const p = prior.length === 1 && prior[0].status === "running" ? prior[0] : null;
    const seconds = valid(r.uptime) && valid(p?.uptime) ? r.uptime - p.uptime : 0;
    for (const key of ["netin", "netout", "diskread", "diskwrite"]) {
      if (seconds > 0 && seconds <= 30 && valid(r[key]) && valid(p[key]) && r[key] >= p[key])
        row[key] = (r[key] - p[key]) / seconds;
    }
    if (valid(r.cpu)) row.cpu = r.cpu;
    if (valid(r.mem)) row.mem = r.mem;
    if (valid(r.mem) && r.maxmem > 0) row.memory = r.mem / r.maxmem;
    if (g.Type === "LXC" && valid(r.disk) && r.maxdisk > 0) row.disk = r.disk / r.maxdisk;
    return row;
  });
}

export function firewallRows(scopes) {
  return scopes.flatMap(s => (s.rules || []).toSorted((a, b) => a.pos - b.pos).map(r => ({
    Scope: s.label, Position: r.pos, State: r.enable === 1 ? "Enabled" : r.enable === 0 ? "Disabled" : "Not set",
    Direction: r.type, Action: r.action, Interface: r.iface, Source: r.source, Destination: r.dest,
    Protocol: r.proto, "Source port": r.sport, "Destination port": r.dport, Macro: r.macro,
    "IP version": r.ipversion, "ICMP type": r["icmp-type"], Log: r.log,
  })));
}

export function firewallPort(row, field, port) {
  if (row.Direction === "group" || row.Macro) return "Inspect reference";
  if (["icmp", "icmpv6", "ipv6-icmp", "1", "58"].includes(String(row.Protocol))) return null;
  const value = row[field];
  if (value == null || value === "") return "No port specified";
  let unknown = false;
  for (const part of String(value).split(",")) {
    const range = /^(\d+)(?::(\d+))?$/.exec(part);
    if (!range) { unknown = true; continue; }
    const low = Number(range[1]), high = Number(range[2] ?? range[1]);
    if (high < low || high > 65535) { unknown = true; continue; }
    if (low <= port && port <= high) return "Explicit match";
  }
  return unknown ? "Check manually" : null;
}

export function ruleReferences(value, target) {
  const tokens = new Set(String(value).split(",").map(t => t.trim()));
  const results = [];
  for (const token of tokens) {
    const match = /^(\+)?(?:(dc|guest)\/)?([A-Za-z][A-Za-z0-9_-]{1,63})$/.exec(token);
    if (!match) continue;
    const [, plus, scope, name] = match;
    const path = plus ? "/ipsets?name=" + encodeURIComponent(name) : "/aliases";
    const lookups = [];
    if (scope !== "dc" && target.guest) lookups.push({ label: "Guest", url: "/inspect/guest/" + target.guest + path });
    if (scope !== "guest") lookups.push({ label: "Datacenter", url: "/cluster" + path });
    if (lookups.length) results.push({ token, owner: target.label, name, set: !!plus, lookups });
  }
  return results;
}

export function storeReports(stores, reports) {
  const split = value => (value || "").split(/[\s,]+/).filter(Boolean).sort();
  const hosts = new Map(reports);
  const names = new Set([...stores.map(s => s.storage), ...reports.flatMap(([, rows]) => rows?.map(s => s.storage) || [])]);
  return [...names].sort().flatMap(Pool => {
    const definitions = stores.filter(s => s.storage === Pool);
    const config = definitions.length === 1 ? definitions[0] : null;
    const nodes = split(config?.nodes);
    return [...new Set([...hosts.keys(), ...nodes])].map(Host => {
      const rows = hosts.get(Host)?.filter(s => s.storage === Pool);
      const live = rows?.length === 1 ? rows[0] : null;
      const expected = !config ? "Unknown" : nodes.length && !nodes.includes(Host) ? "Outside scope" :
        config.disable === 1 ? "Disabled" : "Enabled";
      const state = !hosts.has(Host) ? "Unknown host" : !rows ? "Unavailable" : rows.length > 1 ? "Ambiguous" :
        !live ? "Not listed" : live.enabled === 0 && live.active !== 1 ? "Disabled" :
        live.enabled !== 1 ? "Unknown" : live.active === 1 ? "Active" : live.active === 0 ? "Inactive" : "Unknown";
      const differences = [];
      if (!config) differences.push("Check definition");
      if (expected === "Enabled" ? state !== "Active" : !["Disabled", "Not listed"].includes(state))
        differences.push(state === "Active" ? "Unexpectedly active" : state);
      if (live && config) {
        if (config.type !== live.type) differences.push("Type differs");
        if (config.shared != null && config.shared !== live.shared) differences.push("Sharing differs");
        if (split(config.content).join() !== split(live.content).join()) differences.push("Content differs");
      }
      const capacity = state === "Active" && live.total > 0;
      return { Pool, Host, Expected: expected, Reported: state, Review: differences.join(" · "),
        Type: live?.type ?? config?.type, Content: live?.content ?? config?.content,
        Sharing: live?.shared === 1 ? "Shared" : live?.shared === 0 ? "Local" : "Unknown",
        Free: capacity ? gib(live.avail) : "—", Used: capacity ? gib(live.used) : "—", Capacity: capacity ? gib(live.total) : "—" };
    });
  });
}

export function componentRows(item, report, volumes) {
  if (report?.host !== item.Host || report.id !== item.ID || report.kind !== guestKinds[item.Type] ||
    report.name !== item.Name || !Array.isArray(report.components) || !Array.isArray(report.disks)) return null;
  const settings = report.components.map(r => ({ key: r.Setting, value: r.Current, pending: r.Pending, delete: r.Change === "Remove" }));
  const disk = hardwareEdit(item, "disk", report.disks, null, volumes).disk;
  const devices = guestOptions(settings);
  for (const row of devices) {
    const key = row.Key;
    if (row.Pending !== "—" || report.locked || item.Lock) continue;
    if (["cores", "memory"].includes(key) && !hardwareEdit(item, key, settings, null).error) row.edit = "hardware";
    if (disk?.Device === key) {
      row.edit = "disk";
      row.volume = disk.Volume;
    }
    if (key === "boot" && item["Boot order"] && row.Current === "order=" + item["Boot order"].split(" → ").join(";")) row.edit = "order";
    if (key === "onboot" && item["Start at boot"] === ({ Yes: "Enabled", No: "Disabled" })[row.Current]) row.edit = "boot";
    if (key === "tags" && row.Current === item.Tags) row.edit = "tags";
  }
  return devices;
}

export function hardwareEdit(guest, field, rows, input, volumes) {
  const vm = guest.Type === "VM";
  const pending = { error: "Resolve pending hardware changes in Proxmox first." };
  let current, context, unit, max, disk, multiplier = 1;
  if (field === "disk") {
    const disks = rows.filter(r => vm ? /^(scsi|sata|virtio|ide)\d+$/.test(r.Device) : r.Device === "rootfs");
    if (disks.some(r => r.State !== "Current")) return pending;
    const attached = disks.filter(r => r.media !== "cdrom");
    if (attached.length !== 1) return { error: "Disk growth requires one eligible disk." };
    disk = attached[0];
    if (!disk.Volume || volumes.filter(v => v.ID === guest.ID && v.Guest === guest.Name && v.Host === guest.Host &&
        v.Device === disk.Device && v.Role === "Attached" && v.Volume === disk.Volume).length !== 1)
      return { error: "Cannot match this disk to inventory. Refresh and check the device." };
    if (String(disk.backup) === "0") return { error: "This disk is excluded from PBS backups." };
    const size = /^(\d+)([GT])$/.exec(disk.size);
    current = size && Number(size[1]) * (size[2] === "T" ? 1024 : 1);
    context = [disk.Device, disk.Storage].join(" · ");
    unit = "GiB";
    max = 16384;
  } else {
    const options = Object.fromEntries(rows.map(r => [r.key, r.value]));
    if (options[vm ? "name" : "hostname"] !== guest.Name) return { error: "Guest identity changed. Refresh inventory." };
    const cpu = field === "cores";
    const keys = cpu ? ["cores", "sockets", "cpulimit", "vcpus"] : ["memory", "balloon", "swap"];
    if (rows.some(r => keys.includes(r.key) && (r.pending != null || Number(r.delete)))) return pending;
    current = options[field];
    const details = [];
    if (cpu) {
      if (vm) {
        multiplier = Number(options.sockets ?? 1);
        if (!Number.isSafeInteger(multiplier) || multiplier < 1) return { error: "Cannot verify socket count." };
        details.push("Sockets · " + multiplier);
      }
      unit = vm ? "cores per socket" : "cores";
      max = 64;
    } else {
      unit = "MiB";
      max = 524288;
    }
    for (const row of guestOptions(rows.filter(r => keys.includes(r.key) && ![field, "sockets"].includes(r.key))))
      details.push(row.Option + " · " + row.Current);
    context = details.join(" · ");
  }
  if (!/^[1-9]\d*$/.test(current)) return { error: "Cannot verify the current hardware value." };
  current = Number(current);
  const value = Number(input);
  const valid = /^\d+$/.test(input) && value > 0 && value <= max && value !== current &&
    (field !== "disk" || value > current) && (field !== "memory" || value % 128 === 0);
  const total = field === "cores" && vm ? " · " + current * multiplier +
    (valid ? " → " + value * multiplier : "") + " total vCPUs" : "";
  const growth = valid && field === "disk" ? " (+" + (value - current) + " GiB)" : "";
  const args = guestArguments(guest);
  return { current, valid, context, disk, summary: current + (valid ? " → " + value : "") + " " + unit + total + growth,
    command: args && valid ? ["console/nash edit", ...args.slice(0, 4), field, value].join(" ") : null };
}

export function notificationMatch({ op, args, values, value }, event) {
  if (op === "constant") return [value, value ? "Always" : "Never"];
  if (values) return [event[op] ? values.includes(event[op]) : null, op + " in (" + values.join(", ") + ")"];
  if (!args) return [null, op + " (not evaluated)"];
  const parts = args.map(a => notificationMatch(a, event));
  const yes = parts.filter(([v]) => v).length, unknown = parts.some(([v]) => v === null);
  const text = op + " (" + parts.map(([, label]) => label).join(", ") + ")";
  if (op === "not") return [unknown ? null : !yes, text];
  if (op === "any-of") return [yes ? true : unknown ? null : false, text];
  if (op === "all-of") return [parts.some(([v]) => v === false) ? false : unknown ? null : true, text];
  return [yes > 1 ? false : unknown ? null : yes === 1, text];
}

export function notificationRows({ targets, matchers }, event, byTarget) {
  const rows = [];
  function enabled(row) {
    if (!row) return "—";
    if ([1, true, "1"].includes(row.disable)) return "No";
    return [0, false, "0", undefined].includes(row.disable) ? "Yes" : "Unknown";
  }
  function add(m, t, name) {
    const [match, Conditions] = m ? notificationMatch(m.rule, event) : [null, "—"];
    const Target = name || "None", Matcher = m?.name || "None";
    const Preview = !m ? "Unreferenced" : !t ? "Target unavailable" :
      enabled(m) === "No" ? "Matcher disabled" :
      enabled(t) === "No" ? "Target disabled" :
      match === null || [m, t].some(r => enabled(r) === "Unknown") ? "Undetermined" :
      match ? "Would route" : "No match";
    rows.push({ ...byTarget ? { Target, Matcher } : { Matcher, Target }, Preview, Conditions,
      Type: t?.type, Origin: t?.origin, "Target enabled": enabled(t), "Matcher enabled": enabled(m) });
  }
  for (const m of matchers) {
    for (const name of m.target?.length ? m.target : [null]) add(m, targets.find(t => t.name === name), name);
  }
  if (byTarget) {
    for (const t of targets) if (!matchers.some(m => m.target?.includes(t.name))) add(null, t, t.name);
    rows.sort((a, b) => a.Target.localeCompare(b.Target));
  }
  return rows;
}

export function sequenceCheck(row, host, shutdown, report) {
  const action = shutdown ? "shutdown" : "start";
  const guest = { ID: row.vmid, Type: row.type === "lxc" ? "LXC" : row.type === "qemu" ? "VM" : "",
    Host: host, Name: row.name, State: row.status };
  if (!row.position || !row.managed || !guest.Type || !guest.Name ||
      guest.State !== (shutdown ? "running" : "stopped")) return null;
  const command = guestCommand(guest, action);
  if (!report) return { command };
  const spec = report.spec;
  if (!spec || spec.id !== guest.ID || spec.kind !== row.type || spec.host !== host || spec.name !== guest.Name ||
      spec.state !== guest.State || spec.action !== action || !["Passed", "Blocked"].includes(report.result) ||
      !Array.isArray(report.notes) || !report.notes.every(n => typeof n === "string")) {
    return { result: "Unavailable", notes: ["Refresh to check identity and placement."] };
  }
  return { command, result: report.result, notes: report.notes,
    href: report.result === "Passed" ? reviewLink(guest, action) : null };
}

export function processorRows({ hosts, settings, host }) {
  const configured = settings.find(r => r.key === "cpu")?.value?.split(",")[0].replace(/^cputype=/, "");
  const fields = (label, names, describe) => names.map(name => ({
    [label]: name, ...Object.fromEntries(hosts.map(h => [h.host, describe(h, name)])),
  }));
  const names = [...new Set(hosts.flatMap(h => h.models?.map(m => m.name) || []))].sort();
  const flags = [...new Set(hosts.flatMap(h => h.flags || []))].sort();
  return {
    configured,
    hardware: hosts.map(h => ({
      Host: h.host, Placement: h.host === host ? "Current" : "Other", Processor: h.model || "Unavailable",
      Sockets: h.sockets, "Physical cores": h.cores, "Logical CPUs": h.cpus,
      Memory: gib(h.memory?.total), Available: gib(h.memory?.available), Flags: h.flags?.length,
    })),
    models: fields("CPU model", names, (h, name) => {
      if (!h.models) return "Unavailable";
      const models = h.models.filter(m => m.name === name);
      if (models.length !== 1) return models.length ? "Ambiguous" : "Not listed";
      const m = models[0];
      return [m.vendor, m.custom ? "Custom" : "Built-in", m.abstract ? "Abstract" : ""].filter(Boolean).join(" · ");
    }).map(r => ({ ...r, Guest: r["CPU model"] === configured ? "Configured" : "—" })),
    flags: fields("CPU flag", flags, (h, name) => !h.flags ? "Unavailable" : h.flags.includes(name) ? "Reported" : "Not listed"),
    differences: flags.filter(name => hosts.some(h => h.flags && !h.flags.includes(name))),
  };
}

const diskLabels = {
  Device: "Device", Storage: "Storage", Volume: "Volume", size: "Size", media: "Media",
  backup: "Backup", replicate: "Replication", ro: "Read only", shared: "Shared", acl: "ACLs",
  quota: "Quota", cache: "Cache mode", discard: "Discard", ssd: "SSD emulation",
  iothread: "I/O thread", aio: "Async I/O", queues: "Queues", detect_zeroes: "Detect zero writes",
  rerror: "Read error action", werror: "Write error action", scsiblock: "SCSI block passthrough",
  snapshot: "QEMU snapshot mode", efitype: "EFI type", "pre-enrolled-keys": "Pre-enrolled keys",
};
for (const [suffix, direction] of [["", "Combined"], ["_rd", "Read"], ["_wr", "Write"]]) {
  diskLabels["mbps" + suffix] = direction + " limit (MB/s)";
  diskLabels["mbps" + suffix + "_max"] = direction + " burst (MB/s)";
  diskLabels["bps" + suffix] = direction + " limit (bytes/s)";
  diskLabels["iops" + suffix] = direction + " limit (IOPS)";
  diskLabels["iops" + suffix + "_max"] = direction + " burst (IOPS)";
  for (const unit of ["bps", "iops"]) {
    const label = direction + (unit === "bps" ? " bandwidth" : " IOPS") + " burst duration (s)";
    diskLabels[unit + suffix + "_max_length"] = label;
    if (suffix) diskLabels[unit + suffix + "_length"] = label + " · legacy";
  }
}

export function diskFields(a, b) {
  const flags = ["backup", "replicate", "ro", "shared", "acl", "quota", "ssd", "iothread",
    "detect_zeroes", "scsiblock", "snapshot", "pre-enrolled-keys"];
  const display = (key, value) => flags.includes(key) && ["0", "1"].includes(value) ?
    (value === "1" ? "Enabled" : "Disabled") : value ?? "—";
  return Object.entries(diskLabels).filter(([k]) => a[k] != null || b?.[k] != null)
    .map(([k, label]) => ({ label, left: display(k, a[k]), right: display(k, b?.[k]), changed: !!b && a[k] !== b[k] }));
}

const adapterLabels = {
  name: "Guest interface", type: "Model", hwaddr: "MAC", bridge: "Bridge", tag: "VLAN tag", trunks: "Trunks",
  ip: "IPv4", ip6: "IPv6", gw: "IPv4 gateway", gw6: "IPv6 gateway", firewall: "Firewall",
  mtu: "MTU", queues: "Queues", rate: "Rate limit (MB/s)", link_down: "Disconnected", "host-managed": "Host managed",
};

export function adapterSettings(guest, rows) {
  const adapters = [], fields = [];
  const show = (key, value) => ["link_down", "firewall", "host-managed"].includes(key) && /^[01]$/.test(value) ?
    (Number(value) ? "Yes" : "No") : value ?? "—";
  for (const setting of new Set(rows.map(r => r.Setting))) {
    const group = rows.filter(r => r.Setting === setting);
    const current = group.find(r => r.State === "Current");
    const pending = group.find(r => r.State === "Pending");
    const remove = group.some(r => r.State === "Pending removal");
    for (const r of group) {
      if (!/^net\d+$/.test(setting) || r.State === "Pending removal") continue;
      adapters.push({ ID: guest.ID, Guest: guest.Name, Host: guest.Host, Interface: setting, State: r.State,
        MAC: r.hwaddr, Bridge: r.bridge, VLAN: r.tag || "Untagged", Trunks: r.trunks,
        Link: r.link_down === "1" ? "Disconnected" : undefined });
    }
    fields.push({ setting, label: "Configuration", current: current ? "Present" : "—",
      pending: remove ? "Remove" : pending ? current ? "Replace" : "Add" : "—", changed: !!pending || remove });
    for (const [key, label] of Object.entries(adapterLabels)) {
      if (current?.[key] == null && pending?.[key] == null) continue;
      fields.push({ setting, label, current: show(key, current?.[key]),
        pending: remove ? "Remove" : pending && pending[key] == null ? "Omitted" : show(key, pending?.[key]),
        changed: remove || (!!pending && current?.[key] !== pending[key]) });
    }
  }
  return { adapters, fields };
}

export function firewallAdapters(scope, report, sets) {
  const devices = report?.filter(r => /^net\d+$/.test(r.Scope)) || [];
  const names = new Set(devices.map(r => r.Scope));
  for (const r of scope.rules || []) if (r.iface) names.add(r.iface);
  for (const s of sets || []) if (/^ipfilter-net\d+$/.test(s.name)) names.add(s.name.slice(9));
  const flag = name => report?.find(r => r.Scope === name)?.Firewall || "Unavailable";
  return [...names].map(name => {
    const rows = devices.filter(d => d.Scope === name);
    const current = rows.filter(d => d.State === "Current");
    const pending = rows.filter(d => d.State !== "Current");
    const rules = scope.rules?.filter(r => !r.iface || r.iface === name);
    const set = "ipfilter-" + name;
    return { scope, name, rules, datacenter: flag("Datacenter"), guest: flag("Guest"),
      current: !report ? "Unavailable" : !current.length ? "Not listed" :
        current.length === 1 ? current[0].Firewall : "Ambiguous",
      pending: !report ? "Unavailable" : !pending.length ? "—" : pending.length > 1 ? "Ambiguous" :
        pending[0].State === "Pending removal" ? "Remove" : pending[0].Firewall,
      exact: rules?.filter(r => r.iface === name).length, unscoped: rules?.filter(r => !r.iface).length,
      set: !sets ? undefined : sets.some(s => s.name === set) ? set : null };
  });
}
