import React, { useEffect, useRef, useState } from "react";
import { Alert, Button, Header, Link, Select, SpaceBetween, Spinner, Table, TextFilter } from "@cloudscape-design/components";
import { firewallRows, ruleReferences } from "./data";

async function read(url, signal) {
  const res = await fetch(url, { signal });
  if (res.status === 401) location.assign("/");
  if (!res.ok) throw Error();
  const rows = await res.json();
  if (!Array.isArray(rows)) throw Error();
  return rows;
}

export default function FirewallRules({ inventory }) {
  const [results, show] = useState([]);
  const targets = inventory.firewallRules;
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const queue = [...targets];
    show([]);
    async function worker() {
      while (!signal.aborted && queue.length) {
        const target = queue.shift();
        let rules;
        try {
          rules = await read(target.url, signal);
          if (rules.some(r => !r?.action || !Number.isInteger(r.pos))) rules = null;
        } catch { rules = null; }
        if (!signal.aborted) show(old => [...old, { ...target, rules }]);
      }
    }
    for (let i = 0; i < 3; i++) worker();
    return () => controller.abort();
  }, [targets]);
  const failed = results.filter(r => !r.rules);
  return <SpaceBetween size="s">
    {results.length < targets.length && <span><Spinner /> Reading firewall rules · {results.length} of {targets.length}</span>}
    {failed.length > 0 && <Alert type="warning">Rules unavailable for {failed.map(r => r.label).join(", ")}. Refresh to retry.</Alert>}
    {results.length === targets.length && <RuleTable scopes={results.toSorted((a, b) => a.order - b.order)} />}
  </SpaceBetween>;
}

function Reference({ reference, close }) {
  const [results, show] = useState(null);
  const title = useRef(null);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    title.current.focus();
    Promise.all(reference.lookups.map(async ({ label, url }) => {
      try {
        const rows = await read(url, signal);
        return { label, rows: reference.set ? rows : rows.filter(r => r.name === reference.name) };
      } catch { return { label }; }
    })).then(data => { if (!signal.aborted) show(data); });
    return () => controller.abort();
  }, [reference]);
  return <SpaceBetween size="xs">
    <div ref={title} tabIndex={-1}><Header variant="h3" actions={<Button onClick={close}>Close reference</Button>}>{reference.token} · {reference.owner}</Header></div>
    {!results ? <Spinner /> : results.map(({ label, rows }) => <div key={label}>
      <strong>{label}</strong>
      {!rows ? <Alert type="warning">Reference unavailable or absent from this scope.</Alert> :
        !rows.length ? <div>No matching entries.</div> :
        rows.map((r, i) => <div key={i}>{r.cidr} {Number(r.nomatch) === 1 && "(excluded)"}</div>)}
    </div>)}
    Matching entries are shown by scope. This does not determine which rule matches a packet.
  </SpaceBetween>;
}

export function RuleTable({ scopes }) {
  const [query, filter] = useState("");
  const [scope, choose] = useState("");
  const [reference, inspect] = useState(null);
  const all = firewallRows(scopes);
  const byLabel = new Map(scopes.map(s => [s.label, s]));
  const options = [{ label: "All scopes", value: "" }, ...scopes.filter(s => s.rules?.length).map(s => ({ label: s.label, value: s.label }))];
  const rows = all.filter(r => (!scope || r.Scope === scope) &&
    Object.values(r).join(" ").toLowerCase().includes(query.toLowerCase()));
  return <SpaceBetween size="s">
    {reference && <Reference key={reference.owner + "/" + reference.token} reference={reference} close={() => inspect(null)} />}
    <Table variant="embedded" wrapLines items={rows} stickyHeader empty={query || scope ? "No matching rules." : "No rules returned for the available scopes."}
      header={<Header variant="h3" counter={"(" + rows.length + ")"}
        description="Position is local to each scope. Enabled describes the rule flag only. Group definitions are listed separately from their use.">Configured rules</Header>}
      filter={<SpaceBetween direction="horizontal" size="s">
        <TextFilter filteringAriaLabel="Search firewall rules" filteringPlaceholder="Find a guest, address, action or port"
          filteringText={query} onChange={e => { filter(e.detail.filteringText); inspect(null); }} />
        {scopes.length > 1 && <Select ariaLabel="Firewall scope" filteringType="auto" options={options}
          selectedOption={options.find(o => o.value === scope)} onChange={e => { choose(e.detail.selectedOption.value); inspect(null); }} />}
      </SpaceBetween>}
      columnDefinitions={["Scope", "Position", "State", "Direction", "Action", "Interface", "Source", "Destination", "Protocol", "Source port", "Destination port", "Macro", "IP version", "ICMP type", "Log"]
        .filter(k => (k !== "Scope" || scopes.length > 1) && (k === "Action" || all.some(r => r[k] != null)))
        .map(key => ({ id: key, header: key, cell: r => {
          const target = byLabel.get(r.Scope);
          const value = r[key] ?? "—";
          if (key === "Scope" && target.href) return <Link href={target.href}>{value}</Link>;
          if (key === "Action" && r.Direction === "group") return <Link href={"#groups/" + encodeURIComponent(value)}>{value}</Link>;
          if (key !== "Source" && key !== "Destination") return String(value);
          const refs = ruleReferences(value, target);
          return refs.length ? <SpaceBetween size="xxs">{value}{refs.map(ref =>
            <Button variant="inline-link" key={ref.token} onClick={() => inspect(ref)}>Inspect {ref.token}</Button>)}</SpaceBetween> : value;
        } }))} />
  </SpaceBetween>;
}
