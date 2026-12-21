import React, { useEffect, useState } from "react";
import { Alert, Button, Header, Link, SpaceBetween, Table } from "@cloudscape-design/components";
import { date } from "./data";

export default function VolumeReferences({ item }) {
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
      let checked = 0;
      try {
        const devices = await read("disks");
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
      if (!signal.aborted) show({ rows, failed, checked });
    }
    show(null);
    inspect();
    return () => controller.abort();
  }, [item.ID, item.Host, item.Volume, item.Device, version]);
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
    {result && <span>Named snapshots checked · {result.checked}</span>}
  </SpaceBetween>;
}
