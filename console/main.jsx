import HostUpdates from "./HostUpdates";
import Retention from "./Retention";
import ResourceNavigation from "./ResourceNavigation";
import VolumeReferences from "./VolumeReferences";
import Templates from "./Templates";
import FirewallRules from "./FirewallRules";
import EventLog from "./EventLog";
import Replication from "./Replication";
import HighAvailability from "./HighAvailability";
import { instanceColumns } from "./instanceColumns";
import InstanceFilters from "./InstanceFilters";
import PendingChanges from "./PendingChanges";
import ResourceDetails from "./ResourceDetails";
import { ConsoleTab } from "./GuestConsole";
import GuestPanel, { ArchiveContents, SnapshotOverview, InstanceMenu, NativeLinks } from "./GuestActions";
import Automation from "./Automation";
import GuestUsage from "./GuestUsage";
import BridgeChecks from "./BridgeChecks";
import MigrationChecks from "./MigrationChecks";
import ActivityArchive from "./ActivityArchive";
import TaskPanel from "./TaskPanel";
import SplitPanel from "@cloudscape-design/components/split-panel";
import TaskLog from "./TaskLog";
import React, { useState, useEffect, useMemo } from "react";
import { createRoot } from "react-dom/client";
import "@cloudscape-design/global-styles/index.css";
import {
  AppLayout,
  SideNavigation,
  Header,
  Container,
  Button,
  SpaceBetween,
  Table,
  TextFilter,
  Pagination,
  Popover,
  StatusIndicator,
  Alert,
  Spinner,
  KeyValuePairs,
  LineChart,
  Autosuggest,
  BreadcrumbGroup,
  Icon,
  Link,
  Box,
  Select,
} from "@cloudscape-design/components";
import { applyMode, Mode } from "@cloudscape-design/global-styles";
import { consoleTarget, haResource, instanceTags, instanceFields, instanceGroups, matchesInstance, guestKinds, usesImage, poolContents, reportedAddresses, clusterPages, instanceLink, inventory, labels, sections, pct, date, gib } from "./data";
import { applyTheme } from "@cloudscape-design/components/theming";
import "./style.css";

applyTheme({ theme: { tokens: {
  fontSizeBodyM: "16px", lineHeightBodyM: "24px",
  fontSizeBodyS: "14px", lineHeightBodyS: "20px",
  fontSizeFormLabel: "16px", lineHeightFormLabel: "24px",
  colorTextBodySecondary: { light: "#354963", dark: "#d1dce8" },
} } });

const notes = {
  instances: "Select a VM or LXC for details.",
  types:
    "CPU and memory combinations currently assigned to guests. These are observed configurations.",
  volumes:
    "Configured disks, unused disks, optical drives and mount points. Host paths are hidden.",
  storage:
    "Shared pools appear once. Choose a pool to inspect each reporting host, attached disks and installation media.",
  backups:
    "Names reflect current guests matched by ID and type. IDs may be reused. No result means verification is unknown. Sizes are logical.",
  coverage: "Enabled schedules and selected disks from Proxmox. PBS dates show when matching backups were created. Reused guest IDs can include older backups of the same type.",
  runs: "Recent backup tasks from both hosts. Open a run for guest results and live output. Run membership can differ from the current schedule.",
  jobs: "Configured schedules. Check the activity log for recent task results.",
  bridges: "Compare guest VLANs and ports across hosts. Refresh to read both hosts again.",
  networks:
    "Guest interfaces grouped by bridge and VLAN when sorted. Firewall indicates the interface flag.",
  addresses:
    "Configured values include cloud-init settings. Live addresses come from running guests. Bridge and VLAN match configuration by unique MAC within each guest.",
  firewallRules: "Search datacenter, host, guest and security group rules. Refresh to repeat the read. This view does not test traffic flow.",
  groups:
    "Select a security group to inspect its rules. Guest rules are available under Instances.",
  ha: "Requested and observed HA states refresh every five seconds. Inventory columns use the last inventory refresh. At target describes HA state only.",
  replication:
    "Status refreshes every ten seconds. Last success shows when the successful run started. Disabled jobs retain historical failures. Replication does not replace backups.",
  usage: "Compare guest CPU, memory, LXC root disk and I/O rates across hosts. Select a column to rank guests.",
  pending: "Live Proxmox configuration changes across VMs and containers. Sensitive settings and host paths are hidden. Terraform previews are separate.",
  migrations: "Check individual guest moves before host maintenance. No capacity is reserved. Moving several guests can change the results.",
  activity: "Tasks refresh every 5 seconds. Select a task to follow its output.",
  automation: "The 30 most recent runner and controller jobs. Select a job to follow its events or review its exact plan.",
  terraform:
    "Tracked Proxmox configuration files. Private deployment files and state are excluded.",
  ansible:
    "Tracked top-level YAML files and playbooks. Private inventories and variables are excluded.",
  templates: "Compare the selected host’s catalog with template files on storage. Launch uses the existing runner settings.",
  images:
    "ISO files, container images and guest templates available through the cluster.",
  snapshots: "Named snapshots recorded in guest configurations.",
  nodes: "Compute hosts and current utilization.",
};
const navItem = (id) => ({ type: "link", text: labels[id], href: "#" + id });
const navigation = Object.entries(sections).map(([text, items]) => ({
  type: "section",
  text,
  items: Object.keys(items).map(navItem),
}));
const go = (id) => (location.hash = id);
function State({ value }) {
  const type =
    {
      online: "success",
      running: "success",
      OK: "success",
      available: "success",
      Enabled: "success",
      stopped: "stopped",
      Disabled: "stopped",
      "In progress": "in-progress",
      unknown: "pending",
    }[value] || "error";
  return <StatusIndicator type={type}>{value}</StatusIndicator>;
}
function Graph({ d }) {
  const [metric, setMetric] = useState({ label: "CPU", value: "cpu" });
  const series = Object.entries(d.history)
    .map(([title, data], i) => ({
      title,
      type: "line",
      color: ["#0972d3", "#8b46c5"][i % 2],
      data: data
        .filter((x) =>
          metric.value === "cpu"
            ? x.cpu != null
            : x.memtotal && x.memused != null,
        )
        .map((x) => ({
          x: new Date(x.time * 1000),
          y: 100 * (metric.value === "cpu" ? x.cpu : x.memused / x.memtotal),
        })),
      valueFormatter: (y) => y.toFixed(2) + "%",
    }))
    .filter((s) => s.data.length);
  return (
    <Container
      header={
        <Header
          variant="h2"
          description="Last hour · One-minute averages"
          actions={
            <Select
              ariaLabel="Host metric"
              selectedOption={metric}
              options={[
                { label: "CPU", value: "cpu" },
                { label: "Memory", value: "memory" },
              ]}
              onChange={(e) => setMetric(e.detail.selectedOption)}
            />
          }
        >
          Host utilization
        </Header>
      }
    >
      {series.length ? (
        <LineChart
          series={series}
          ariaLabel={"Host " + metric.label + " utilization"}
          xScaleType="time"
          hideFilter
          height={168}
          xTickFormatter={(x) =>
            x.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
          }
          yTickFormatter={(x) => x.toFixed(1) + "%"}
          i18nStrings={{
            filterLabel: "Hosts",
            legendAriaLabel: "Host legend",
            detailPopoverDismissAriaLabel: "Dismiss",
            xTickFormatter: (x) => x.toLocaleTimeString(),
          }}
        />
      ) : (
        "No host history available."
      )}
    </Container>
  );
}
function Dashboard({ d, rows }) {
  const guests = d.guests.filter((g) => !g.template);
  const counts = ["running", "stopped", "other"].map((state, i) => ({
    state,
    count: guests.filter((g) =>
      i === 2 ? !["running", "stopped"].includes(g.status) : g.status === state,
    ).length,
    color: ["#037f7b", "#879596", "#e07900"][i],
  }));
  const stores = d.storage
    .filter(
      (x, i, a) =>
        x.maxdisk > 0 &&
        (!x.shared || a.findIndex((y) => y.storage === x.storage) === i),
    )
    .sort((a, b) => b.disk / b.maxdisk - a.disk / a.maxdisk);
  return (
    <SpaceBetween size="l">
      <Container header={<Header variant="h2">Resources</Header>}>
        <div className="totals">
          {[
            "instances",
            "nodes",
            "volumes",
            "snapshots",
            "backups",
          ].map((id) => (
            <a key={id} href={"#" + id}>
              {labels[id]}
              <strong>{rows[id].length.toLocaleString()}</strong>
            </a>
          ))}
        </div>
      </Container>
      <div className="pair">
        <Graph d={d} />
        <Container
          header={
            <Header
              variant="h2"
              actions={<Link href="#nodes">View hosts</Link>}
            >
              Guest status
            </Header>
          }
        >
          <div className="status">
            <div
              className="ring"
              style={{
                background: guests.length
                  ? "conic-gradient(#037f7b " +
                    (100 * counts[0].count) / guests.length +
                    "%,#879596 0 " +
                    100 * (1 - counts[2].count / guests.length) +
                    "%,#e07900 0)"
                  : "#879596",
              }}
            >
              <div>
                <strong>{guests.length}</strong>Guests
              </div>
            </div>
            <div className="legend">
              {counts.map((x) => (
                <div key={x.state}>
                  <i style={{ background: x.color }} />
                  {x.state}
                  <b>{x.count}</b>
                </div>
              ))}
            </div>
          </div>
          {d.nodes.map((n) => (
            <div className="host" key={n.node}>
              <Link href={"#nodes/" + n.node}>{n.node}</Link>
              <span>
                {guests.filter((g) => g.node === n.node).length}{" "}
                {guests.filter((g) => g.node === n.node).length === 1
                  ? "guest"
                  : "guests"}
              </span>
              <State value={n.status} />
            </div>
          ))}
        </Container>
      </div>
      <div className="pair lower">
        <Container
          header={
            <Header
              variant="h2"
              actions={<Link href="#storage">View all</Link>}
              description="Highest usage by percentage"
            >
              Storage utilization
            </Header>
          }
        >
          {stores.slice(0, 5).map((s) => (
            <div className="pool" key={s.node + s.storage}>
              <div className="pool-label">
                <div>
                  <Link href={"#storage/" + token("storage", { Pool: s.storage, Host: s.shared ? "Shared" : s.node })}>{s.storage}</Link> · {s.shared ? "Shared" : s.node}
                </div>
                <span>{pct(s.disk / s.maxdisk)}</span>
              </div>
              <meter
                aria-label={s.storage}
                min="0"
                max={s.maxdisk}
                value={s.disk}
                title={gib(s.disk) + " of " + gib(s.maxdisk)}
              />
            </div>
          ))}
        </Container>
        <Container
          header={
            <Header
              variant="h2"
              actions={<Link href="#activity">View all</Link>}
            >
              Recent activity
            </Header>
          }
        >
          {rows.activity.slice(0, 4).map((x, i) => (
            <div className="task" key={i}>
              <div>
                <Link href={"#activity/" + token("activity", x)}>
                  {x.Task} {x.Resource}
                </Link>
                <small>
                  {x.Host} · {x.Started}
                </small>
              </div>
              <State value={x.State} />
            </div>
          ))}
        </Container>
      </div>
    </SpaceBetween>
  );
}
const resourceKeys = {
  instances: ["ID"],
  nodes: ["Host"],
  images: ["Host", "Volume", "Name"],
  types: ["Configuration"],
  volumes: ["ID", "Device"],
  storage: ["Pool", "Host"],
  snapshots: ["ID", "Snapshot"],
  backups: ["Volume"],
  jobs: ["Job"],
  coverage: ["ID"],
  networks: ["ID", "Interface"],
  addresses: ["ID", "Interface"],
  groups: ["Group"],
  ha: ["Resource"],
  replication: ["Job"],
  activity: ["Task", "Host", "Resource", "Started"],
  terraform: ["Path"],
  ansible: ["Path"],
};
function token(id, x) {
  if ((id === "activity" || id === "runs") && x.ref) return x.ref;
  return encodeURIComponent(resourceKeys[id].map((k) => x[k]).join("|"));
}
function StorageLinks({ id, item, all, errors, managed }) {
  const pool = all.storage.find(p => p.Pool === item.Storage && (p.Host === "Shared" || p.Host === item.Host));
  const optical = id === "images" && item.Volume && item.Volume.startsWith(item.Storage + ":iso/");
  const drives = optical ? all.volumes.filter(v => usesImage(v, item)) : [];
  const image = id === "volumes" && item.ISO && all.images.find(i => usesImage(item, i));
  return <SpaceBetween size="s">
    {pool && <Link href={"#storage/" + token("storage", pool)}>View storage pool {pool.Pool}</Link>}
    {id === "volumes" && all.instances.some(g => g.ID === item.ID) &&
      <Link href={"#instances/" + item.ID}>Open instance {item.ID}</Link>}
    {image && <Link href={"#images/" + token("images", image)}>View image {image.Name}</Link>}
    {id === "volumes" && item.ISO && !image && <Alert type="warning">Configured ISO missing from visible storage inventory.</Alert>}
    {id === "volumes" && item.Volume && <VolumeReferences managed={managed} inventory={all}
      key={[item.ID, item.Device, item.Volume, item.Host, item.Size, item.Role].join("|")} item={item} />}
    {item.Role === "Unused disk" && <Alert>This disk remains in the guest configuration. Check snapshots and backups before making changes in Proxmox.</Alert>}
    {optical && <>
      <Header variant="h3" counter={"(" + drives.length + ")"}
        description="Guest configuration can include pending changes. Check the running guest before removing media.">Configured drives</Header>
      {errors?.length > 0 && <Alert type="warning">Inventory incomplete. Some drives may be missing.</Alert>}
      {!drives.length && <span>No matching drives in this inventory.</span>}
      {drives.map(v => <Link key={token("volumes", v)} href={"#volumes/" + token("volumes", v)}>
        {v.Guest} ({v.ID}) · {v.Device} · {v.Host}
      </Link>)}
    </>}
  </SpaceBetween>;
}

function PoolDetails({ item, reports, all, reportingHost }) {
  const [node, choose] = useState(reportingHost);
  const [query, filter] = useState("");
  const [page, turn] = useState(1);
  const hosts = reports.filter(r => r.storage === item.Pool && (item.Host === "Shared" || item.Host === r.node))
    .map(r => ({ label: r.node, value: r.node, description: r.status }));
  const host = node ? hosts.find(x => x.value === node) : hosts[0];
  if (!host) return <Alert type="warning">Reporting host unavailable. Refresh storage inventory and select the pool again.</Alert>;
  const rows = poolContents(item, all).filter(({ href, ...row }) =>
    Object.values(row).join(" ").toLowerCase().includes(query.toLowerCase()));
  const pages = Math.ceil(rows.length / 10);
  const current = Math.min(page, pages || 1);
  return <SpaceBetween size="m">
    <Select ariaLabel="Reporting host" selectedOption={host} options={hosts}
      onChange={e => choose(e.detail.selectedOption.value)} />
    {item.Content?.split(",").includes("vztmpl") && <Link href={"#templates/" + encodeURIComponent(item.Pool + "|" + host.value)}>Browse LXC templates</Link>}
    <ResourceDetails pool={{ ...item, Host: host.value }} />
    {item.Content?.split(",").includes("backup") && <Link href="#backups">Browse the PBS backup inventory</Link>}
    <Table variant="embedded" wrapLines items={rows.slice((current - 1) * 10, current * 10)}
      header={<Header variant="h3" counter={"(" + rows.length + ")"}
        description="Guest configurations and visible installation media. Unused disks appear only if recorded in guest configurations. Shared pools include guests from all hosts.">
        Attachments and media</Header>}
      filter={<TextFilter filteringText={query} filteringAriaLabel="Filter pool contents" filteringPlaceholder="Find a guest, disk or image"
        onChange={e => { filter(e.detail.filteringText); turn(1); }} />}
      pagination={pages > 1 && <Pagination currentPageIndex={current} pagesCount={pages}
        ariaLabels={{ nextPageLabel: "Next items", previousPageLabel: "Previous items", pageLabel: n => "Page " + n }}
        onChange={e => turn(e.detail.currentPageIndex)} />}
      empty={query ? "No matches" : "No configured guest disks or visible media in this inventory."}
      columnDefinitions={[
        { id: "name", header: "Guest or image", cell: r => <Link href={r.href}>{r.Name}</Link> },
        { id: "id", header: "Instance", cell: r => all.instances.some(g => g.ID === r.ID) ? <Link href={"#instances/" + r.ID}>{r.ID}</Link> : r.ID ?? "—" },
        ...["Device", "Role", "Volume", "ISO", "Host", "Size"].map(key => ({ id: key, header: key, cell: r => r[key] ?? "—" })),
      ]} />
  </SpaceBetween>;
}

function BackupSelection({ jobs, item, all, byGuest, managedIds }) {
  const [query, filter] = useState("");
  const selected = byGuest ? jobs : jobs.filter(j => j.id === item.Job);
  const options = [];
  const rows = selected.flatMap(job => (job.members || []).flatMap(member => {
    if (byGuest && (member.vmid !== item.ID || member.type !== guestKinds[item.Type])) return [];
    const guest = all.instances.find(g => g.ID === member.vmid && member.type === guestKinds[g.Type]);
    if (guest && managedIds?.includes(guest.ID) && job.enabled && job.storage === "mnemosyne") {
      options.push({ label: guest.Name + " (" + guest.ID + ") · " + job.id, guest, job: job.id,
        value: JSON.stringify([job.id, guest.ID, guest.Type, guest.Host, guest.Name]) });
    }
    return (member.disks.length ? member.disks : [null]).map(d => ({
      Job: job.id, Schedule: job.enabled ? job.schedule || "Enabled" : "Disabled",
      Guest: guest?.Name || "Unresolved guest", ID: member.vmid, Device: d?.device || "—",
      Selection: !d ? "No disks reported" : d.included ? "Included" : "Excluded", Reason: d?.reason || "—",
      href: guest ? "#instances/" + guest.ID : null,
    }));
  }));
  return <SpaceBetween size="s">
    <Link href="#schedules">Compare upcoming backup and replication starts</Link>
    <Link href="#runs">Browse backup runs across all schedules</Link>
    {byGuest && <Link href={"#instances/" + item.ID}>Open instance and recovery history</Link>}
    {selected.some(j => !j.members) && <Alert type="warning">Some job membership information is unavailable.</Alert>}
    <Retention options={options} backups={all.backups} />
    <Table variant="embedded" wrapLines header={<Header variant="h3">Scheduled disk selection</Header>}
      filter={<TextFilter filteringText={query} filteringAriaLabel="Filter backup disks" filteringPlaceholder="Find a guest or disk"
        onChange={e => filter(e.detail.filteringText)} />}
      items={rows.filter(row => Object.values(row).join(" ").toLowerCase().includes(query.toLowerCase()))}
      empty={query ? "No matches" : "No matching job members reported."}
      columnDefinitions={[
        ...(byGuest ? [{ id: "Job", header: "Job", cell: r => <Link href={"#jobs/" + encodeURIComponent(r.Job)}>{r.Job}</Link> }] :
          [{ id: "Guest", header: "Guest", cell: r => r.href ? <Link href={r.href}>{r.Guest}</Link> : r.Guest }]),
        ...["ID", "Schedule", "Device", "Selection", "Reason"].map(key => ({ id: key, header: key, cell: r => r[key] ?? "—" })),
      ]} />
  </SpaceBetween>;
}

function GuestTags({ guest, params, overview, reset }) {
  const tags = instanceTags(guest);
  function link(tag) {
    const next = new URLSearchParams(params);
    next.set("Tag", tag);
    return <Link key={tag} href={"#instances?" + next} onFollow={reset}>{tag}</Link>;
  }
  return <SpaceBetween direction="horizontal" size="xs">
    {(overview ? tags.slice(0, 1) : tags).map(link)}
    {overview && tags.length > 1 && <Popover header={"Tags on " + guest.Name} dismissAriaLabel="Close tags"
      renderWithPortal content={<SpaceBetween size="xs">{tags.slice(1).map(link)}</SpaceBetween>}>
      +{tags.length - 1} more
    </Popover>}
  </SpaceBetween>;
}

function Listing({ reportingHost, reviewPath, pinTask, id, restoreVolume, selections, startup, scope = "", destination, archive, jobs, reports, backups, snapshots, errors, rows: configured, detail, all, refresh, refreshing, updated, protectedIds, managedIds, management }) {
  const [live, read] = useState(false);
  const [result, update] = useState(null);
  useEffect(() => {
    if (!live) return;
    const controller = new AbortController();
    const { signal } = controller;
    const queue = all.instances.filter(g => g.State === "running" && (g.Type === "LXC" || managedIds?.includes(g.ID)));
    const total = queue.length;
    const failed = [], addresses = [];
    async function worker() {
      while (!signal.aborted && queue.length) {
        const guest = queue.shift();
        try {
          const res = await fetch("/inspect/guest/" + guest.ID + "/interfaces", { signal });
          if (res.status === 401) return location.assign("/");
          if (!res.ok) throw Error();
          addresses.push(...reportedAddresses(guest, await res.json(), configured));
        } catch {
          failed.push(guest.Name);
        }
      }
    }
    update(null);
    Promise.all([worker(), worker(), worker()]).then(() => {
      if (!signal.aborted) update({ addresses: addresses.sort((a, b) => a.ID - b.ID), failed, total });
    });
    return () => controller.abort();
  }, [live, all, configured, managedIds]);
  const rows = live ? result?.addresses || [] : configured;
  const [filter, setFilter] = useState("");
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState({});
  const columns = [...new Set((selections || rows).flatMap((x) => Object.keys(x)))];
  const instances = id === "instances";
  const [full, showAll] = useState(false);
  const pane = React.useRef(null);
  const [width, resize] = useState(0);
  useEffect(() => {
    if (!instances || detail != null) return;
    const observer = new ResizeObserver(([entry]) => resize(entry.contentRect.width));
    observer.observe(pane.current);
    return () => observer.disconnect();
  }, [instances, detail]);
  const [recovery, chooseRecovery] = useState("");
  const params = new URLSearchParams(scope);
  const origin = params.get("checks");
  const checks = id === "instances" && (origin === "" || all.nodes.some(n => n.Host === origin)) ?
    "migrations" + (origin ? "/" + origin : "") : null;
  const group = instanceFields.find(key => key === params.get("group"));
  const overview = instances && !full;
  const summary = instanceColumns(width, group);
  const shown = overview ? summary.filter(key => columns.includes(key)) : columns;
  const [folds, fold] = useState({});
  const filtered = rows.filter((x) =>
    (id !== "backups" || !recovery || x.Recovery === recovery) &&
    (id !== "instances" || matchesInstance(x, params)) &&
    Object.values(x).join(" ").toLowerCase().includes(filter.toLowerCase()),
  );
  if (sort.sortingColumn) {
    const key = sort.sortingColumn.sortingField;
    const collator = new Intl.Collator("en-US", { numeric: true });
    function compare(a, b) {
      if (a == null || b == null) return Number(a == null) - Number(b == null);
      if (["Guest created", "Cluster registration", "Created", "Started", "Ended", "Latest backup", "Latest verified backup", "Last attempt", "Last success", "Next sync"].includes(key))
        return Date.parse(String(a).split(" · ")[0]) - Date.parse(String(b).split(" · ")[0]);
      if (
        [
          "CPU",
          "Memory",
          "Memory used",
          "Used",
          "Capacity",
          "Root disk",
          "Size",
        ].includes(key)
      ) {
        const number = (v) =>
          parseFloat(v.replaceAll(",", "")) *
          ({ T: 1024, G: 1, M: 1 / 1024, K: 1 / 1048576 }[v.at(-1)] || 1);
        if (Number.isFinite(number(a) - number(b)))
          return number(a) - number(b);
      }
      return collator.compare(a, b);
    }
    filtered.sort((a, b) => {
      const score = compare(a[key], b[key]);
      return sort.isDescending ? -score : score;
    });
  }
  const roots = group ? instanceGroups(filtered, group) : filtered;
  const pages = Math.ceil(roots.length / 15),
    current = Math.min(page, pages || 1);
  const visible = roots.slice((current - 1) * 15, current * 15);
  const expanded = row => folds[JSON.stringify([group, row.value])] ?? group !== "Tag";
  const selected = detail != null ? (selections || configured).find(x => String(token(id, x)) === detail) : null;
  const taskPage = id === "activity" || id === "runs";
  const [held, hold] = useState(null);
  useEffect(() => {
    if (taskPage && !archive && (selected || !detail)) hold(selected);
  }, [taskPage, archive, selected, detail]);
  const item = selected || (held && held.ref === detail ? held : null);
  const returnPath = archive ? "activity/archive" + archive : checks || id + scope;
  const heading = item?.[columns[0]] || item?.Task || (taskPage ? "Looking up task" : "Resource unavailable");
  const headingRef = React.useRef(null);
  const previous = React.useRef(null);
  React.useLayoutEffect(() => {
    if (detail != null) {
      headingRef.current.focus({ preventScroll: true });
      window.scrollTo(0, 0);
      previous.current = "#" + (archive ? "activity/archive" : id) + "/" + detail + (archive || scope);
    } else if (previous.current) {
      const href = previous.current;
      previous.current = null;
      const link = document.querySelector(`td a[href="${CSS.escape(href)}"]`);
      link?.focus({ preventScroll: true });
      link?.scrollIntoView({ block: "center" });
    }
  }, [detail, id, archive, scope]);
  useEffect(() => {
    if (detail == null) return;
    document.title = heading + " · " + labels[id] + " – Nash Cloud";
    return () => { document.title = labels[id] + " – Nash Cloud"; };
  }, [detail, heading, id]);
  const haGuest = id === "ha" && item && all.instances.find(g => haResource(g) === item.Resource);
  const related = id === "instances"
    ? ["activity", "volumes", "addresses"]
    : id === "nodes"
      ? ["instances"]
      : [];
  return (
    <>
      {detail == null ? <>
      {id === "snapshots" && <SnapshotOverview inventory={all} errors={errors} managed={managedIds} protectedIds={protectedIds} />}
      {id === "backups" && <Select ariaLabel="Filter by recovery status"
        selectedOption={{ label: recovery || "All recovery statuses", value: recovery }}
        options={["", ...new Set(rows.map(r => r.Recovery))].map(value => ({
          label: value || "All recovery statuses", value,
          description: String(value ? rows.filter(r => r.Recovery === value).length : rows.length) + " backups",
        }))}
        onChange={e => { chooseRecovery(e.detail.selectedOption.value); setPage(1); }} />}
      {instances && <div ref={pane} className="instance-filters"><InstanceFilters narrow={width < 700} rows={rows} params={params} group={group} reset={clear => {
        setPage(1); fold({}); if (clear) setFilter("");
      }} /></div>}
      {live && result && <Alert type={result.failed.length ? "warning" : "info"}>
        Read {result.total - result.failed.length} of {result.total} running guests with interface access.
        {result.failed.length > 0 && " Unavailable for " + result.failed.join(", ") + ". Refresh to retry."}
      </Alert>}
      <Table
        stripedRows
        stickyColumns={overview ? undefined : { first: 1 }}
        wrapLines={overview}
        loading={live && !result} loadingText="Reading guest interfaces"
        header={
          <Header
            variant="h2"
            description={group === "Tag" ? "Each guest counts once, even when listed under several tags." : undefined}
            actions={instances ? <Button onClick={() => {
              showAll(!full);
              if (full && !summary.includes(sort.sortingColumn?.sortingField)) setSort({}); }}>
              {full ? "Show overview" : "Show all columns"}
            </Button> : id === "addresses" && <Button onClick={() => {
              read(!live); update(null); setPage(1); setSort({});
            }}>{live ? "Show configuration" : "Read live addresses"}</Button>}
            counter={"(" + filtered.length.toLocaleString() + ")"}
          >
            {instances ? "Guests" : labels[id]}
          </Header>
        }
        columnDefinitions={shown.map((key, i) => ({
          id: key,
          header: overview && key === "Memory used" ? "RAM used / total" : key,
          minWidth: overview && key === "Name" && width >= 810 ? 240 : undefined,
          sortingField: key,
          cell: (x) =>
            x.members && group ? (i === 0 ? <strong>{x.Name} ({x.members.length})</strong> : null) :
            i === 0 && id === "instances" ? (
              <div className="guest-identity">
                <InstanceMenu item={x} inventory={all} managed={managedIds} protectedIds={protectedIds} scope={scope} />
                <div>
                  <Link href={"#instances/" + x.ID + scope}>{x.Name || "Unknown"}</Link>
                  {overview && !shown.includes("State") && <div><State value={x.State} /></div>}
                  {overview && <small>{x.Type} {x.ID}{!shown.includes("Host") && " · " + x.Host}
                    {x.Lock && " · Locked (" + x.Lock + ")"}{x.Access && " · " + x.Access}</small>}
                </div>
              </div>
            ) : overview && key === "Memory used" ? (
              <span className="guest-ram">{x[key]} / {x.Memory}</span>
            ) : i === 0 ? (
              <Link href={live ? "#instances/" + x.ID : archive ? "#activity/archive/" + x.ref + archive : "#" + id + "/" + token(id, x) + scope}>
                {x[key] || "Unknown"}
              </Link>
            ) : id === "instances" && key === "Tags" && x.Tags ? (
              <GuestTags guest={x} params={params} overview={overview} reset={() => setPage(1)} />
            ) : id === "replication" && key === "Result" ? (
              <StatusIndicator type={({ "Last sync succeeded": "success", Disabled: "stopped", Running: "in-progress", Failed: "error" })[x.Result] || "warning"}>{x.Result}</StatusIndicator>
            ) : id === "ha" && key === "Result" ? (
              <StatusIndicator type={x.Result === "At target" ? "success" : x.Result === "Ignored" ? "info" : "warning"}>{x.Result}</StatusIndicator>
            ) : overview && key === "State" ? (
              <span className="guest-state"><State value={x[key]} /></span>
            ) : key === "State" ? (
              <State value={x[key]} />
            ) : (
              (x[key] ?? "—")
            ),
        }))}
        items={visible}
        ariaLabels={group ? { expandButtonLabel: r => "Expand " + r.Name, collapseButtonLabel: r => "Collapse " + r.Name } : undefined}
        expandableRows={group ? {
          getItemChildren: r => r.members || [],
          isItemExpandable: r => !!r.members,
          expandedItems: visible.filter(expanded),
          onExpandableItemToggle: ({ detail }) => fold(old => ({
            ...old, [JSON.stringify([group, detail.item.value])]: detail.expanded,
          })),
        } : undefined}
        sortingColumn={sort.sortingColumn}
        sortingDescending={sort.isDescending}
        onSortingChange={(e) => {
          setSort(e.detail);
          setPage(1);
        }}
        filter={
          <TextFilter
            filteringText={filter}
            filteringAriaLabel="Filter records"
            filteringPlaceholder={"Find " + labels[id].toLowerCase()}
            onChange={(e) => {
              setFilter(e.detail.filteringText);
              setPage(1);
            }}
          />
        }
        pagination={
          pages > 1 ? (
            <Pagination
              currentPageIndex={current}
              pagesCount={pages}
              onChange={(e) => setPage(e.detail.currentPageIndex)}
              ariaLabels={{
                nextPageLabel: "Next page",
                previousPageLabel: "Previous page",
                pageLabel: (p) => "Page " + p,
              }}
            />
          ) : null
        }
        empty={
          <Box textAlign="center" padding="l">
            {filter
              ? "No matches. Clear the filter to see all records."
              : id === "instances" && scope ? "No matching instances. Clear filters to see all instances." : "No records returned."}
          </Box>
        }
      />
      </> : (
        <section className="resource-page" aria-label="Resource details" key={detail}>
          <div className="resource-heading" ref={headingRef} tabIndex={-1}>
            <Link href={"#" + returnPath}>
              Back to {checks ? "Migration checks" : archive ? "Task archive" : labels[id]}
            </Link>
            <Header variant="h1" actions={refresh && <div className="actions">
              <small>Updated {date(updated)}</small>
              <Button iconName="refresh" loading={refreshing} onClick={() => refresh(true)}>Refresh</Button>
            </div>}>
              {heading}
            </Header>
          </div>
          <Container>
          {item ? (
            <SpaceBetween size="l">
              {taskPage && !selected && <Alert type="info">This task left the recent list. Details show its last reported state.</Alert>}
              {taskPage && item.ref && <Button onClick={() => {
                pinTask(item);
                go(archive ? "activity/archive" + archive : id);
              }}>Follow in live tasks</Button>}
              {taskPage && item.ref && <TaskLog backups={all.backups} key={item.ref} task={item} rows={rows}
                onTransfer={archive ? r => go("activity/archive/" + r.ref + archive) : undefined} />}
              {id === "backups" && <ArchiveContents item={item} backups={backups} points={all.backups} />}
              {id === "backups" && (item.Recovery === "Check destination" ?
                <Alert type={item.Verification === "Verified" && !item.Timing ? "info" : "warning"} header="Isolated restore"
                  action={<Button href={"#instances/" + item.ID + "/restore/" + encodeURIComponent(item.Volume)}>Select for restore</Button>}>
                  {item.Verification !== "Verified" && "PBS has not reported a successful verification. "}
                  Confirm the original identity. The name reflects current inventory and IDs can be reused.
                  Only a stopped, disconnected copy at a new ID can be approved.
                </Alert> :
                <Alert type="warning" header={item.Recovery}>This record cannot start a restore review. Refresh the inventory if the source changed.</Alert>)}
              {instances && <div className="guest-summary">
                <strong>{item.Type} {item.ID}</strong><State value={item.State} />
                <span>Host <b>{item.Host}</b></span><span>{item.vCPUs ?? "—"} vCPU</span><span>{item.Memory} RAM</span>
              </div>}
              {checks && <Link href={"#" + checks}>Return to migration checks</Link>}
              {id === "instances" && (
                <GuestPanel
                  key={[item.Type, item.ID, item.Name, destination, restoreVolume, reviewPath].join("/")}
                  reviewPath={reviewPath}
                  archives={backups}
                  restoreVolume={restoreVolume}
                  destination={destination}
                  item={item}
                  protectedIds={protectedIds}
                  managed={managedIds?.includes(item.ID)}
                  nodes={all.nodes}
                  inventory={all}
                  errors={errors}
                  management={management}
                  refresh={refresh}
                />
              )}
              {id === "replication" && !["Unavailable", "Refresh inventory"].includes(item.Result) &&
                <SpaceBetween size="s">
                  <Link href={"#instances/" + item.ID}>Open instance</Link>
                  {managedIds?.includes(item.ID) && <><Header variant="h3">Replication log · {item.Job}</Header>
                    <EventLog key={item.Job + "/" + item.Source} replication url={"/replication/" + encodeURIComponent(item.Job) + "/log"} /></>}
                </SpaceBetween>}
              {id === "instances" && all.replication.filter(r => r.ID === item.ID).map(r =>
                <Link key={r.Job} href={"#replication/" + encodeURIComponent(r.Job)}>Replication job {r.Job} and log</Link>)}
              {haGuest && <SpaceBetween direction="horizontal" size="s">
                <Link href={"#instances/" + haGuest.ID}>Open instance</Link>
                <Link href={"#activity/archive?vmid=" + haGuest.ID}>Task history</Link>
                <Link href="#affinity">Placement rules</Link>
              </SpaceBetween>}
              {id === "instances" && all.ha.some(r => r.Resource === haResource(item)) &&
                <Link href={"#ha/" + encodeURIComponent(haResource(item))}>Live HA status and rules</Link>}
              {["networks", "addresses", "instances"].includes(id) && <Link href={"#bridges/" + item.ID}>Compare bridges across hosts</Link>}
              {["networks", "addresses"].includes(id) && <Link href={"#instances/" + item.ID}>Open instance</Link>}
              {["jobs", "coverage"].includes(id) && <BackupSelection key={id + "/" + detail} managedIds={managedIds} jobs={jobs} item={item} all={all} byGuest={id === "coverage"} />}
              {["images", "volumes"].includes(id) && <StorageLinks managed={managedIds?.includes(item.ID)} id={id} item={item} all={all} errors={errors} />}
              {id === "storage" && <PoolDetails key={detail + "/" + reportingHost} reportingHost={reportingHost} item={item} reports={reports} all={all} />}
              {id === "groups" && <ResourceDetails key={item.Group} cluster="groups" item={item} />}
              {id === "nodes" && !startup && <Link href={"#nodes/" + item.Host + "/startup"}>Startup and shutdown order</Link>}
              {id === "nodes" && <Link href={"#instances?Host=" + encodeURIComponent(item.Host)}>View instances on this host</Link>}
              {id === "nodes" && <Link href={"#usage/" + encodeURIComponent(item.Host)}>Compare live guest usage</Link>}
              {id === "nodes" && <Link href={"#migrations/" + item.Host}>Check migrations from this host</Link>}
              {id === "nodes" && <HostUpdates key={item.Host} host={item.Host} />}
              {id === "nodes" && <NativeLinks management={management} item={item} />}
              {["instances", "nodes", "snapshots"].includes(id) &&
                <ResourceDetails instance={item.Snapshot && all.instances.find(g => g.ID === item.ID && g.Host === item.Host)} nodes={all.nodes} adapters={all.bridges} errors={errors} backups={all.backups} startup={startup} snapshots={snapshots} managed={managedIds?.includes(item.ID)} key={[item.Host, item.ID, item.Name, item.Type, item.State, item.Snapshot, startup].join("/")} item={item} />}
              {id !== "storage" && <KeyValuePairs
                columns={instances ? 3 : 2}
                items={Object.entries(item).filter(([key]) => key !== "Recovery checks" &&
                  (!instances || !["Name", "ID", "Type", "State", "Host", "vCPUs", "Memory"].includes(key))).map(([label, value]) => ({
                  label,
                  value: value ?? "—",
                }))}
              />}
              {related.map((k) => {
                const matches = all[k].filter((x) =>
                  id === "nodes" ? x.Host === item.Host :
                    k === "activity" ? String(x.Resource) === String(item.ID) : x.ID === item.ID,
                );
                return (
                  <div key={k}>
                    <Header variant="h3" counter={"(" + matches.length + ")"}>
                      {labels[k]}
                    </Header>
                    {matches.map((x) => (
                      <div key={token(k, x)}>
                        <Link href={"#" + k + "/" + token(k, x)}>
                          {[
                            x.Task,
                            x.Started,
                            x.Task && x.State,
                            x.Name,
                            x.Type,
                            x.Device,
                            x.Role,
                            x.ISO || x.Storage,
                            x.Interface,
                            x.IPv4,
                            x.Created,
                            x.Verification,
                            x.Timing,
                            x.Snapshot,
                            x.Size,
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                        </Link>
                      </div>
                    ))}
                  </div>
                );
              })}
            </SpaceBetween>
          ) : (
            archive ? "This task is outside the selected archive batch. Return to the archive and search again." :
            taskPage ? "Waiting for this task in recent activity. Older tasks may have expired." :
              "Refresh the inventory and select a resource."
          )}
          </Container>
        </section>
      )}
    </>
  );
}
function App() {
  const [state, setState] = useState({ loading: true });
  const [hash, setHash] = useState(instanceLink(location.hash));
  const [moves, saveMoves] = useState(new Map());
  const [search, setSearch] = useState("");
  const [dark, setDark] = useState(localStorage.theme === "dark");
  const path = hash.startsWith("#instances") ? hash.split("?")[0] : hash;
  const [route, detail] = path.slice(1).split("/");
  const id = Object.hasOwn(labels, route) ? route : "home";
  const clusterView = Object.hasOwn(clusterPages, id) && id !== "affinity";
  const jobId = ["terraform", "ansible"].includes(id) && detail === "job" ? path.split("/").slice(2).join("/") || "missing" : null;
  const launchKind = id === "terraform" && ["vm", "lxc"].includes(detail) ? detail : null;
  const [activityError, setActivityError] = useState(false);
  const [liveTasks, setLiveTasks] = useState(null);
  const archive = id === "activity" && (detail === "archive" || detail?.startsWith("archive?"));
  const archiveTask = archive ? hash.split("?")[0].split("/")[2] : null;
  const resourcePage = archive ? archiveTask != null : !clusterView && detail != null &&
    (Object.hasOwn(resourceKeys, id) || id === "runs") && !launchKind && !jobId;
  const query = archive ? hash.split("?")[1] || "" : "";
  const followTasks = id === "migrations" || id === "replication" || id === "runs" || (id === "activity" && !archive) || (id === "instances" && detail != null);
  const [panelOpen, openPanel] = useState(false);
  const [pinned, pin] = useState(null);
  const pinTask = task => { pin(task); openPanel(true); };
  const pollTasks = followTasks || (panelOpen && route !== "console");
  useEffect(() => {
    if (!pollTasks) {
      setLiveTasks(null);
      return;
    }
    const controller = new AbortController();
    const { signal } = controller;
    let timer;
    async function poll() {
      try {
        const res = await fetch("/activity", { signal });
        if (res.status === 401) return location.assign("/");
        if (!res.ok) throw Error();
        const activity = await res.json();
        if (signal.aborted) return;
        setLiveTasks(activity);
        setActivityError(false);
      } catch {
        if (!signal.aborted) setActivityError(true);
      }
      if (!signal.aborted) timer = setTimeout(poll, 5000);
    }
    poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [pollTasks]);
  const d = state.data;
  const taskFeed = !followTasks || id === "replication" ? null : liveTasks;
  const rows = useMemo(() => d && inventory(followTasks ?
    { ...d, activity: taskFeed || [] } : d), [d, followTasks, taskFeed]);
  useEffect(() => {
    const change = () => {
      const next = instanceLink(location.hash);
      if (next !== location.hash) history.replaceState(history.state, "", next);
      setHash(next);
    };
    change();
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  const consoleGuest = route === "console" && rows && !state.error &&
    consoleTarget(hash, rows.instances, d.managed, d.protected);
  const title = route === "console" ? (consoleGuest ? consoleGuest.Name + " · " : "") + "Console" : labels[id];
  useEffect(() => {
    if (!resourcePage) {
      document.title = title + " – Nash Cloud";
      window.scrollTo(0, 0);
    }
  }, [title]);
  useEffect(() => {
    localStorage.theme = dark ? "dark" : "light";
    applyMode(dark ? Mode.Dark : Mode.Light);
  }, [dark]);
  async function load(refresh = false) {
    try {
      if (refresh) {
        setState((old) => ({ ...old, loading: true }));
        const r = await fetch("/refresh", { method: "POST" });
        if (r.status === 401) {
          location.assign("/");
          return;
        }
        if (!r.ok) throw Error();
      }
      const response = await fetch("/api");
      if (response.status === 401) {
        location.assign("/");
        return;
      }
      const next = await response.json();
      setState(next);
      if (next.loading) setTimeout(() => load(), 1500);
    } catch {
      setState((old) => ({
        ...old,
        loading: false,
        error: "Console disconnected. Check your network and reload the page.",
      }));
    }
  }
  useEffect(() => {
    load();
  }, []);
  if (route === "console") {
    if (state.loading) return <Spinner />;
    return consoleGuest ? <ConsoleTab key={hash} item={consoleGuest} /> :
      <Alert type="warning" header="Console unavailable" action={<Button href="#instances">Instances</Button>}>
        Select a running, unlocked managed guest. Reopen the console from Instances if the guest moved or changed.
      </Alert>;
  }
  const options = Object.entries(labels).map(([value, label]) => ({
    value,
    label,
    description: "Console page",
  }));
  if (rows)
    for (const k of ["nodes", "instances", "storage", "images", "volumes"])
      for (const x of rows[k])
        options.push({
          label: k === "volumes" ? [x.Guest, x.Device, x.Volume || x.Storage].join(" · ") : Object.values(x)[0],
          value: k + "/" + token(k, x),
          description: [labels[k], x.Type, x.ID, x.Host].filter(Boolean).join(" · "),
        });
  return (
    <>
      <header id="bar">
        <a href="#home" className="brand">
          <svg viewBox="0 0 36 36" width="33" aria-hidden="true">
            <path
              fill="#ff9900"
              d="M2 9 18 1l16 8-16 8zM2 13l14 7v15L2 27zM20 20l14-7v14l-14 8z"
            />
          </svg>
          Nash Cloud
        </a>
        <div className="search">
          <Autosuggest
            value={search}
            onChange={(e) => setSearch(e.detail.value)}
            onSelect={(e) => {
              if (e.detail.selectedOption) {
                go(e.detail.selectedOption.value);
                setSearch("");
              }
            }}
            placeholder="Search services and resources"
            ariaLabel="Search services and resources"
            options={options}
            empty="No matching services or resources"
            hideEnteredTextOption
          />
        </div>
        <span className="region">Nashville</span>
        <button aria-label="Toggle dark mode" onClick={() => setDark(!dark)}>
          <Icon name={dark ? "view-full" : "settings"} />{" "}
          {dark ? "Light" : "Dark"}
        </button>
        <span className="access">
          <form method="post" action="/logout">
            <button className="signout">
              <Icon name="lock-private" /> Sign out
            </button>
          </form>
        </span>
      </header>
      <AppLayout
        splitPanelOpen={panelOpen}
        onSplitPanelToggle={({detail}) => openPanel(detail.open)}
        splitPanel={<SplitPanel header="Live tasks" closeBehavior="collapse" hidePreferencesButton
          i18nStrings={{openButtonAriaLabel: "Open live tasks", closeButtonAriaLabel: "Collapse live tasks",
            resizeHandleAriaLabel: "Resize live tasks"}}>
          {panelOpen && <TaskPanel feed={liveTasks} error={activityError} selected={pinned}
            select={pin} backups={rows?.backups || []} />}
        </SplitPanel>}
        headerSelector="#bar"
        toolsHide
        contentType="default"
        navigationWidth={235}
        navigation={
          <ResourceNavigation inventory={rows} active={path}>
            <SideNavigation activeHref={"#" + id} header={{ text: "Nash Cloud", href: "#home" }} items={navigation} />
          </ResourceNavigation>
        }
        ariaLabels={{
          navigation: "Service navigation",
          navigationToggle: "Toggle navigation",
          navigationClose: "Close navigation",
        }}
        breadcrumbs={
          <BreadcrumbGroup
            ariaLabel="Breadcrumbs"
            items={[
              { text: "Nash Cloud", href: "#home" },
              { text: labels[id], href: "#" + id + (id === "instances" ? hash.slice(path.length) : "") },
              ...(archive ? [{ text: "Task archive", href: "#activity/archive?" + query }] : []),
              ...(resourcePage ? [{ text: "Details", href: hash }] : []),
            ]}
          />
        }
        content={
          <SpaceBetween size="l">
            {!resourcePage && <Header
              variant="h1"
              description={jobId ? "Follow a single automation job. Only the current review can be approved." : launchKind ? "Review a new guest plan on the dedicated runner. Creating a plan does not start a guest." : archive ? "Search completed tasks by host, result, time, guest ID and exact task type." : notes[id] || "Proxmox VE · Nashville"}
              actions={
                <div className="actions">
                  {id === "images" && <Button href="#templates">LXC templates</Button>}
                  {id === "instances" && <>
                    <Button href="#terraform/vm">Create VM</Button>
                    <Button href="#terraform/lxc">Create LXC</Button>
                  </>}
                  {["jobs", "coverage", "backups"].includes(id) && <Button href="#runs">Backup runs</Button>}
                  {id === "runs" && <Button href="#activity/archive?type=vzdump">Archived backup runs</Button>}
                  {["activity", "terraform", "ansible"].includes(id) && <Button href="#automation">Automation jobs</Button>}
                  {id === "activity" && <Button href={archive ? "#activity" : "#activity/archive"}>
                    {archive ? "Live activity" : "Task archive"}</Button>}
                  {d && !archive && !clusterView && <small>Updated {date(d.timestamp)}</small>}
                  {!archive && !clusterView && <Button
                    variant="primary"
                    iconName="refresh"
                    loading={state.loading}
                    onClick={() => load(true)}
                  >
                    Refresh
                  </Button>}
                </div>
              }
            >
              {labels[id]}
            </Header>}
            {followTasks && activityError && (
              <Alert type="warning">Task list refresh failed. Retrying in 5 seconds.</Alert>
            )}
            {state.error && (
              <Alert type="error">
                {state.error} {d && "Showing the last successful inventory."}
              </Alert>
            )}
            {!!d?.errors.length && (
              <Alert type="warning" header="Partial inventory">
                Counts may be incomplete. Unavailable sources include{" "}
                {d.errors.join(", ")}.
              </Alert>
            )}
            {!d && state.loading && (
              <Box padding="xl" textAlign="center">
                <Spinner /> Reading hosts, guest configurations and backups…
              </Box>
            )}
            {["terraform", "ansible", "automation"].includes(id) && <Automation key={"automation-"+id+"-"+launchKind+"-"+jobId} jobId={jobId} tool={id} inventory={d} initialKind={launchKind} />}
            {clusterView ?
              <Container><ResourceDetails key={id} cluster={id} nodes={rows?.nodes} pools={rows?.storage} /></Container> :
              rows && !launchKind && !jobId && id !== "automation" && (id === "home" ? (
                <Dashboard d={d} rows={rows} />
              ) : id === "templates" ? (
                <Templates key={[detail, d.timestamp].join("/")} pools={rows.templates} detail={detail} images={rows.images} />
              ) : id === "usage" ? (
                <GuestUsage key={detail || ""} instances={rows.usage} hosts={rows.nodes} host={detail} />
              ) : id === "pending" ? (
                <PendingChanges guests={rows.pending} />
              ) : id === "replication" ? (
                <Replication detail={detail} inventory={rows} tasks={activityError ? null : liveTasks}>
                  {(jobs, selections) => <Listing id="replication" rows={jobs} selections={selections} refresh={load} refreshing={state.loading} updated={d.timestamp}
                    all={rows} managedIds={d.managed} detail={detail} />}
                </Replication>
              ) : id === "affinity" ? (
                <Container><HighAvailability inventory={rows} placement /></Container>
              ) : id === "ha" ? (
                <HighAvailability inventory={rows} detail={detail}>
                  {(services, selections) => <Listing id="ha" rows={services} selections={selections} refresh={load} refreshing={state.loading} updated={d.timestamp} all={rows} detail={detail} />}
                </HighAvailability>
              ) : id === "firewallRules" ? (
                <FirewallRules key={d.timestamp} inventory={rows} />
              ) : id === "bridges" ? (
                <BridgeChecks key={(detail || "") + "/" + d.timestamp} adapters={rows.bridges} hosts={rows.nodes} guest={detail} />
              ) : id === "migrations" ? (
                <MigrationChecks key={(detail || "") + "/" + d.timestamp} pairs={rows.migrations} hosts={rows.nodes} source={detail}
                  tasks={activityError ? [] : rows.activity} pinTask={pinTask}
                  instances={rows.instances} saved={moves.get(detail || "") || []}
                  save={selection => saveMoves(old => new Map(old).set(detail || "", selection))} />
              ) : archive ? (
                <ActivityArchive detail={archiveTask} key={query} hosts={rows.nodes} query={query}>
                  {tasks => <Listing pinTask={pinTask} id="activity" archive={"?" + query} rows={tasks} all={rows}
                    detail={archiveTask} />}
                </ActivityArchive>
              ) : (
                <Listing pinTask={pinTask}
                  key={id}
                  id={id}
                  rows={rows[id]}
                  startup={id === "nodes" && path.split("/")[2] === "startup"}
                  reportingHost={id === "storage" ? path.split("/")[2] : null}
                  reviewPath={id === "instances" && path.split("/")[2] === "review" ? path : null}
                  scope={id === "instances" ? hash.slice(path.length) : ""}
                  restoreVolume={id === "instances" && path.split("/")[2] === "restore" ? path.split("/").slice(3).join("/") : null}
                  destination={id === "instances" && path.split("/")[2] === "migrate" ? path.split("/")[3] : null}
                  errors={d.errors}
                  reports={d.storage} backups={d.backups} snapshots={d.snapshots}
                  jobs={d.jobs}
                  detail={detail}
                  all={rows}
                  refresh={load} refreshing={state.loading} updated={d.timestamp}
                  protectedIds={d.protected}
                  managedIds={d.managed}
                  management={d.management}
                />
              ))}
          </SpaceBetween>
        }
      />
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
