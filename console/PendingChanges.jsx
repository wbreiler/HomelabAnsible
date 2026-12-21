import React, { useEffect, useMemo, useState } from "react";
import { Button, Checkbox, Link, SpaceBetween, StatusIndicator, Table, TextFilter } from "@cloudscape-design/components";
import { guestKinds } from "./data";

export default function PendingChanges({ guests, item }) {
  const { ID, Host, Type, Name } = item || {};
  const targets = useMemo(() => guests || [{ ID, Host, Type, Name }], [guests, ID, Host, Type, Name]);
  const [results, update] = useState([]);
  const [version, refresh] = useState(0);
  const [query, filter] = useState("");
  const [all, include] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const queue = [...targets];
    update([]);
    async function worker() {
      while (!signal.aborted && queue.length) {
        const guest = queue.shift();
        let changes;
        try {
          const res = await fetch("/inspect/guest/" + guest.ID + "/pending", { signal });
          if (res.status === 401) return location.assign("/");
          if (!res.ok) throw Error();
          const data = await res.json();
          if (data.id === guest.ID && data.name === guest.Name && data.host === guest.Host &&
              data.kind === guestKinds[guest.Type] && Array.isArray(data.changes)) changes = data.changes;
        } catch { /* Keep failed reads distinct from empty results. */ }
        if (!signal.aborted) update(old => [...old, { guest, changes }]);
      }
    }
    for (let i = 0; i < 3; i++) worker();
    return () => controller.abort();
  }, [targets, version]);

  const busy = results.length < targets.length;
  const failed = results.filter(r => !r.changes).length;
  const changed = results.filter(r => r.changes?.length).length;
  const rows = results.flatMap(({ guest, changes }) => {
    const entries = changes?.length ? changes : [{ Change: changes ? "None" : "Unavailable" }];
    return entries.map(row => ({ Name: guest.Name, ID: guest.ID, Host: guest.Host, ...row }));
  }).filter(r => (all || r.Change !== "None") &&
    Object.values(r).join(" ").toLowerCase().includes(query.toLowerCase())).sort((a, b) => a.ID - b.ID);
  return <SpaceBetween size="xs">
    <SpaceBetween direction="horizontal" size="s" alignItems="center">
      <StatusIndicator type={failed ? "warning" : busy ? "in-progress" : changed ? "warning" : "info"}>
        {item ? busy ? "Checking pending settings" : failed ? "Pending settings unavailable. Check Proxmox before proceeding." :
          changed ? "Pending settings can take effect on the next start." : "No pending settings reported." :
          `${results.length - failed} of ${targets.length} instances checked · ${changed} with changes · ${failed} unavailable`}
      </StatusIndicator>
      <Button onClick={() => refresh(v => v + 1)} disabled={busy}>Recheck</Button>
      {!item && <Checkbox checked={all} onChange={e => include(e.detail.checked)}>Include unchanged instances</Checkbox>}
    </SpaceBetween>
    {(!item || !!changed) && <Table variant="embedded" wrapLines items={rows}
      empty={busy ? "Reading pending settings…" : query ? "No matches" : "No pending settings reported."}
      filter={!item && <TextFilter filteringText={query} filteringAriaLabel="Filter pending changes"
        filteringPlaceholder="Filter by instance, host, setting or value" onChange={e => filter(e.detail.filteringText)} />}
      columnDefinitions={[
        ...(!item ? [{ id: "guest", header: "Instance", cell: r => <Link href={"#instances/" + r.ID}>{r.Name} ({r.ID})</Link> },
          { id: "host", header: "Host", cell: r => r.Host }] : []),
        ...["Change", "Setting", "Current", "Pending"].map(key => ({
          id: key, header: key, cell: r => r[key] == null ? "—" : String(r[key]),
        })),
      ]} />}
  </SpaceBetween>;
}
