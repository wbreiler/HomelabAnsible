import React, { useEffect, useRef, useState } from "react";
import {
  Alert, Button, ExpandableSection, Header, Link, Select, SpaceBetween, StatusIndicator, Table, TextFilter,
} from "@cloudscape-design/components";
import { gib, guestKinds } from "./data";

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

export default function MigrationChecks({ pairs, hosts, source }) {
  const [results, setResults] = useState({});
  const [running, setRunning] = useState(false);
  const [filter, setFilter] = useState("");
  const current = useRef(null);
  useEffect(() => () => current.current?.abort(), []);
  const options = [{ label: "All source hosts", value: "" }, ...hosts.map(n => ({ label: n.Host, value: n.Host }))];
  const scope = options.find(o => o.value === (source || ""));
  const rows = pairs.filter(p => !source || p.guest.Host === source).map(({ guest, target, eligible }) => {
    const key = guest.ID + "/" + target;
    return { guest, target, key, eligible, result: eligible ? (running ? "Checking" : "Unchecked") : "Excluded", ...results[key] };
  });
  const eligible = rows.filter(r => r.eligible);
  const count = result => rows.filter(r => r.result === result).length;

  async function check() {
    const controller = new AbortController();
    current.current = controller;
    const { signal } = controller;
    setResults({});
    setRunning(true);
    const queue = [...eligible];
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
        <Button variant="primary" onClick={check} disabled={!eligible.length}>Check {eligible.length} route{eligible.length === 1 ? "" : "s"}</Button>}
    </SpaceBetween>
    <Alert type="info">Read-only checks use live Proxmox data. Running containers restart during a move.
      Access services can disconnect you. Each move requires a new individual review and confirmation.</Alert>
    <div role="status">{Object.keys(results).length} of {eligible.length} checked · {count("Passed")} passed · {count("Blocked")} blocked · {count("Unavailable")} unavailable · {count("Excluded")} excluded</div>
    <Table wrapLines trackBy="key" header={<Header variant="h2">Migration readiness</Header>}
      filter={<TextFilter filteringAriaLabel="Filter migration checks" filteringText={filter}
        filteringPlaceholder="Find a guest, host, result or reason" onChange={e => setFilter(e.detail.filteringText)} />}
      empty={rows.length ? "No matching routes" : "No destinations found. Refresh host inventory."}
      items={rows.filter(r => [r.guest.Name, r.guest.ID, r.guest.Type, r.guest.Host, r.target, r.mode, r.result,
        r.guest.Access, ...(r.notes || []), ...(r.capacity || []).flatMap(c => [c.resource, ...(c.devices || [])])].join(" ").toLowerCase().includes(filter.toLowerCase()))}
      columnDefinitions={[
        { id: "guest", header: "Instance", cell: ({ guest }) => <><Link href={"#instances/" + guest.ID}>{guest.Name}</Link>
          <div>{guest.Type} {guest.ID} · {guest.State}</div>
          {guest.Access && <StatusIndicator type="warning">Access service</StatusIndicator>}</> },
        { id: "source", header: "Source", cell: r => r.guest.Host },
        { id: "target", header: "Destination", cell: r => r.target },
        { id: "status", header: "Check", cell: r => <StatusIndicator type={
          { Passed: "success", Blocked: "error", Checking: "in-progress", Unavailable: "warning" }[r.result] || "info"
        }>{r.result}</StatusIndicator> },
        { id: "notes", header: "Impact or reason", cell: r => r.result === "Passed" ?
          <ExpandableSection headerText={r.mode === "Restart" ? "Restart · connections drop" : r.mode}>
            <DestinationCapacity rows={r.capacity} />
            <ul>{r.notes.map((note, i) => <li key={i}>{note}</li>)}</ul>
          </ExpandableSection> : r.notes?.[0] || (!r.eligible ? "Outside dashboard management" : "—") },
        { id: "review", header: "Action", cell: r => r.result === "Passed" ?
          r.guest.Lock || r.guest.Migration ? "Refresh inventory" : <Link href={"#instances/" + r.guest.ID + "/migrate/" + r.target}>Open migration</Link> : "—" },
      ]}
    />
  </SpaceBetween>;
}
