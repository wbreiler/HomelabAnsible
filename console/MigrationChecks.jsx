import { GuestTaskLinks } from "./TaskPanel";
import React, { useEffect, useRef, useState } from "react";
import {
  Alert, Button, CopyToClipboard, ExpandableSection, Header, Link, Select, SpaceBetween, StatusIndicator, Table, TextFilter,
} from "@cloudscape-design/components";
import { gib, guestKinds, offlineLink, migrationCommand, migrationTotals, reconcileMoves } from "./data";

export function DestinationCapacity({ rows }) {
  if (!rows?.length) return null;
  return <SpaceBetween size="xs">
    <strong>Destination capacity at review</strong>
    {rows.map(r => <div key={(r.devices ? "storage/" : "host/") + r.resource}>
      <strong>{r.resource}</strong>{r.devices && " · " + r.devices.join(", ")}
      <div>{r.shared ? "Shared storage · no local copy" :
        gib(r.required) + " required · " + gib(r.free) + " free · " + gib(r.free - r.required) + " remaining"}</div>
    </div>)}
    <div>Local disk totals use provisioned sizes. Actual transfers can differ. No space is reserved.</div>
  </SpaceBetween>;
}

function SelectedMoves({ routes, hidden, clear, running }) {
  const totals = migrationTotals(routes);
  const conflict = new Set(routes.map(r => r.guest.ID)).size !== routes.length;
  const command = !conflict && migrationCommand(routes);
  const short = totals?.some(r => r.required > r.free);
  return <SpaceBetween size="s">
    <Header variant="h3" actions={<Button disabled={running} onClick={clear}>Clear selection</Button>}>
      Selected routes ({routes.length})
    </Header>
    <div>{routes.filter(r => r.guest.Type === "LXC" && r.guest.State === "running").length} running containers would restart · {" "}
      {routes.filter(r => r.guest.Access).length} access services · {hidden} hidden by filter</div>
    {command && <ExpandableSection headerText="Recheck selected routes with CLI or Codex">
      <CopyToClipboard variant="inline" wrapText textToCopy={command} copyButtonAriaLabel="Copy migration check"
        copySuccessText="Command copied" copyErrorText="Select the command and copy it manually" />
    </ExpandableSection>}
    {conflict ? <Alert type="warning">Select only one destination per guest.</Alert> :
      !totals ? <Alert>Combined capacity requires a passing check for every selected route.</Alert> :
      <>
        {short && <Alert type="warning">The selected guests exceed available capacity together. Review the shortfall before moving guests.</Alert>}
        {totals.length ? <Table variant="embedded" wrapLines items={totals} columnDefinitions={[
          { id: "target", header: "Destination", cell: r => r.target },
          { id: "resource", header: "Resource", cell: r => r.resource },
          { id: "guests", header: "Guest IDs", cell: r => r.guests.join(", ") },
          { id: "required", header: "Combined requirement", cell: r => gib(r.required) },
          { id: "free", header: "Lowest free", cell: r => gib(r.free) },
          { id: "balance", header: "After moves", cell: r => r.required > r.free ?
            <StatusIndicator type="error">{gib(r.required - r.free)} short</StatusIndicator> :
            gib(r.free - r.required) + " remaining" },
        ]} /> : "No running memory or local disk allocation in these checks."}
        <div>Estimates use the lowest free reading for each destination resource. Shared disks and space freed by outgoing guests are excluded. Nothing is reserved.</div>
      </>}
  </SpaceBetween>;
}

export default function MigrationChecks({ pairs, hosts, source, instances, saved, save, tasks, pinTask }) {
  const [results, setResults] = useState({});
  const [running, setRunning] = useState(false);
  const { selection, changed } = reconcileMoves(saved, instances, pairs);
  const stale = r => changed.some(c => c.ID === r.guest.ID && c.target === r.target);
  const back = "?checks=" + encodeURIComponent(source || "");
  function select(keys) {
    const active = eligible.filter(r => keys.includes(r.key)).map(({ guest, target }) => {
      const { ID, Type, Name, Host, State } = guest;
      return { ID, Type, Name, Host, State, target };
    });
    save([...changed, ...active]);
  }
  const [filter, setFilter] = useState("");
  const current = useRef(null);
  useEffect(() => () => current.current?.abort(), []);
  const options = [{ label: "All source hosts", value: "" }, ...hosts.map(n => ({ label: n.Host, value: n.Host }))];
  const scope = options.find(o => o.value === (source || ""));
  const rows = pairs.filter(p => !source || p.guest.Host === source).map(({ guest, target, eligible }) => {
    const key = guest.ID + "/" + target;
    const checking = running && (!selection.length || selection.includes(key));
    return { guest, target, key, eligible, result: !eligible ? "Excluded" : checking ? "Checking" : "Unchecked", ...results[key] };
  });
  const eligible = rows.filter(r => r.eligible);
  const visible = rows.filter(r => [r.guest.Name, r.guest.ID, r.guest.Type, r.guest.Host, r.target, r.mode, r.result,
        r.guest.Access, ...(r.notes || []), ...(r.capacity || []).flatMap(c => [c.resource, ...(c.devices || [])])].join(" ").toLowerCase().includes(filter.toLowerCase()));
  const selected = eligible.filter(r => selection.includes(r.key));
  const planned = saved.length ? selected : eligible;
  const count = result => planned.filter(r => r.result === result).length;

  async function check() {
    const controller = new AbortController();
    current.current = controller;
    const { signal } = controller;
    setResults({});
    setRunning(true);
    const queue = [...planned];
    async function worker() {
      while (queue.length && !signal.aborted) {
        const { guest, target, key } = queue.shift();
        let data;
        try {
          const res = await fetch("/inspect/guest/" + guest.ID + "/migration?target=" + encodeURIComponent(target), { signal });
          if (res.status === 401) return location.assign("/");
          if (!res.ok) throw Error();
          data = await res.json();
          const s = data.spec;
          if (s.id !== guest.ID || s.kind !== guestKinds[guest.Type] || s.name !== guest.Name ||
              s.host !== guest.Host || s.state !== guest.State || s.target !== target)
            throw Error();
        } catch {
          data = { result: "Unavailable", notes: ["Could not verify this guest. Refresh inventory and check again."] };
        }
        if (!signal.aborted) setResults(old => ({ ...old, [key]: data }));
      }
    }
    await Promise.all([worker(), worker()]);
    if (!signal.aborted) setRunning(false);
  }

  return <SpaceBetween size="s">
    <SpaceBetween direction="horizontal" size="s">
      <Select ariaLabel="Source host" selectedOption={scope || null} placeholder="Choose a source host" options={options}
        onChange={e => { location.hash = "migrations/" + e.detail.selectedOption.value; }} />
      {running ? <Button onClick={() => { current.current.abort(); setRunning(false); }}>Stop checking</Button> :
        <Button variant="primary" onClick={check} disabled={!planned.length}>Check {planned.length} {selected.length ? "selected " : ""}route{planned.length === 1 ? "" : "s"}</Button>}
    </SpaceBetween>
    <Alert type="info">Read-only checks use live Proxmox data. Running containers restart during a move.
      Access services can disconnect you. Each move requires a new individual review and confirmation.</Alert>
    <div role="status">{planned.filter(r => results[r.key]).length} of {planned.length} {selected.length ? "selected " : ""}checked · {count("Passed")} passed · {count("Blocked")} blocked · {count("Unavailable")} unavailable · {rows.length - eligible.length} excluded from management</div>
    {!!changed.length && <Alert type="warning" header="Removed from active checks"
      action={<Button disabled={running} onClick={() => save(saved.filter(r => selection.includes(r.ID + "/" + r.target)))}>Dismiss changes</Button>}>
      <ul>{changed.map(r => <li key={r.ID + "/" + r.target}>{r.Name} ({r.ID}) · {r.Host} → {r.target} · {r.status}</li>)}</ul>
      Inventory placement does not confirm task success. Check Activity log and refresh inventory before planning another move.
    </Alert>}
    {!!selected.length && <SelectedMoves routes={selected} running={running} clear={() => save([])}
      hidden={selected.filter(r => !visible.includes(r)).length} />}
    <Table wrapLines trackBy="key" selectionType="multi" selectedItems={selected}
      isItemDisabled={r => !r.eligible || running || stale(r)}
      ariaLabels={{ selectionGroupLabel: "Migration routes", allItemsSelectionLabel: () => "Select visible routes",
        itemSelectionLabel: (_, r) => "Select " + r.guest.Name + " to " + r.target }}
      onSelectionChange={({ detail }) => select([...new Set([
        ...selected.filter(r => !visible.includes(r)), ...detail.selectedItems,
      ].map(r => r.key))])}
      header={<Header variant="h2">Migration readiness</Header>}
      filter={<TextFilter filteringAriaLabel="Filter migration checks" filteringText={filter}
        filteringPlaceholder="Find a guest, host, VLAN, disk, result or reason" onChange={e => setFilter(e.detail.filteringText)} />}
      empty={rows.length ? "No matching routes" : "No destinations found. Refresh host inventory."}
      items={visible}
      columnDefinitions={[
        { id: "guest", header: "Instance", cell: ({ guest }) => <><Link href={"#instances/" + guest.ID + back}>{guest.Name}</Link>
          <div>{guest.Type} {guest.ID} · {guest.State}</div>
          <div><Link href={"#bridges/" + guest.ID}>Compare bridges</Link></div>
          {guest.Access && <StatusIndicator type="warning">Access service</StatusIndicator>}</> },
        { id: "source", header: "Source", cell: r => r.guest.Host },
        { id: "target", header: "Destination", cell: r => r.target },
        { id: "status", header: "Check", cell: r => <SpaceBetween size="xs"><StatusIndicator type={
          { Passed: "success", Blocked: "error", Checking: "in-progress", Unavailable: "warning" }[r.result] || "info"
        }>{r.result}</StatusIndicator>
          <GuestTaskLinks guest={r.guest} tasks={tasks} follow={pinTask} blocked={r.result === "Blocked" && !r.mode} />
        </SpaceBetween> },
        { id: "notes", header: "Impact or reason", cell: r => r.result === "Passed" || r.mode === "Shutdown required" ?
          <ExpandableSection headerText={r.mode === "Restart" ? "Restart · connections drop" : r.mode}>
            <DestinationCapacity rows={r.capacity} />
            <ul>{r.notes.map((note, i) => <li key={i}>{note}</li>)}</ul>
          </ExpandableSection> : r.notes?.[0] || (!r.eligible ? "Outside dashboard management" : "—") },
        { id: "review", header: "Action", cell: r => r.mode === "Shutdown required" ?
          !stale(r) && !r.guest.Lock && r.guest.Runtime !== "paused" ?
            <Link href={offlineLink(r.guest, r.target) + back}>Plan offline move</Link> : "Refresh inventory"
          : r.result === "Passed" ?
          stale(r) ? "Review selection changes" : r.guest.Lock || r.guest.Migration ? "Refresh inventory" : <Link href={"#instances/" + r.guest.ID + "/migrate/" + r.target + back}>Open migration</Link> : "—" },
      ]}
    />
  </SpaceBetween>;
}
