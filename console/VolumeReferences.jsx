import DiskSettings from "./DiskSettings";
import React, { useEffect, useState } from "react";
import { Alert, Button, Header, Link, SpaceBetween, Table } from "@cloudscape-design/components";
import { attachmentBytes, date, diskCapacity, gib } from "./data";

function MoveCheck({ item, target }) {
  const [report, show] = useState(null);
  useEffect(() => {
    const controller = new AbortController();
    const query = new URLSearchParams({ node: item.Host, device: item.Device, volume: item.Volume, target });
    async function read() {
      try {
        const res = await fetch("/inspect/guest/" + item.ID + "/disk-check?" + query, { signal: controller.signal });
        if (res.status === 401) return location.assign("/");
        const data = await res.json();
        if (!res.ok || data.volume !== item.Volume || data.device !== item.Device || data.target !== target) throw Error();
        if (!controller.signal.aborted) show(data);
      } catch {
        if (!controller.signal.aborted) show(false);
      }
    }
    read();
    return () => controller.abort();
  }, [item.ID, item.Device, item.Volume, item.Host, target]);
  if (report === null) return <span role="status">Checking {target}…</span>;
  if (!report) return <Alert type="error">Cannot verify {target}. Refresh inventory and check the attachment.</Alert>;
  return <Alert type={report.blockers.length ? "warning" : "info"} header={"Storage move check · " + target}>
    <div>Full copy · {gib(report.required)} · Available · {gib(report.free)} · No move submitted</div>
    {report.blockers.map(reason => <div key={reason}><strong>Blocked</strong> · {reason}</div>)}
    {report.notes.map(note => <div key={note}>{note}</div>)}
  </Alert>;
}

function DiskCapacity({ item, inventory, result, managed }) {
  const [check, select] = useState(null);
  const [rows, show] = useState(null);
  const guest = inventory.instances.find(g => g.ID === item.ID && g.Name === item.Guest && g.Host === item.Host);
  const content = guest?.Type === "VM" ? "images" : "rootdir";
  const replicas = inventory.replication.filter(j => j.ID === item.ID);
  const bytes = guest && result.bytes;
  useEffect(() => {
    if (!bytes) return;
    const controller = new AbortController();
    const pools = inventory.storage.filter(p => p.Pool !== item.Storage && (p.Host === item.Host || p.Host === "Shared")
      && p.Content?.split(",").includes(content));
    Promise.all(pools.map(async pool => {
      let status;
      try {
        const res = await fetch("/inspect/storage/" + encodeURIComponent(pool.Pool) + "/runtime?node=" +
          encodeURIComponent(item.Host), { signal: controller.signal });
        if (res.status === 401) location.assign("/");
        if (res.ok) [status] = await res.json();
      } catch { /* Keep the unavailable pool in the table. */ }
      return { pool, status, estimate: diskCapacity(status, content, bytes) };
    })).then(data => { if (!controller.signal.aborted) show(data); });
    return () => controller.abort();
  }, [bytes, content, inventory.storage, item.Storage, item.Host]);
  if (!bytes) return <Alert type="warning">Cannot compare pools. Check the current attachment, pending changes and size. Refresh inventory.</Alert>;
  return <SpaceBetween size="s">
    <Header variant="h3" description={"Full copy of " + item.Size + " on " + item.Host +
      ". Estimates exclude overhead and snapshot data. Capacity alone cannot confirm a safe move."}>Other storage pools</Header>
    {guest.Lock && <Alert type="warning">Guest lock · {guest.Lock}</Alert>}
    {result.rows.some(r => r.point) && <Alert type="warning">Named snapshots reference this volume. Review them before moving storage.</Alert>}
    {replicas.map(j => <Link key={j.Job} href={"#replication/" + encodeURIComponent(j.Job)}>
      Review replication {j.Job} · {j.State} · target {j.Target}
    </Link>)}
    <Table variant="embedded" wrapLines items={rows || []} loading={!rows} loadingText="Reading pool capacity"
      empty="No other pools advertise this content type on the current host."
      columnDefinitions={[
        { id: "pool", header: "Pool", cell: r => <Link href={"#storage/" + encodeURIComponent(r.pool.Pool + "|" + r.pool.Host)}>{r.pool.Pool}</Link> },
        { id: "type", header: "Type", cell: r => r.status?.type || "—" },
        { id: "scope", header: "Scope", cell: r => r.status?.shared == null ? "—" : r.status.shared ? "Shared" : "Local" },
        { id: "free", header: "Available", cell: r => r.status?.active === 1 && r.status.avail >= 0 ? gib(r.status.avail) : "—" },
        ...(managed && /^(rootfs|(?:mp|virtio|ide|scsi|sata)[0-9]+)$/.test(item.Device) ? [{
          id: "check", header: "Read-only review", cell: r => <Button ariaLabel={"Check move to " + r.pool.Pool}
            onClick={() => select({ target: r.pool.Pool, version: (check?.version || 0) + 1 })}>Check move</Button>,
        }] : []),
        { id: "estimate", header: "After full copy", cell: r => r.estimate },
      ]} />
    {managed && check && <MoveCheck key={check.version} item={item} target={check.target} />}
    <Link href={"#coverage/" + item.ID}>Check backup coverage before a storage change</Link>
  </SpaceBetween>;
}

export default function VolumeReferences({ item, inventory, managed }) {
  const [version, refresh] = useState(0);
  const [result, show] = useState(null);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    async function read(view, args = {}) {
      const query = new URLSearchParams({ node: item.Host, ...args });
      const response = await fetch("/inspect/guest/" + item.ID + "/" + view + "?" + query, { signal });
      if (response.status === 401) location.assign("/");
      if (!response.ok) throw Error();
      const rows = await response.json();
      if (!Array.isArray(rows)) throw Error();
      return rows;
    }
    async function inspect() {
      const rows = [], failed = [];
      let checked = 0, bytes = null;
      try {
        const devices = await read("disks");
        bytes = attachmentBytes(item, devices);
        for (const r of devices.filter(d => d.Volume === item.Volume)) {
          const removal = devices.some(d => d.Device === r.Device && d.State === "Pending removal");
          rows.push({ ...r, State: removal ? "Pending removal" : r.State });
        }
        if (!rows.some(r => r.Device === item.Device)) failed.push("selected device");
      } catch { failed.push("current configuration"); }
      try {
        const snapshots = await read("snapshots");
        for (const point of snapshots) {
          if (signal.aborted) return;
          if (point.name === "current" || point.name === "vzdump" || point.name === "pending") continue;
          try {
            if (point.snapstate || !point.snaptime) throw Error();
            const disks = await read("snapshot-disks", { snapshot: point.name, created: point.snaptime });
            for (const r of disks.filter(d => d.Volume === item.Volume))
              rows.push({ ...r, State: "Snapshot", point });
            checked++;
          } catch { failed.push(point.name); }
        }
      } catch { failed.push("snapshot list"); }
      if (!signal.aborted) show({ rows, failed, checked, bytes });
    }
    show(null);
    inspect();
    return () => controller.abort();
  }, [item.ID, item.Host, item.Volume, item.Device, item.Role, item.Storage, item.Size, version]);
  return <SpaceBetween size="s">
    <Header variant="h3" actions={<Button disabled={!result} onClick={() => refresh(v => v + 1)}>Check again</Button>}
      description="Checks this guest’s current and pending settings and named snapshots. Storage copies and replication targets require separate checks.">
      References to {item.Volume}
    </Header>
    {!!result?.failed.length && <Alert type="warning" header="Incomplete reference check">
      Refresh inventory. Could not confirm {result.failed.join(", ")}.
    </Alert>}
    <Table variant="embedded" wrapLines items={result?.rows || []} loading={!result} loadingText="Checking disk references"
      empty="No exact reference found. This does not establish that the disk is unused."
      columnDefinitions={[
        { id: "state", header: "Configuration", cell: r => r.State },
        { id: "device", header: "Device", cell: r => r.Device },
        { id: "size", header: "Size", cell: r => r.size || "—" },
        { id: "snapshot", header: "Snapshot", cell: r => r.point ?
          <Link href={"#snapshots/" + encodeURIComponent(item.ID + "|" + r.point.name)}>{r.point.name}</Link> : "—" },
        { id: "created", header: "Created", cell: r => date(r.point?.snaptime) },
      ]} />
    {result && <DiskSettings key={version} rows={result.rows} />}
    {result && <span>Named snapshots checked · {result.checked}</span>}
    {result && item.Role === "Attached" && <DiskCapacity managed={managed} key={version} item={item} inventory={inventory} result={result} />}
  </SpaceBetween>;
}
