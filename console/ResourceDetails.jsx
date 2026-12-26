import InlineDetails from "./InlineDetails";
import DiskSettings from "./DiskSettings";
import BridgeChecks from "./BridgeChecks";
import { RuleTable } from "./FirewallRules";
import StartupOrder from "./StartupOrder";
import React, { useEffect, useState } from "react";
import {
  Alert, Button, Checkbox, CopyToClipboard, ColumnLayout, Container, ExpandableSection, Header, LineChart, Link, Pagination, Select, SpaceBetween, Spinner, StatusIndicator, Table, TextFilter,
} from "@cloudscape-design/components";
import ActivityArchive from "./ActivityArchive";
import EventLog from "./EventLog";
import TaskLog from "./TaskLog";
import { rate } from "./GuestUsage";
import { activityRows, adapterSettings, reportedAddresses, processorRows, notificationRows, snapshotImpact, storeReports, scheduledStarts, pciRows, uptime, hostSummary, clusterMembers, roleRows, roleComparison, identityRows, serviceStatus, guestOptions, hostNetwork, runtimeSample, runtimeSummary, guestIO, snapshotMatch, deletionLink, snapshotTree, date, gib, performanceWindow, performanceValue } from "./data";

const common = {
  runtime: "Runtime", history: "Performance", tasks: "Task history", archive: "Task archive", rules: "Firewall rules",
  permissions: "Permissions", effective: "Nash Cloud privileges", policy: "Firewall options", replication: "Replication status",
};
const hostViews = {
  startup: "Startup and shutdown order",
  network: "Network", dns: "DNS", clock: "Time", pci: "PCI devices", drives: "Disks", zfs: "ZFS",
  services: "Services", updates: "Available updates", versions: "Package versions",
  repositories: "Repositories and subscription", certificates: "Certificates",
};
const guestViews = {
  processors: "CPU and memory",
  firewall: "Firewall overview", network: "Network adapters", disks: "Disks and mount points", settings: "Configuration and pending changes", snapshots: "Snapshot ancestry",
  aliases: "Firewall aliases", ipsets: "Firewall IP sets",
};
const options = (labels) => Object.entries(labels).map(([value, label]) => ({ value, label }));
const periods = options({ hour: "Last hour", day: "Last day", week: "Last week", month: "Last month", year: "Last year" });
const aggregates = options({ AVERAGE: "Average", MAX: "Maximum" });
const metrics = { cpu: "CPU", memory: "Memory", network: "Network" };
const pressureMetrics = { pressurecpu: "CPU pressure", pressurememory: "Memory pressure", pressureio: "I/O pressure" };

const overview = { label: "All charts", value: "all" };

function Performance({ data, metric, choices, period, plot }) {
  const samples = performanceWindow(data);
  const all = metric.value === "all";
  const visible = all ? choices : [metric];
  return <SpaceBetween size="s">
    {visible.some(m => m.value.startsWith("pressure")) &&
      "Pressure shows time when at least one task stalled (Some) or all active tasks stalled (Full)."}
    <ColumnLayout columns={all ? 2 : 1}>
      {visible.map(m => <Container key={m.value} header={<Header variant="h3" actions={
        <Button variant="inline-link" ariaLabel={all ? "Expand " + m.label : "Show all charts"}
          onClick={() => plot(all ? m : overview)}>{all ? "Expand" : "All charts"}</Button>
      }>{m.label}</Header>}>
        <PerformanceChart {...samples} metric={m} period={period} />
      </Container>)}
    </ColumnLayout>
  </SpaceBetween>;
}

function PerformanceChart({ data, xDomain, metric: { value: metric, label }, period }) {
  const pressure = metric.startsWith("pressure");
  const lines = pressure ? { Some: metric + "some", Full: metric + "full" } :
    metric === "network" ? { Received: "netin", Sent: "netout" } :
    metric === "disk" ? { Read: "diskread", Written: "diskwrite" } : { [label]: metric };
  const format = y => ["network", "disk"].includes(metric) ? rate(y) :
    ["arcsize", "memhost", "used", "total"].includes(metric) ? gib(y) : y.toFixed(2) + (metric === "loadavg" ? "" : "%");
  const samples = Object.entries(lines).map(([title, key]) => ({
    title, type: "line", valueFormatter: format,
    data: data.flatMap(p => {
      const y = performanceValue(p, key);
      return Number.isFinite(y) ? [{ x: new Date(p.time * 1000), y }] : [];
    }),
  }));
  const series = samples.filter(s => s.data.length);
  return <SpaceBetween size="s">
    {series.length > 0 && <div>{samples.map(s => s.title + " · " + s.data.length + "/" + data.length + " samples").join(" · ")}</div>}
    {series.length ? <LineChart series={series} xDomain={xDomain} ariaLabel={label + " history"} height={190} xScaleType="time"
      hideFilter yTickFormatter={format} xTickFormatter={x => period === "live" ? x.toLocaleTimeString() : period === "hour" || period === "day"
        ? x.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : x.toLocaleDateString()}
      i18nStrings={{ legendAriaLabel: "Metrics", detailPopoverDismissAriaLabel: "Dismiss",
        xTickFormatter: x => x.toLocaleString() }} /> : "No samples in this period."}
  </SpaceBetween>;
}

function display(key, value) {
  if (value == null) return "—";
  if (["time", "notafter", "notbefore", "snaptime", "last_sync", "next_sync"].includes(key)) return date(value);
  if (typeof value === "number" && ["total-bytes", "used-bytes", "used", "total", "avail", "size", "alloc", "free", "mem", "maxmem", "swap", "maxswap", "disk", "maxdisk",
    "diskread", "diskwrite", "netin", "netout"].includes(key)) return gib(value);
  if (key === "uptime") return uptime(value);
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}

function TaskOutput({ rows, backups }) {
  const [task, select] = useState(null);
  const option = r => ({ label: r.Task + " · " + r.Started, value: r.ref,
    description: [r.Host, r.Resource, r.State].filter(Boolean).join(" · ") });
  return <SpaceBetween size="s">
    <Select ariaLabel="Task output" placeholder="Select a task to follow" empty="No recorded tasks"
      selectedOption={task ? option(task) : null} filteringType="auto" options={rows.map(option)}
      onChange={e => select(rows.find(r => r.ref === e.detail.selectedOption.value))} />
    {task && <TaskLog backups={backups} key={task.ref} task={task} rows={rows} onTransfer={select} />}
    {rows.length ? <Records rows={rows} onTask={select} /> : "No tasks found."}
  </SpaceBetween>;
}

function GuestRuntime({ report: { current, history }, paused, metric, select }) {
  const charts = options({ ...metrics, disk: "Disk I/O", ...pressureMetrics,
    ...(current.type === "qemu" ? { memhost: "Host memory used" } : { diskUsage: "Root disk usage", swap: "Swap usage" }) });
  return <SpaceBetween size="s">
    <Header variant="h3" description={(paused ? "Updates paused" : "Updates every five seconds") + " · " + date(current.time)}>
      {current.name} · {current.status} on {current.node}
    </Header>
    {current.status === "running" && <>
      <Select ariaLabel="Live metric" options={charts} selectedOption={metric} onChange={e => select(e.detail.selectedOption)} />
      {history.length > 1 ? <PerformanceChart {...performanceWindow(history)} metric={metric} period="live" /> :
        "Waiting for a second sample to plot live usage."}
      <div>Up to five minutes of samples. Pressure measures the last ten seconds when at least one task (some)
        or all active tasks (full) stalled. Disk and network charts show rates. The table shows totals.</div>
    </>}
    <Records rows={[runtimeSummary(current)]} />
  </SpaceBetween>;
}

function DeviceIO({ rows }) {
  const amount = n => n == null ? "—" : n.toLocaleString("en-US", { maximumFractionDigits: 3 });
  const columns = [
    ["device", "Device"], ["direction", "Direction"], ["rate", "Throughput", rate],
    ["total", "Total bytes", amount], ["iops", "IOPS", amount], ["latency", "Mean latency (ms)", amount],
    ["failed", "Failed operations (total)", amount],
  ].map(([key, header, format]) => ({ id: key, header, cell: r => format ? format(r[key]) : r[key] }));
  return <SpaceBetween size="s">
    <Table variant="embedded" header={<strong>Disk I/O</strong>} items={rows.disks}
      columnDefinitions={rows.disks.length > 2 ? columns : columns.slice(0, 4)} />
    <Table variant="embedded" header={<strong>Network I/O</strong>} items={rows.adapters}
      columnDefinitions={columns.slice(0, 4)} />
    Rates use two consecutive samples, five seconds apart. Device rows appear only when Proxmox reports them.
    Guest totals include device activity. A dash means the measurement is unavailable.
  </SpaceBetween>;
}

function Membership({ report, paused }) {
  const cluster = report.status?.find(r => r.type === "cluster");
  const ok = cluster?.quorate;
  const members = clusterMembers(report);
  return <SpaceBetween size="s">
    <Alert type={ok === 1 ? "success" : ok === 0 ? "error" : "warning"}
      header={(cluster?.name || "Cluster") + " · " + (ok === 1 ? "Quorate" : ok === 0 ? "No quorum" : "Quorum unknown")}>
      {paused ? "Paused" : "Live · every 15 seconds"} · Checked at {date(report.checked)}
    </Alert>
    {(!report.members || !report.status) && <Alert type="warning">Incomplete membership data. Check the cluster before making changes.</Alert>}
    <strong>Members · {cluster?.nodes ?? "unknown"} reported · Configuration version {cluster?.version ?? "unknown"}</strong>
    <Records rows={members} />
    <div>Configured votes do not establish current voting power. Status requires a matching node ID and name.</div>
    <strong>Quorum device</strong>
    {report.device ? Object.keys(report.device).length ? <Records rows={[report.device]} /> : "No device reported." :
      <Alert type="warning">Quorum device status unavailable.</Alert>}
    <strong>Corosync transport</strong>
    {report.transport ? <Records rows={[report.transport]} /> : <Alert type="warning">Transport details unavailable.</Alert>}
    <Link href="#migrations">Check guest migrations</Link>
  </SpaceBetween>;
}

function Identities({ view, report }) {
  const [selected, select] = useState("");
  const rows = identityRows(view, report);
  const type = { users: "user", tokens: "token", usergroups: "group" }[view];
  const direct = report.assignments?.filter(a => a.type === type && a.ugid === selected);
  return <SpaceBetween size="s">
    <div>Visible to Nash Cloud at {date(report.checked)}. Select an identity to inspect direct assignments.
      These counts exclude inherited access and do not establish effective privileges.</div>
    {view === "tokens" && <div>With privilege separation off, the token uses its owner’s privileges. Zero direct assignments does not mean zero access.</div>}
    {!report.assignments && <Alert type="warning">Assignments unavailable. Refresh to retry.</Alert>}
    {selected && direct && <>
      <strong>Direct assignments for {selected}</strong>
      <Button onClick={() => select("")}>Close assignments</Button>
      {direct.length ? <Permissions key={selected} rows={direct} cluster /> : "No visible direct assignments."}
    </>}
    {rows.length ? <Records rows={rows} pageSize={20} onSet={report.assignments ? select : null} /> : "No visible identities."}
  </SpaceBetween>;
}

function StoreReports({ stores, nodes, pools }) {
  const [reports, show] = useState(null);
  const [query, filter] = useState("");
  const [issues, limit] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    show(null);
    Promise.all(nodes.map(async ({ Host }) => {
      try {
        const response = await fetch("/inspect/host/" + encodeURIComponent(Host) + "/stores", { signal });
        if (response.status === 401) location.assign("/");
        const rows = await response.json();
        if (response.ok && Array.isArray(rows) && rows.every(r => typeof r?.storage === "string")) return [Host, rows];
      } catch { /* Preserve other hosts when one report fails. */ }
      return [Host, null];
    })).then(data => { if (!signal.aborted) show(data); });
    return () => controller.abort();
  }, [nodes]);
  const rows = reports ? storeReports(stores, reports) : [];
  return <SpaceBetween size="s">
    {!nodes.length && <Alert type="warning">Host inventory unavailable. Only configuration is shown.</Alert>}
    <ExpandableSection headerText="Configured storage definitions" defaultExpanded={!nodes.length}>
      <Records rows={stores} />
    </ExpandableSection>
    {!!nodes.length && <Table variant="embedded" wrapLines loading={!reports} loadingText="Checking host storage"
      header={<Header variant="h3" counter={reports ? "(" + rows.filter(r => r.Review).length + " to review)" : undefined}
        description="Shared capacity is repeated per host. A dash means no usable capacity was reported.">Storage by host</Header>}
      filter={<SpaceBetween size="xs">
        <TextFilter filteringAriaLabel="Filter storage by host" filteringPlaceholder="Find a host, pool, content type or status"
          filteringText={query} onChange={e => filter(e.detail.filteringText)} />
        <Checkbox checked={issues} onChange={e => limit(e.detail.checked)}>Needs review only</Checkbox>
      </SpaceBetween>}
      items={rows.filter(r => (!issues || r.Review) && Object.values(r).join(" ").toLowerCase().includes(query.toLowerCase()))}
      empty="No matching storage reports"
      columnDefinitions={[
        { header: "Pool", cell: r => {
          const host = r.Sharing === "Shared" ? "Shared" : r.Host;
          return pools.some(p => p.Pool === r.Pool && p.Host === host) ?
            <Link href={"#storage/" + encodeURIComponent(r.Pool + "|" + host) + "/" + encodeURIComponent(r.Host)}>{r.Pool}</Link> : r.Pool;
        } },
        ...["Host", "Expected", "Reported", "Review", "Type", "Sharing", "Content", "Free", "Used", "Capacity"]
          .map(key => ({ header: key, cell: r => r[key] || "—" })),
      ]} />}
  </SpaceBetween>;
}

function Roles({ roles }) {
  const [assignments, update] = useState();
  const [selected, select] = useState("");
  const [peer, compare] = useState("");
  const [only, differences] = useState(true);
  useEffect(() => {
    const controller = new AbortController();
    fetch("/cluster/permissions", { signal: controller.signal }).then(async response => {
      if (response.status === 401) return location.assign("/");
      const data = await response.json();
      if (!response.ok || !Array.isArray(data)) throw Error();
      if (!controller.signal.aborted) update(data);
    }).catch(() => { if (!controller.signal.aborted) update(null); });
    return () => controller.abort();
  }, []);
  const rows = roleRows(roles, assignments);
  const choices = roles.map(r => ({ value: r.roleid, label: r.roleid }));
  const direct = assignments?.filter(a => a.roleid === selected);
  const comparison = roleComparison(roles.find(r => r.roleid === selected), roles.find(r => r.roleid === peer));
  const visible = comparison?.filter(row => !only || row.Selected !== row.Comparison);
  return <SpaceBetween size="s">
    <div>Select a role to compare privileges and inspect its direct assignments. Role definitions alone do not establish effective access.</div>
    {assignments === undefined && <Spinner />}
    {assignments === null && <Alert type="warning">Assignments unavailable. Refresh to retry.</Alert>}
    {selected && <InlineDetails key={selected} title={selected} onClose={() => select("")} closeLabel="Close role">
      <SpaceBetween size="s">
      <div>Privileges · {rows.find(r => r.name === selected).Privileges}</div>
      <SpaceBetween direction="horizontal" size="s" alignItems="center">
        <Select ariaLabel="Compare role with" filteringType="auto" placeholder="Compare role with"
          options={choices.filter(o => o.value !== selected)} selectedOption={choices.find(o => o.value === peer) || null}
          onChange={e => compare(e.detail.selectedOption.value)} />
        {peer && <Checkbox checked={only} onChange={e => differences(e.detail.checked)}>Differences only</Checkbox>}
      </SpaceBetween>
      {peer && <><strong>Selected · {selected} / Comparison · {peer}</strong>
        {!visible ? <Alert type="warning">Privilege definition unavailable.</Alert> :
          visible.length ? <Records key={[selected, peer, only].join("/")} rows={visible} pageSize={15} /> :
          only ? "No privilege differences." : "Neither role lists privileges."}</>}
      {assignments === null && <Alert type="warning">Direct assignments unavailable.</Alert>}
      {direct && <><strong>Direct assignments for {selected} ({direct.length})</strong>
        {direct.length ? <AssignmentTable key={selected} rows={direct} /> : "No visible direct assignments."}</>}
      </SpaceBetween>
    </InlineDetails>}
    <Records rows={rows} pageSize={15} onSet={name => { select(name); compare(""); differences(true); }} />
  </SpaceBetween>;
}

function AssignmentTable({ rows }) {
  return <Records pageSize={20} rows={rows.map(r => ({ Path: r.path, Type: r.type, Identity: r.ugid, Role: r.roleid,
    Propagates: r.propagate === 1 ? "Yes" : r.propagate === 0 ? "No" : "Unknown" }))} />;
}

function Permissions({ rows, cluster }) {
  const [filters, setFilters] = useState({});
  const [roles, setRoles] = useState(null);
  useEffect(() => {
    const controller = new AbortController();
    fetch("/cluster/roles", { signal: controller.signal }).then(async response => {
      if (response.status === 401) return location.assign("/");
      if (!response.ok) throw Error();
      const data = await response.json();
      if (!controller.signal.aborted) setRoles(new Map(data.map(r => [r.roleid, r.privs])));
    }).catch(() => { if (!controller.signal.aborted) setRoles(false); });
    return () => controller.abort();
  }, []);
  const fields = { path: "Path", type: "Identity type", ugid: "Identity", roleid: "Role" };
  const matches = rows.filter(r => Object.entries(filters).every(([k, v]) => !v || r[k] === v));
  const rights = roles && roles.get(filters.roleid);
  return <SpaceBetween size="s">
    <SpaceBetween direction="horizontal" size="s">
      {Object.entries(fields).map(([key, label]) =>
        <Select key={key} ariaLabel={label} filteringType="auto"
          options={["", ...new Set(rows.map(r => r[key]).filter(Boolean).sort())]
            .map(value => ({ value, label: value || "All · " + label }))}
          selectedOption={{ value: filters[key] || "", label: filters[key] || "All · " + label }}
          onChange={e => setFilters({ ...filters, [key]: e.detail.selectedOption.value })} />)}
      <Button onClick={() => setFilters({})}>Clear filters</Button>
    </SpaceBetween>
    <strong>{matches.length} of {rows.length} visible assignments</strong>
    {roles === false && <Alert type="warning">Role definitions unavailable. Refresh to retry.</Alert>}
    {filters.roleid && roles && <Alert header={filters.roleid + " privileges"}>
      {rights == null ? "Role definition unavailable" : rights.split(",").join(", ") || "No privileges"}
    </Alert>}
    <AssignmentTable key={JSON.stringify(filters)} rows={matches} />
    {cluster ? "Select a role to inspect its privileges. " : "Includes direct assignments and propagating parent rules. "}
    Group membership, pools and overrides can change effective access.
  </SpaceBetween>;
}

function DiskHealth({ report, zfs }) {
  const state = zfs ? report.state : report.health;
  const healthy = zfs ? state === "ONLINE" && report.errors && report.rows.length > 0 &&
    report.rows.every(r => r.State === "ONLINE" && r.Read === 0 && r.Write === 0 && r.Checksum === 0) :
    ["PASSED", "OK"].includes(state);
  return <SpaceBetween size="s">
    <Alert type={healthy ? "success" : "warning"}
      header={(zfs ? report.name : report.device) + " · " + (state || "Unknown health")}>
      {zfs ? report.scan || "No scan summary available." : "SMART status reported by the drive. Raw attributes are vendor specific."}
    </Alert>
    {zfs && !report.errors && <Alert type="warning">Cannot confirm a clean data error report. Check Proxmox.</Alert>}
    {zfs && report.errors && <span>{report.errors}</span>}
    {report.notice && <Alert type="warning">{report.notice}</Alert>}
    {zfs && <span>Read, write and checksum columns show error counts. Position shows the hierarchy of pool members.</span>}
    {report.rows.length ? <Records rows={report.rows} /> : "No supported measurements returned."}
  </SpaceBetween>;
}

function Repositories({ report }) {
  const enabled = (value, fallback) => value == null ? fallback : Number(value) ? "Enabled" : "Disabled";
  return <SpaceBetween size="s">
    <strong>Subscription · {report.subscription === "notfound" ? "None found" : report.subscription || "Unavailable"}</strong>
    {!!(report.errors || report.warnings) && <Alert type="warning">
      Source file errors · {report.errors} · Warnings · {report.warnings}. Check Proxmox for the full messages.
    </Alert>}
    <strong>Configured sources</strong>
    <Records rows={report.rows.map(r => ({ ...r, Enabled: enabled(r.Enabled, "Unknown"),
      Types: r.Types.join(", "), Suites: r.Suites.join(", "), Components: r.Components.join(", ") }))} />
    <strong>Standard channels</strong>
    <Records rows={report.channels.map(r => ({ Channel: r.handle, Status: enabled(r.status, "Not configured") }))} />
  </SpaceBetween>;
}

function Packages({ rows, versions }) {
  const kernel = rows.find(r => r.RunningKernel)?.RunningKernel;
  return <SpaceBetween size="s">
    <strong>{rows.length} {versions ? "Proxmox package records" : "cached update entries"}{kernel && " · Running kernel " + kernel}</strong>
    <div>Refresh reads the existing package cache. It does not contact package mirrors.</div>
    {rows.length > 0 && <Records pageSize={15} rows={rows.map(r => ({
      Package: r.Package, Installed: r.OldVersion ?? "—", Candidate: r.Version ?? "—", Architecture: r.Arch,
      ...(versions ? { State: r.CurrentState } : { Origin: r.Origin, Section: r.Section, Priority: r.Priority }),
    }))} />}
  </SpaceBetween>;
}

function UpcomingJobs({ report }) {
  const [together, filter] = useState(false);
  const [page, turn] = useState(1);
  const [guest, choose] = useState(null);
  const guests = [...new Set(report.jobs.flatMap(j => j.guests || []))].sort((a, b) => a - b);
  const options = [{ label: "All guests", value: "" }, ...guests.map(id => ({ label: "VMID " + id, value: String(id) }))];
  const slots = scheduledStarts(guest?.value ? { ...report, jobs: report.jobs.filter(j => j.guests?.includes(Number(guest.value))) } : report);
  const matches = slots.filter(s => !together || s.both);
  const jobs = list => list.length ? <SpaceBetween size="xxs">{list.map(j =>
    <Link key={j.id} href={"#" + (j.kind === "backup" ? "jobs" : "replication") + "/" + encodeURIComponent(j.id)}>
      {j.id} · {j.schedule}
    </Link>)}</SpaceBetween> : "—";
  return <SpaceBetween size="s">
    <div>24 hours from {date(report.checked)} · {Intl.DateTimeFormat().resolvedOptions().timeZone}.
      Proxmox calendar times exclude retries, delays and job duration. Guest selections can change.</div>
    {report.warnings.length > 0 && <Alert type="warning" header="Partial schedule">{report.warnings.join(" ")}</Alert>}
    <Select ariaLabel="Scheduled guest" filteringType="auto" selectedOption={guest || options[0]} options={options}
      onChange={e => { choose(e.detail.selectedOption); turn(1); }} />
    {guest?.value && report.jobs.some(j => !j.guests) && <Alert>Guest filtering excludes jobs with unknown selections.</Alert>}
    <Checkbox checked={together} onChange={e => { filter(e.detail.checked); turn(1); }}>
      Only times with both backup and replication ({slots.filter(s => s.both).length})
    </Checkbox>
    <Table variant="embedded" wrapLines items={matches.slice((page - 1) * 10, page * 10)}
      empty="No matching starts in the available schedules."
      pagination={matches.length > 10 && <Pagination currentPageIndex={page} pagesCount={Math.ceil(matches.length / 10)}
        ariaLabels={{ nextPageLabel: "Next starts", previousPageLabel: "Previous starts", pageLabel: n => "Page " + n }}
        onChange={e => turn(e.detail.currentPageIndex)} />}
      columnDefinitions={[
        { id: "time", header: "Scheduled start", cell: s => date(s.time) },
        { id: "backup", header: "Backup", cell: s => jobs(s.backup) },
        { id: "replication", header: "Replication", cell: s => jobs(s.replication) },
        { id: "shared", header: "VMIDs in both", cell: s => !s.both ? "—" :
          <SpaceBetween size="xxs">{s.shared.map(id => <Link key={id} href={"#coverage/" + id}>{id}</Link>)}
            {s.unknown ? "Incomplete" : !s.shared.length && "None"}</SpaceBetween> },
      ]} />
  </SpaceBetween>;
}

function MappingChecks({ report, hosts, pci }) {
  const [query, filter] = useState("");
  const { mappings, checks, unavailable } = report;
  const flag = v => v === 1 || v === true ? "Yes" : v === 0 || v === false ? "No" : "—";
  return <SpaceBetween size="s">
    {!!unavailable.length && <Alert type="warning">Checks unavailable or configuration changed on {unavailable.join(", ")}. Refresh to retry.</Alert>}
    <Table variant="embedded" wrapLines items={mappings.filter(m => m.id.toLowerCase().includes(query.toLowerCase()))}
      empty={mappings.length ? "No matching IDs" : "No mappings visible to Nash Cloud."}
      filter={<TextFilter filteringAriaLabel="Filter mappings" filteringPlaceholder="Find a mapping ID"
        filteringText={query} onChange={e => filter(e.detail.filteringText)} />}
      columnDefinitions={[
        { id: "mapping", header: "Mapping ID", cell: r => r.id },
        ...(pci ? [{ id: "mdev", header: "Mediated devices", cell: r => flag(r.mdev) },
          { id: "live", header: "Live migration flag", cell: r => flag(r["live-migration-capable"]) }] : []),
        ...hosts.map(({ Host }) => ({ id: "host-" + Host, header: Host, cell: r => {
          const status = checks.find(c => c.host === Host && c.id === r.id)?.result || "Unavailable";
          return <StatusIndicator type={({ "No issues reported": "success", Error: "error", "Not mapped": "info" })[status] || "warning"}>
            {status}
          </StatusIndicator>;
        } })),
      ]} />
    Proxmox checks each host separately. These checks do not confirm device availability or authorize migration.
    Paths and detailed host errors stay in Proxmox.
  </SpaceBetween>;
}

function MediatedDevices({ device }) {
  const [types, show] = useState(null);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    async function read() {
      try {
        const response = await fetch("/inspect/host/" + encodeURIComponent(device.Host) +
          "/mdev?address=" + encodeURIComponent(device.Address), { signal });
        if (response.status === 401) return location.assign("/");
        if (!response.ok) throw Error();
        const data = await response.json();
        const [current] = pciRows([[device.Host, [data.device]]]);
        if (device.ID === "—" || current.Address !== device.Address || current.ID !== device.ID ||
            current.Subsystem !== device.Subsystem || !Array.isArray(data.types)) throw Error();
        if (!signal.aborted) show(data.types);
      } catch {
        if (!signal.aborted) show(false);
      }
    }
    read();
    return () => controller.abort();
  }, [device]);
  return <SpaceBetween size="xs">
    <strong>Mediated device types · {device.Host} · {device.Address}</strong>
    {types === null ? <Spinner /> : !types ? <Alert type="warning">Device changed or unavailable. Refresh the PCI inventory.</Alert> :
      !types.length ? "No mediated device types reported." :
      <Table variant="embedded" wrapLines items={types} columnDefinitions={[
        { id: "type", header: "Profile", cell: r => r.type },
        { id: "name", header: "Name", cell: r => r.name || "—" },
        { id: "count", header: "Available instances", cell: r => r.available ?? "—" },
      ]} />}
  </SpaceBetween>;
}

function PciDevices({ rows }) {
  const [group, select] = useState(null);
  const [device, inspect] = useState(null);
  const visible = group ? rows.filter(r => r.Host === group.Host && r.IOMMU === group.IOMMU) : rows;
  return <SpaceBetween size="s">
    <div>{visible.length} PCI functions · Select an address to see mediated device profiles or an IOMMU group to inspect its members on that host.
      Matching IDs across hosts do not establish passthrough or migration compatibility.</div>
    {device && <MediatedDevices key={device.Host + "/" + device.Address} device={device} />}
    {group && <Button onClick={() => { inspect(null); select(null); }}>Show all devices</Button>}
    {!!visible.length && <Records key={group ? "group" : "all"} rows={visible} pageSize={12} onDevice={inspect} onGroup={r => { inspect(null); select(r); }} />}
    <Link href="#pci">PCI mappings</Link>
  </SpaceBetween>;
}

function LiveHosts({ host, nodes, view }) {
  const pci = view === "pci";
  const [all, compare] = useState(false);
  const [paused, pause] = useState(false);
  const [version, refresh] = useState(0);
  const [report, show] = useState(null);
  const hosts = (all ? nodes.map(n => n.Host).sort() : [host]).join(",");
  useEffect(() => {
    if (paused) return;
    const controller = new AbortController();
    let timer;
    async function read() {
      const reports = await Promise.all(hosts.split(",").map(async name => {
        try {
          const res = await fetch("/inspect/host/" + encodeURIComponent(name) + "/" + view, { signal: controller.signal });
          if (res.status === 401) location.assign("/");
          const rows = res.ok && await res.json();
          if (Array.isArray(rows) && (view === "runtime" ? rows.length === 1 && rows[0]?.uptime != null : rows.every(r => typeof (pci ? r?.id : r?.name) === "string"))) return [name, rows];
        } catch { /* Show unavailable hosts separately. */ }
        return [name, null];
      }));
      if (controller.signal.aborted) return;
      const time = new Date().toLocaleTimeString();
      show(previous => {
        if (pci) return { hosts, time, version, rows: pciRows(reports),
          unavailable: reports.filter(([, rows]) => !rows).map(([name]) => name) };
        if (view === "runtime") {
          const available = reports.filter(([, rows]) => rows).map(([name, rows]) => [name, hostSummary(rows[0])]);
          return { hosts, time, unavailable: reports.filter(([, rows]) => !rows).map(([name]) => name),
            rows: Object.keys(available[0]?.[1] || {}).map(key => ({
              "Host metric": key, ...Object.fromEntries(available.map(([name, values]) => [name, values[key] ?? "—"])),
            })) };
        }
        const last = previous?.hosts === hosts ? previous : null;
        const status = serviceStatus(reports, last?.rows, time);
        return { ...status, hosts, time, changes: [...status.changes, ...(last?.changes || [])].slice(0, 50) };
      });
      if (!pci) timer = setTimeout(read, 5000);
    }
    read();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [hosts, paused, version, view, pci]);
  const current = report?.hosts === hosts ? report : null;
  const count = label => current.rows.filter(r => r.Status === label).length;
  return <SpaceBetween size="s">
    <SpaceBetween direction="horizontal" size="s">
      {!pci && <Button disabled={!current} onClick={() => pause(!paused)}>{paused ? "Resume updates" : "Pause updates"}</Button>}
      <Button disabled={paused} iconName="refresh" onClick={() => refresh(v => v + 1)}>Refresh</Button>
      {nodes.length > 1 && <Checkbox checked={all} onChange={e => { pause(false); compare(e.detail.checked); }}>Compare hosts</Checkbox>}
    </SpaceBetween>
    {!current ? <Spinner /> : <>
      {!!current.unavailable.length && <Alert type="warning">{pci ? "PCI inventory" : view === "runtime" ? "Runtime" : "Service status"} unavailable on {current.unavailable.join(", ")}. {pci ? "Refresh to retry." : paused ? "Updates paused." : "Retrying."}</Alert>}
      <div>{pci ? "Inventory" : paused ? "Paused" : "Live · every 5 seconds"} · Checked at {current.time}</div>
      {pci ? <PciDevices key={hosts + "/" + current.version} rows={current.rows} /> : view === "runtime" ? <>
        <div>Available memory includes reclaimable memory. Free memory is currently unused.</div>
        {!!current.rows.length && <Records rows={current.rows} />}
      </> : <>
      {!!current.rows.length && <>
        <div>{current.rows.length} entries · {count("running")} running · {count("Failed")} failed · {count("Enabled but inactive")} enabled but inactive · {count("Not installed")} not installed</div>
        <Records rows={current.rows} />
      </>}
      <strong>Observed changes</strong>
      <div>Latest 50 changes between successful samples in this view. Short transitions can be missed.</div>
      {current.changes.length ? <Records rows={current.changes} /> : "No changes observed."}
      </>}
    </>}
  </SpaceBetween>;
}

function Processors({ report, vm }) {
  const [only, filter] = useState(false);
  const { hardware, configured, flags, models, differences } = processorRows(report);
  const missing = report.hosts.filter(h => !h.flags || !h.model || (vm && !h.models?.length));
  return <SpaceBetween size="s">
    <Header variant="h3">Guest settings</Header>
    {configured === "host" && <Alert type="warning">Host CPU passthrough exposes host-specific features. Nash Cloud requires an offline move for this VM.</Alert>}
    {Object.entries(report.pins).map(([label, value]) => <div key={label}><strong>{label}</strong> · {value}</div>)}
    {!!Object.keys(report.pins).length && <Alert>Pinning is from the current configuration. Check online CPU IDs and NUMA placement on each host before moving.</Alert>}
    <GuestOptions rows={report.settings} />
    <Header variant="h3" description="Current host readings. Available memory can include reclaimable memory. These checks do not establish migration compatibility.">Host comparison</Header>
    {!!missing.length && <Alert type="warning">Incomplete processor inventory on {missing.map(h => h.host).join(", ")}. Refresh to retry.</Alert>}
    <Records pageSize={10} rows={hardware} />
    <ExpandableSection headerText={"Host CPU flags (" + flags.length + ")"}>
      <SpaceBetween size="s">
        <Checkbox checked={only} onChange={e => filter(e.detail.checked)}>Differences between reporting hosts ({differences.length})</Checkbox>
        <Records key={String(only)} pageSize={12} rows={only ? flags.filter(r => differences.includes(r["CPU flag"])) : flags} />
      </SpaceBetween>
    </ExpandableSection>
    {vm && <ExpandableSection headerText={"QEMU CPU models (" + models.length + ")"}>
      <div>Configured model · {configured || "Not specified"}. Listed models can still require hardware features. Abstract models are listed for reference.</div>
      <Records pageSize={12} rows={models} />
    </ExpandableSection>}
  </SpaceBetween>;
}

function GuestNetwork({ guest, rows, hosts, live }) {
  const [only, limit] = useState(false);
  const [check, expand] = useState(false);
  const [addresses, report] = useState(null);
  const { adapters, fields } = adapterSettings(guest, rows);
  useEffect(() => {
    if (!live) return;
    const controller = new AbortController();
    const { signal } = controller;
    async function read() {
      try {
        const res = await fetch("/inspect/guest/" + guest.ID + "/interfaces?node=" + encodeURIComponent(guest.Host), { signal });
        if (res.status === 401) return location.assign("/");
        if (!res.ok) throw Error();
        const data = await res.json();
        if (!Array.isArray(data)) throw Error();
        if (!signal.aborted) report(data);
      } catch { if (!signal.aborted) report(false); }
    }
    read();
    return () => controller.abort();
  }, [live, guest.ID, guest.Host]);
  return <SpaceBetween size="s">
    <Table variant="embedded" wrapLines items={fields.filter(f => !only || f.changed)}
      empty={only ? "No pending adapter changes." : "No adapter settings reported."}
      filter={<Checkbox checked={only} onChange={e => limit(e.detail.checked)}>Pending changes only</Checkbox>}
      columnDefinitions={[
        { id: "adapter", header: "Device", cell: f => f.setting },
        { id: "field", header: "Setting", cell: f => f.changed ? <strong>{f.label}</strong> : f.label },
        { id: "current", header: "Current", cell: f => f.current },
        { id: "pending", header: "Pending", cell: f => f.pending },
      ]} />
    <div>Omitted means the pending configuration leaves out a previously reported setting. A dash means no value was reported.</div>
    {!!adapters.length && <ExpandableSection headerText="Check current and pending bridges" expanded={check}
      onChange={e => expand(e.detail.expanded)}>
      {check && <BridgeChecks hosts={hosts} adapters={adapters} />}
    </ExpandableSection>}
    {live && <>
      <Header variant="h3" description="Matched by unique current adapter MAC. Pending settings and Cloud-Init addresses are excluded.">Guest-reported addresses</Header>
      {addresses === false ? <Alert type="warning">Live addresses unavailable. Check the guest and refresh this view.</Alert> :
        !addresses ? <Spinner /> : !addresses.length ? "No interfaces reported." :
          <Records pageSize={10} rows={reportedAddresses(guest, addresses, adapters.filter(a => a.State === "Current"))} />}
    </>}
    <ExpandableSection headerText="Network records"><Records rows={rows} /></ExpandableSection>
  </SpaceBetween>;
}

function GuestOptions({ rows }) {
  const [changes, filter] = useState(false);
  const pending = rows.filter(r => Number(r.delete) || r.pending != null);
  return <SpaceBetween size="s">
    <Checkbox checked={changes} onChange={e => filter(e.detail.checked)}>Pending options only ({pending.length})</Checkbox>
    {changes && !pending.length ? "No pending options in this view." :
      <Records rows={guestOptions(changes ? pending : rows)} />}
  </SpaceBetween>;
}

function HostNetwork({ rows, host, nodes, adapters, errors }) {
  const [name, select] = useState("");
  const current = rows.find(r => r.iface === name);
  const paths = hostNetwork(rows, adapters, host);
  const selected = paths.find(r => r.name === name);
  const incomplete = errors.some(e => e === "/cluster/resources" ||
    (e.startsWith("/nodes/" + host + "/") && e.endsWith("/config")));
  const missing = adapters.filter(a => a.Host === host && !rows.some(r => r.iface === a.Bridge));
  return <SpaceBetween size="s">
    <div>Follow configured paths from VLANs through bridges and bonds. Active reflects the host interface flag. It does not verify connectivity.</div>
    <div>Counts include configured guest adapters on this host, including disconnected adapters and paths through bonds. Select an interface to compare bridges across hosts.</div>
    {incomplete && <Alert type="warning">Guest configuration reads failed. Adapter and guest counts may be incomplete.</Alert>}
    {!!missing.length && <Alert type="warning">Adapters without a matching host interface ({missing.length}). <Link href="#bridges">Review bridge checks</Link></Alert>}
    {current && <><strong>Interface settings · {name}</strong>
      <Button onClick={() => select("")}>All interfaces</Button>
      <div>Guests ({selected.Guests}) · Configured adapters via {name} ({selected.Adapters})</div>
      {!!selected.Adapters && <BridgeChecks key={name} adapters={selected.members} hosts={nodes} source={host} interfaces={rows} />}
      <Records key={name} rows={Object.entries(current).map(([Field, Value]) => ({ Field, Value }))} /></>}
    <Records rows={paths.map(({ members, ...row }) => row)} onSet={select} />
  </SpaceBetween>;
}

function Records({ rows, onDevice, onTask, onSet, pageSize, inspect, onGroup }) {
  const [page, turn] = useState(1);
  const [query, filter] = useState("");
  let keys = [...new Set(rows.flatMap(Object.keys))];
  if (inspect) keys = keys.filter(k => k !== "ref");
  if (!keys.length) return "No entries or explicit overrides.";
  if (!onTask && !inspect && !onSet && !onDevice && !onGroup && !pageSize && rows.length === 1 && keys.length > 4) {
    rows = keys.map(key => ({ Field: key, Value: display(key, rows[0][key]) }));
    keys = ["Field", "Value"];
  }
  const matches = rows.filter(r => Object.values(r).join(" ").toLowerCase().includes(query.toLowerCase()));
  const pages = pageSize ? Math.ceil(matches.length / pageSize) : 1;
  const visible = pageSize ? matches.slice((page - 1) * pageSize, page * pageSize) : matches;
  return <Table variant="embedded" wrapLines items={visible} empty="No matches"
    pagination={pages > 1 && <Pagination currentPageIndex={page} pagesCount={pages}
      ariaLabels={{ nextPageLabel: "Next page", previousPageLabel: "Previous page", pageLabel: n => "Page " + n }}
      onChange={e => turn(e.detail.currentPageIndex)} />}
    filter={<TextFilter filteringText={query} filteringAriaLabel="Filter records" filteringPlaceholder="Filter records"
      onChange={e => { turn(1); filter(e.detail.filteringText); }} />} columnDefinitions={keys.map(key => ({
    id: key, header: key, cell: row => onTask && key === "Task" ?
      <Button variant="inline-link" ariaLabel={"Follow " + row.Task + " on " + row.Host + " at " + row.Started}
        onClick={() => onTask(row)}>{row.Task}</Button> :
      inspect && (key === "name" || (key === "devpath" && row.ref)) ?
      <Button variant="inline-link" onClick={() => inspect(row.ref || row.name)}>{row[key]}</Button> :
      onDevice && key === "Address" && row.ID !== "—" ?
      <Button variant="inline-link" ariaLabel={"Profiles for " + row.Address + " on " + row.Host} onClick={() => onDevice(row)}>{row.Address}</Button> :
      onGroup && key === "IOMMU" && row.IOMMU != null ?
      <Button variant="inline-link" ariaLabel={"Group " + row.IOMMU + " on " + row.Host} onClick={() => onGroup(row)}>{row.IOMMU}</Button> :
      key === "poolid" && row.poolid ?
      <Link href={"#instances?Pool=" + encodeURIComponent(row.poolid)}>{row.poolid}</Link> :
      onSet && key === "name" ?
      <Button variant="inline-link" onClick={() => onSet(row.name)}>{row.name}</Button> : display(key, row[key]),
  }))} />;
}

function RecoveryImpact({ guest, source, report, backups }) {
  const details = snapshotImpact(guest, source, report, backups);
  if (!details) return <Alert type="warning">The guest or snapshot changed. Refresh inventory and select it again.</Alert>;
  return <SpaceBetween size="s">
    <Header variant="h3">{guest.Name} ({guest.ID}) · Current state → {source.name} · {date(source.created)}</Header>
    <Alert type="warning" header="Read-only review">
      Returning to a snapshot can discard newer writes, even when volume IDs match.
      {report.status === "running" && " The guest is running. Plan for downtime."}
      {report.memory && " This snapshot also contains saved memory and device state."}
      {report.ha && " Check HA placement and the requested state before recovery."}
      {report.locked && " The guest is locked."}
    </Alert>
    <div>Guest state · {report.status} · Pending settings · {report.pending} · Newer Mnemosyne backups · {report.newer}</div>
    {report.verified ? <div>Latest verified backup after the snapshot · {details.archive ?
      <Link href={details.archive}>{date(report.verified)}</Link> : date(report.verified)}</div> :
      <Alert type="warning">No newer backup with a successful verification was reported.</Alert>}
    <div>Backup matching uses guest ID and type. Verification does not establish that a restore will succeed.</div>
    <Table variant="embedded" wrapLines header={<strong>Disk attachments</strong>} items={report.disks}
      empty="No comparable disk attachments reported."
      columnDefinitions={[
        { id: "device", header: "Device", cell: r => r.device },
        { id: "current", header: "Current", cell: r => r.current },
        { id: "snapshot", header: "Snapshot", cell: r => r.snapshot },
        { id: "size", header: "Configured size", cell: r => (r.currentSize || "—") + " → " + (r.snapshotSize || "—") },
        { id: "change", header: "Comparison", cell: r => r.change },
        { id: "storage", header: "Snapshot storage on " + guest.Host, cell: r => r.check },
      ]} />
    <div>Attachment references cannot establish snapshot coverage. Check bind mounts and external storage separately.</div>
    <Table variant="embedded" wrapLines header={<strong>Network adapters</strong>} items={report.networks}
      empty="No network adapters reported." columnDefinitions={[
        { id: "device", header: "Adapter", cell: r => r.device },
        { id: "changes", header: "Changed settings", cell: r => r.change },
        { id: "check", header: "Snapshot network on " + guest.Host, cell: r => r.check },
      ]} />
    <div>Review changed addresses, firewall flags and VLANs before recovery. Bridge checks cannot verify traffic flow.</div>
    {details.command && <CopyToClipboard variant="inline" wrapText textToCopy={details.command}
      copyButtonAriaLabel="Copy recovery check" copySuccessText="Command copied" copyErrorText="Select and copy the command manually" />}
  </SpaceBetween>;
}

function SnapshotDiff({ rows, source, peer, changed }) {
  const changes = rows.filter(r => r.Change !== "Unchanged");
  const target = peer ? peer.name + " · " + date(peer.created) : "Current settings";
  if (!source) return <Alert type="warning">Refresh the snapshot inventory.</Alert>;
  return <SpaceBetween size="s">
    <strong>{source.name} · {date(source.created)} → {target}</strong>
    {rows.length ? <>{changes.length} of {rows.length} settings differ
      {(!changed || changes.length > 0) && <Records rows={changed ? changes : rows} />}</> :
      "No comparable settings returned."}
  </SpaceBetween>;
}

function SnapshotTree({ rows, guest, managed, inventory, backups }) {
  const id = guest.ID;
  const [expanded, expand] = useState(rows);
  const [name, select] = useState(null);
  const selected = snapshotMatch(guest, rows.find(r => r.name === name), inventory);
  const [flat, toggle] = useState(false);
  const tree = snapshotTree(rows);
  if (!tree) return <SpaceBetween size="s">
    <Alert type="warning">Incomplete snapshot ancestry. Refresh before relying on parent relationships.</Alert>
    <Records rows={rows} />
  </SpaceBetween>;
  const label = r => r.name === "current" ? "Current state" : r.name;
  return <SpaceBetween size="s">
    <Button onClick={() => toggle(!flat)}>{flat ? "Show tree" : "Search records"}</Button>
    {flat ? <Records rows={rows} /> : <Table variant="embedded" wrapLines items={tree.roots} trackBy="name"
      ariaLabels={{ expandButtonLabel: r => "Expand " + label(r), collapseButtonLabel: r => "Collapse " + label(r) }}
      expandableRows={{
        getItemChildren: r => tree.children.get(r.name),
        isItemExpandable: r => tree.children.get(r.name).length > 0,
        expandedItems: expanded,
        onExpandableItemToggle: ({ detail }) => expand(old => detail.expanded ?
          [...old, detail.item] : old.filter(r => r.name !== detail.item.name)),
      }}
      columnDefinitions={[
        { id: "name", header: "Snapshot", cell: r => r.name === "current" ? <strong>Current state</strong> : r.name },
        { id: "time", header: "Created", cell: r => date(r.snaptime) },
        { id: "state", header: "State", cell: r => r.name === "current" ? "Current" : r.snapstate || "Available" },
        { id: "contents", header: "Contents", cell: r => r.name === "current" ? "—" : Number(r.vmstate) ? "Disk and memory" : "Disk only" },
        ...(managed && !guest.Lock ? [{ id: "delete", header: "Deletion", cell: r =>
          snapshotMatch(guest, r, inventory) ? <Link href={deletionLink(guest, r.name, r.snaptime)}>Review deletion</Link> : "—" }] : []),
        { id: "compare", header: "Settings", cell: r => {
          if (r.name === "current" || r.snapstate) return "—";
          const match = snapshotMatch(guest, r, inventory);
          return match ? <Button variant="inline-link" ariaLabel={selected === match ? "Close comparison for " + r.name : "Compare " + r.name + " with current settings"}
            onClick={() => select(selected === match ? null : r.name)}>{selected === match ? "Close" : "Compare"}</Button> : "Refresh inventory";
        } },
      ]} />}
    {selected && <ResourceDetails key={selected.name} item={{ ID: id, Snapshot: selected.name, Host: selected.node }}
      snapshots={inventory} instance={guest} managed={managed} backups={backups} initiallyOpen />}
  </SpaceBetween>;
}

export default function ResourceDetails({ nodes = [], pools = [], adapters = [], errors = [], item = {}, instance, cluster, managed, pool, backups = [], snapshots = [], initiallyOpen = false, startup = false }) {
  const snapshot = item.Snapshot;
  const [peer, compare] = useState(null);
  const [changed, differences] = useState(false);
  const points = snapshot ? snapshots.filter(s => s.vmid === item.ID && s.node === item.Host && !s.state) : [];
  const source = points.find(s => s.name === snapshot);
  const guest = !!item.Type || !!snapshot;
  const views = pool ? options({ runtime: "Pool status",
    ...(pool.Type === "pbs" && pool.Content?.split(",").includes("backup") && { backups: "Backup contents" }), history: "Capacity history", permissions: common.permissions, effective: common.effective }) : snapshot ? options({ compare: "Compare settings" }) : options({ ...common, ...(guest ? guestViews : hostViews),
    ...(guest && { hardware: item.Type === "VM" ? "Boot order and devices" : "Device access and custom mounts" }),
    ...(item.Type === "VM" && { cloudinit: "Cloud-Init" }),
    ...(guest && managed && item.State === "running" && { io: "Live disk and network I/O" }),
    ...(guest && managed && { "firewall-log": "Firewall log" }),
    ...(guest && (managed || item.Type === "LXC") && item.State === "running" && { interfaces: "Live addresses" }),
    ...(managed && item.Type === "VM" && item.State === "running" && { os: "Guest OS", filesystems: "Guest filesystems" }) });
  const [view, select] = useState((startup && views.find(o => o.value === "startup")) || views[0]);
  const [page, turn] = useState(0);
  const choices = pool ? options({ utilization: "Utilization", used: "Used space", total: "Capacity" }) : options({ ...metrics, ...(guest ? { disk: "Disk I/O",
    ...(item.Type === "LXC" ? { diskUsage: "Root disk usage" } : { memhost: "Host memory used" }) } :
    { iowait: "I/O wait", loadavg: "Load average", root: "Root disk usage", swap: "Swap usage", arcsize: "ZFS ARC" }), ...pressureMetrics });
  const [metric, plot] = useState(overview);
  const [liveMetric, plotLive] = useState(options(metrics)[0]);
  const [aggregate, summarize] = useState(aggregates[0]);
  const [period, range] = useState(periods[0]);
  const [open, expand] = useState(startup || initiallyOpen || !!cluster || !!pool);
  const [version, refresh] = useState(0);
  const [result, update] = useState(null);
  const impact = snapshot && view.value === "snapshot-impact";
  const io = view.value === "io";
  const runtime = guest && !cluster && !pool && view.value === "runtime";
  const quorum = cluster === "quorum";
  const [paused, pause] = useState(false);
  const firewall = view.value === "firewall-log";
  const liveHosts = !cluster && !pool && !guest && ["services", "runtime", "pci"].includes(view.value);
  const archive = !cluster && view.value === "archive";
  const selfUpdating = firewall || liveHosts || archive;
  const tasks = view.value === "tasks";
  const history = view.value === "history";
  const [device, inspect] = useState("");
  const devices = !cluster && ["drives", "zfs"].includes(view.value);
  const [setName, chooseSet] = useState("");
  const sets = (cluster || view.value) === "ipsets";
  const mappings = ["pci", "usb", "directories"].includes(cluster);
  const notifications = ["targets", "matchers"].includes(cluster);
  const endpoint = pool ? "/inspect/storage/" + encodeURIComponent(pool.Pool) + "/" + view.value +
    "?node=" + encodeURIComponent(pool.Host) + (history ? "&period=" + period.value + "&cf=" + aggregate.value : "") :
    cluster ? "/cluster/" + (notifications ? "notifications" : quorum ? "membership" : cluster) : "/inspect/" + (guest ? "guest/" + item.ID : "host/" + encodeURIComponent(item.Host)) +
    "/" + view.value + (guest && ["processors", "disks", "network", "interfaces", "snapshots"].includes(view.value) ? "?node=" + encodeURIComponent(item.Host) : snapshot ? "?snapshot=" + encodeURIComponent(snapshot) +
      "&created=" + source?.created + (peer && !impact ? "&against=" + encodeURIComponent(peer.name) + "&at=" + peer.created : "") : history ? "?period=" + period.value + "&cf=" + aggregate.value : tasks ? "?page=" + page : "");
  const name = cluster === "groups" ? item.Group : sets && setName;
  const url = mappings ? endpoint + "?checks=1" : devices && device ? endpoint + "?detail=" + encodeURIComponent(device) : name ? endpoint + "?name=" + encodeURIComponent(name) : endpoint;
  useEffect(() => {
    if (!open || selfUpdating || ((io || quorum || runtime) && paused)) return;
    const controller = new AbortController();
    let timer, previous;
    async function load() {
      try {
        const response = await fetch(url, { signal: controller.signal });
        if (response.status === 401) return location.assign("/");
        const rows = await response.json();
        if (!response.ok) {
          if (!controller.signal.aborted) update({ url, error: true, message: rows.error });
          return;
        }
        if (controller.signal.aborted) return;
        if (runtime) previous = runtimeSample(item, rows[0], previous);
        update({ url, rows: runtime ? previous : io ? guestIO(item, rows, previous) : rows });
        if (io) previous = rows;
        if (runtime || history || io) timer = setTimeout(load, history ? 60000 : 5000);
      } catch {
        if (!controller.signal.aborted) update({ url, error: true });
      } finally {
        if (quorum && !controller.signal.aborted) timer = setTimeout(load, 15000);
      }
    }
    update(null);
    load();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [open, url, version, selfUpdating, io, runtime, quorum, paused, item.Name, item.Host, item.Type]);
  const content = <SpaceBetween size="s">
      <SpaceBetween direction="horizontal" size="s">
        {!cluster && !snapshot && <Select ariaLabel="Resource view" options={views} selectedOption={view}
          onChange={e => { turn(0); pause(false); inspect(""); chooseSet(""); select(e.detail.selectedOption); }} />}
        {snapshot && managed && source && !peer && <Button onClick={() =>
          select(impact ? views[0] : { value: "snapshot-impact" })}>{impact ? "Compare settings" : "Review recovery impact"}</Button>}
        {snapshot && !impact && <>
          <Select ariaLabel="Compare snapshot with" filteringType="auto"
            selectedOption={peer || { label: "Current settings", value: "" }}
            options={[{ label: "Current settings", value: "" }, ...points.filter(s => s.name !== snapshot)
              .map(s => ({ label: s.name, value: s.name, name: s.name, created: s.created, description: date(s.created) }))]}
            onChange={e => compare(e.detail.selectedOption.value ? e.detail.selectedOption : null)} />
          <Checkbox checked={changed} onChange={e => differences(e.detail.checked)}>Changes only</Checkbox>
        </>}
        {devices && device && <Button onClick={() => inspect("")}>{view.value === "zfs" ? "All pools" : "All disks"}</Button>}
        {sets && setName && <Button onClick={() => chooseSet("")}>All IP sets</Button>}
        {history && <Select ariaLabel="Time range" options={periods} selectedOption={period}
          onChange={e => range(e.detail.selectedOption)} />}
        {history && <Select ariaLabel="Sample statistic" options={aggregates} selectedOption={aggregate}
          onChange={e => summarize(e.detail.selectedOption)} />}
        {history && <Select ariaLabel="Metric" options={[overview, ...choices]} selectedOption={metric}
          onChange={e => plot(e.detail.selectedOption)} />}
        {(io || quorum || runtime) && result?.url === url && !result.error && <Button onClick={() => pause(!paused)}>
          {paused ? "Resume updates" : "Pause updates"}
        </Button>}
        {!selfUpdating && !paused && <Button iconName="refresh" ariaLabel="Reload resource" onClick={() => refresh(v => v + 1)}>Refresh</Button>}
      </SpaceBetween>
      {sets && setName && <strong>Members of {setName}</strong>}
      {cluster === "groups" && <strong>Rules in {item.Group}</strong>}
      {archive ? (open && <ActivityArchive hosts={nodes} scope={guest ? { vmid: item.ID } : { host: item.Host }}>
        {rows => <TaskOutput rows={rows} backups={backups} />}
      </ActivityArchive>) : liveHosts ? (open && <LiveHosts key={view.value} view={view.value} host={item.Host} nodes={nodes} />) :
        firewall ? (open && <EventLog key={url} url={url} />) : result?.url !== url ? <Spinner /> : result.error ?
        <Alert type="error">{result.message || (impact ? "Recovery review unavailable. Refresh inventory and check the guest, snapshot and Mnemosyne." : snapshot ? "Snapshot comparison unavailable. Refresh inventory and reselect both settings." : "Cannot read this view. Check placement and permissions. Refresh the inventory if the resource moved.")}</Alert> :
        pool && view.value === "backups" ? <SpaceBetween size="s">
          <div>{result.rows.length} backups visible through {pool.Host} on {pool.Pool}. Permissions can limit this list.
            A dash means no verification result was reported.</div>
          {result.rows.length > 0 && <Records pageSize={10} rows={result.rows.map(r => ({
            ID: r.vmid, Format: r.format, Created: date(r.ctime), Size: gib(r.size),
            Protected: r.protected ? "Yes" : "No", Verification: r.verification, Volume: r.volid,
          }))} />}
        </SpaceBetween> :
        cluster === "schedules" ? <UpcomingJobs report={result.rows} /> :
        quorum ? <Membership report={result.rows} paused={paused} /> :
        cluster === "options" ? <SpaceBetween size="s">
          <div>Selected cluster settings. A dash means Proxmox did not report a value. Defaults and per-job overrides can still apply.</div>
          <Records rows={result.rows} />
          <Link href="#migrations">Check guest migrations</Link>
        </SpaceBetween> :
        view.value === "repositories" ? <Repositories report={result.rows} /> :
        ["updates", "versions"].includes(view.value) ? <Packages key={url} rows={result.rows} versions={view.value === "versions"} /> :
        devices && device ? <DiskHealth report={result.rows} zfs={view.value === "zfs"} /> :
        impact ? <RecoveryImpact guest={instance} source={source} report={result.rows} backups={backups} /> :
        snapshot ? <SnapshotDiff key={url} rows={result.rows} source={source} peer={peer} changed={changed} /> :
        guest && view.value === "processors" ? <Processors report={result.rows} vm={item.Type === "VM"} /> :
        guest && view.value === "network" ? <GuestNetwork key={url} guest={item} rows={result.rows} hosts={nodes}
          live={views.some(v => v.value === "interfaces")} /> :
        guest && view.value === "disks" ? <SpaceBetween size="s">
          <DiskSettings key={"settings:" + url} rows={result.rows} />
          <Records key={url} rows={result.rows} />
        </SpaceBetween> :
        guest && view.value === "settings" ? <GuestOptions key={url} rows={result.rows} /> :
        !guest && view.value === "network" ? <HostNetwork key={url} rows={result.rows} host={item.Host} nodes={nodes} adapters={adapters} errors={errors} /> :
        runtime ? <GuestRuntime report={result.rows} paused={paused} metric={liveMetric} select={plotLive} /> :
        io ? <DeviceIO rows={result.rows} /> :
        cluster === "stores" ? <StoreReports stores={result.rows} nodes={nodes} pools={pools} /> :
        notifications ? <NotificationRoutes report={result.rows} byTarget={cluster === "targets"} /> :
        mappings ? <MappingChecks report={result.rows} hosts={nodes} pci={cluster === "pci"} /> :
        cluster === "roles" ? <Roles roles={result.rows} /> :
        ["users", "usergroups", "tokens"].includes(cluster) ? <Identities key={url} view={cluster} report={result.rows} /> :
        (cluster || view.value) === "permissions" ? <Permissions key={url} rows={result.rows} cluster={cluster} /> :
        view.value === "rules" || cluster === "groups" || cluster === "firewall" ?
          <RuleTable key={url} scopes={[{ label: item.Group || item.Name || item.Host || "Datacenter",
            guest: guest ? item.ID : undefined, rules: result.rows }]} /> :
        view.value === "startup" ? <StartupOrder host={item.Host} data={result.rows} /> :
        view.value === "snapshots" ? <SnapshotTree rows={result.rows} guest={item} managed={managed} backups={backups} inventory={snapshots} /> :
        tasks ? <SpaceBetween size="s">
          <SpaceBetween direction="horizontal" size="s">
            <Button disabled={!page} onClick={() => turn(page - 1)}>Newer</Button>
            <Button disabled={!result.rows.more} onClick={() => turn(page + 1)}>Older</Button>
            <Button onClick={() => select(views.find(v => v.value === "archive"))}>Search task archive</Button>
            Page {page + 1} · Up to 50 tasks per host
          </SpaceBetween>
          {open && <TaskOutput key={url} rows={activityRows(result.rows.rows)} backups={backups} />}
        </SpaceBetween> :
        history ? <Performance choices={choices} plot={plot} metric={metric} data={result.rows} period={period.value} /> : <Records key={url} rows={result.rows} inspect={devices ? inspect : null} onSet={sets && !setName ? chooseSet : null} />}
      {devices && !device && (view.value === "zfs" ? "Select a pool for scan results and member errors." : "Select a linked disk to inspect SMART measurements.")}
      {snapshot && !impact && "Only selected settings and device options are compared. Pending changes and file contents are excluded."}
      {guest && view.value === "firewall" && "Only explicitly configured flags and policies are shown. Pending adapter settings have not taken effect. This view does not test traffic flow."}
      {sets && setName && "Entries with nomatch set to 1 exclude the listed address or range."}
      {view.value === "effective" && "Proxmox grants these privileges to the dashboard token at this path. Propagation controls inheritance by children. Guest safeguards and approvals still apply."}
      {guest && view.value === "network" && "Guest configuration and pending changes. VM ipconfig entries are cloud-init settings. Use Live addresses for guest-reported values."}
      {view.value === "hardware" && (item.Type === "VM" ?
        "Explicit boot priorities and additional devices. See Disks and mount points or Network adapters for device settings." :
        "Device passthrough and current raw mount and access rules. Host paths are hidden. See Disks and mount points for managed volumes.")}
      {view.value === "cloudinit" && "Proxmox reports image settings and pending changes. An empty list does not confirm drive attachment. Login details, keys and custom snippets are hidden."}
      {view.value === "disks" && "Current and pending disk settings. Host paths are hidden. Absent flags use Proxmox defaults."}
      {view.value === "settings" && "Selected settings only. Credentials, keys and custom paths are excluded."}
    </SpaceBetween>;
  return cluster || pool ? content : <ExpandableSection headerText={impact ? "Recovery impact · " + snapshot : snapshot ? (initiallyOpen ? snapshot + " compared with " + (peer?.name || "current settings") : peer ? "Compare with " + peer.name : "Compare with current settings") : "Monitoring and configuration"} expanded={open}
    onChange={e => expand(e.detail.expanded)}>{content}</ExpandableSection>;
}

function NotificationRoutes({ report, byTarget }) {
  const [selection, select] = useState({});
  const event = {};
  const controls = Object.entries(report.fields).map(([field, values]) => {
    const options = values.map(value => ({ value, label: value }));
    const initial = field === "severity" ? "error" : field === "type" ? "vzdump" : "";
    if (!initial || !values.length) options.unshift({ value: "", label: "Unspecified" });
    const selected = options.find(o => o.value === (selection[field] ?? initial)) || options[0];
    event[field] = selected.value;
    return <div key={field}><strong>{field}</strong>
      <Select ariaLabel={field} options={options} filteringType="auto" selectedOption={selected}
        onChange={e => select({ ...selection, [field]: e.detail.selectedOption.value })} /></div>;
  });
  return <SpaceBetween size="m">
    <Header variant="h3" description="Simulate an event using visible Proxmox rules. No messages are sent. Legacy delivery bypasses these rules.">Routing preview</Header>
    <ColumnLayout columns={4}>{controls}</ColumnLayout>
    <Records pageSize={10} rows={notificationRows(report, event, byTarget)} />
  </SpaceBetween>;
}
