export const guestKinds = { VM: "qemu", LXC: "lxc" };
export function instanceLink(hash) {
  return hash.replace(/^#containers(?=\/|$)/, "#instances");
}

export const sections = {
  Compute: {
    instances: "Instances",
    nodes: "Hosts",
    images: "Images",
    types: "Instance types",
  },
  Storage: {
    volumes: "Volumes",
    storage: "Storage pools",
    snapshots: "Snapshots",
    backups: "Backups",
    jobs: "Backup jobs",
  },
  Networking: {
    networks: "Networks",
    groups: "Security groups",
    addresses: "IP addresses",
  },
  Operations: {
    ha: "High availability",
    replication: "Replication",
    activity: "Activity log",
  },
  Automation: { terraform: "Terraform", ansible: "Ansible" },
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
export const date = (t) => (t ? new Date(t * 1000).toLocaleString() : "—");
export function inventory(d) {
  const guests = d.guests.filter((x) => !x.template);
  const name = (id) => guests.find((g) => g.vmid == id)?.name || "Guest " + id;
  const compute = (x) => ({
    Name: x.name,
    ID: x.vmid,
    Type: x.type === "qemu" ? "VM" : "LXC",
    State: x.status,
    Host: x.node,
    vCPUs: x.maxcpu,
    Memory: gib(x.maxmem),
    CPU: pct(x.cpu),
    "Memory used": gib(x.mem),
    "Root disk": gib(x.maxdisk),
    "HA target": x.hastate,
    Tags: x.tags,
  });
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
    Storage: x.storage,
    Size: x.size,
    Host: x.node,
  }));
  const nics = d.networks.map((x) => ({
    Guest: name(x.vmid),
    ID: x.vmid,
    Interface: x.interface,
    Bridge: x.bridge,
    VLAN: x.tag || "Untagged",
    IPv4: x.ip,
    IPv6: x.ip6,
    Firewall: x.firewall === "1" ? "Enabled" : "Off",
    Host: x.node,
  }));
  const file = (p) => ({
    File: p.split("/").pop(),
    Project: p.split("/")[0],
    Path: p,
  });
  const stored = (x) => ({
    Name: x.volid.split("/").pop(),
    Format: x.format,
    Storage: x.storage,
    Size: gib(x.size),
    Created: date(x.ctime),
    Host: x.node,
    Volume: x.volid,
  });
  const instances = guests
    .filter((x) => Object.values(guestKinds).includes(x.type))
    .map(compute);
  return {
    instances,
    nodes: d.nodes.map((x) => ({
      Host: x.node,
      State: x.status,
      Guests: guests.filter((g) => g.node === x.node).length,
      CPU: pct(x.cpu),
      Threads: x.maxcpu,
      Memory: gib(x.maxmem),
      "Memory used": gib(x.mem),
      "Uptime (days)": Math.floor(x.uptime / 86400),
    })),
    types: Object.values(types).map((t) => ({
      ...t,
      Members: t.Members.join(", "),
    })),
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
    snapshots: d.snapshots.map((x) => ({
      Snapshot: x.name,
      Guest: name(x.vmid),
      ID: x.vmid,
      Host: x.node,
    })),
    backups: d.backups
      .toSorted((a, b) => b.ctime - a.ctime)
      .map((x) => ({
        Guest: name(x.vmid),
        ID: x.vmid,
        Created: date(x.ctime),
        Storage: x.storage,
        Size: gib(x.size),
        Format: x.format,
        Volume: x.volid,
      })),
    jobs: d.jobs.map((x) => ({
      Job: x.id,
      State: x.enabled ? "Enabled" : "Disabled",
      Schedule: x.schedule,
      Storage: x.storage,
      Mode: x.mode,
      Host: x.node || "All",
    })),
    networks: nics.map(
      ({ Bridge, VLAN, Guest, Interface, Firewall, Host, ID }) => ({
        Bridge,
        VLAN,
        Guest,
        Interface,
        Firewall,
        Host,
        ID,
      }),
    ),
    addresses: nics,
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
      Job: x.id,
      Target: x.target,
      State: x.disable ? "Disabled" : "Enabled",
      Schedule: x.schedule || "Default",
    })),
    activity: d.activity
      .toSorted((a, b) => b.starttime - a.starttime)
      .map((x) => ({
        Task: x.type,
        State: x.status || "In progress",
        Host: x.node,
        Resource: x.id,
        Started: date(x.starttime),
        Ended: date(x.endtime),
      })),
    terraform: d.terraform.map(file),
    ansible: d.ansible.map(file),
  };
}
