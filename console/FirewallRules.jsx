import React, { useEffect, useRef, useState } from "react";
import { Alert, Button, ExpandableSection, FormField, Header, Input, Link, Select, SpaceBetween, Spinner, Table, TextFilter } from "@cloudscape-design/components";
import { firewallAdapters, firewallPort, firewallRows, ruleReferences } from "./data";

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
        return { label, rows: reference.set || reference.group ? rows :
          rows.filter(r => (reference.macro ? r.macro : r.name) === reference.name) };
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
        reference.group ? <RuleTable nested scopes={[{ label, rules: rows }]} /> :
        reference.macro ? <>{rows.map(r => <div key={r.macro}>{r.descr}</div>)}<Link href="#macros">All firewall macros</Link></> :
        rows.map((r, i) => <div key={i}>{r.cidr} {Number(r.nomatch) === 1 && "(excluded)"}</div>)}
    </div>)}
    Matching entries are shown by scope. This does not determine which rule matches a packet.
  </SpaceBetween>;
}

function AdapterFirewall({ scopes, ids, onInspect }) {
  const [reports, save] = useState(null);
  const [query, filter] = useState("");
  const [reference, inspect] = useState(null);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const queue = ids.split(",");
    const data = new Map();
    async function worker() {
      while (!signal.aborted && queue.length) {
        const id = queue.shift();
        const load = view => read("/inspect/guest/" + id + "/" + view, signal).catch(() => null);
        const flags = await load("firewall");
        const sets = await load("ipsets");
        data.set(Number(id), { flags, sets });
      }
    }
    Promise.all([worker(), worker(), worker()]).then(() => { if (!signal.aborted) save(data); });
    return () => controller.abort();
  }, [ids]);
  if (!reports) return <><Spinner /> Reading guest firewall settings and IP sets</>;
  const missing = [];
  const rows = scopes.flatMap(scope => {
    const { flags, sets } = reports.get(scope.guest);
    if (!flags || !sets || !scope.rules) missing.push(scope.label);
    return firewallAdapters(scope, flags, sets);
  });
  const visible = rows.filter(r => [r.scope.label, r.name, r.current, r.pending, r.set, r.datacenter, r.guest]
    .join(" ").toLowerCase().includes(query.toLowerCase()));
  return <SpaceBetween size="s">
    {!!missing.length && <Alert type="warning">Incomplete firewall reports for {missing.join(", ")}. Refresh to retry.</Alert>}
    <Table variant="embedded" wrapLines stickyHeader items={visible} empty="No matching adapters or interface references."
      header={<Header variant="h3" counter={"(" + visible.length + ")"}
        description="Counts include disabled rules and group references. Unscoped rules have no interface specified. Flags and matching names cannot establish traffic flow.">Adapter flags and guest rules</Header>}
      filter={<TextFilter filteringAriaLabel="Filter firewall adapters" filteringPlaceholder="Find guest, adapter, flag or IP set"
        filteringText={query} onChange={e => { filter(e.detail.filteringText); inspect(null); }} />}
      columnDefinitions={[
        { id: "guest", header: "Guest", cell: r => <Link href={"#instances/" + r.scope.guest}>{r.scope.label}</Link> },
        { id: "adapter", header: "Interface", cell: r => r.name },
        { id: "dc", header: "Datacenter", cell: r => r.datacenter },
        { id: "flag", header: "Guest flag", cell: r => r.guest },
        { id: "now", header: "Current", cell: r => r.current },
        { id: "pending", header: "Pending", cell: r => r.pending },
        { id: "exact", header: "Explicit", cell: r => r.exact ?? "Unavailable" },
        { id: "all", header: "Unscoped", cell: r => r.unscoped ?? "Unavailable" },
        { id: "set", header: "Guest IP filter set", cell: r => r.set === undefined ? "Unavailable" : !r.set ? "Not listed" :
          <Button variant="inline-link" onClick={() => {
            inspect(ruleReferences("+guest/" + r.set, r.scope)[0]);
          }}>{r.set}</Button> },
        { id: "rules", header: "Rules", cell: r => r.rules?.length ? <Button variant="inline-link"
          ariaLabel={"Inspect rules for " + r.scope.label + " " + r.name}
          onClick={() => onInspect(r)}>Inspect</Button> : "—" },
      ]} />
    {reference && <Reference key={reference.owner + reference.token} reference={reference} close={() => inspect(null)} />}
  </SpaceBetween>;
}

const ports = ["Destination port", "Source port"].map(label => ({ label, value: label }));

export function RuleTable({ scopes, nested = false }) {
  const [open, expand] = useState(false);
  const [adapter, select] = useState("");
  const guests = scopes.filter(s => s.guest);
  const ids = guests.map(s => s.guest).join(",");
  const [field, setField] = useState(ports[0]);
  const [port, setPort] = useState("");
  const invalid = port !== "" && (!/^[0-9]{1,5}$/.test(port) || Number(port) > 65535);
  const [query, filter] = useState("");
  const [scope, choose] = useState("");
  const [reference, inspect] = useState(null);
  const all = firewallRows(scopes);
  const byLabel = new Map(scopes.map(s => [s.label, s]));
  const options = [{ label: "All scopes", value: "" }, ...scopes.filter(s => s.rules?.length).map(s => ({ label: s.label, value: s.label }))];
  const filtered = all.filter(r => (!scope || r.Scope === scope) && (!adapter || !r.Interface || r.Interface === adapter) &&
    Object.values(r).join(" ").toLowerCase().includes(query.toLowerCase()));
  const rows = !port ? filtered : invalid ? [] : filtered.flatMap(r => {
    const match = firewallPort(r, field.value, Number(port));
    return match ? [{ ...r, "Port check": match }] : [];
  });
  return <SpaceBetween size="s">
    {reference && <Reference key={reference.owner + "/" + reference.token} reference={reference} close={() => inspect(null)} />}
    {!nested && !!ids && <ExpandableSection headerText="Guest firewall by adapter" expanded={open}
      onChange={e => expand(e.detail.expanded)}>
      {open && <AdapterFirewall key={ids} scopes={guests} ids={ids} onInspect={r => {
        choose(r.scope.label); select(r.name); expand(false); inspect(null); filter(""); setPort("");
      }} />}
    </ExpandableSection>}
    {adapter && <Alert dismissible dismissAriaLabel="Show all guest interfaces" onDismiss={() => { select(""); inspect(null); }}>
      {scope} · {adapter} and unscoped rules. Dismiss to show all interfaces in this guest.
    </Alert>}
    <Table variant="embedded" wrapLines items={rows} stickyHeader empty={invalid ? "Enter a valid port." : query || scope || port ? "No matching rules." : "No rules returned for the available scopes."}
      header={<Header variant="h3" counter={"(" + rows.length + ")"}
        description="Position is local to each scope. Enabled describes the rule flag only. Group definitions are listed separately from their use.">Configured rules</Header>}
      filter={<SpaceBetween size="xs">
        <SpaceBetween direction="horizontal" size="s" alignItems="start">
          <TextFilter filteringAriaLabel="Search firewall rules" filteringPlaceholder="Find a guest, address, action or port"
            filteringText={query} onChange={e => { filter(e.detail.filteringText); inspect(null); }} />
          {scopes.length > 1 && <Select ariaLabel="Firewall scope" filteringType="auto" options={options}
            selectedOption={options.find(o => o.value === scope)} onChange={e => { choose(e.detail.selectedOption.value); select(""); inspect(null); }} />}
          <Select ariaLabel="Port field" options={ports} selectedOption={field}
            onChange={e => { setField(e.detail.selectedOption); inspect(null); }} />
          <FormField errorText={invalid ? "Use a port from 0 to 65535." : null}>
            <Input ariaLabel="Port number" placeholder="Port number" value={port} type="search"
              onChange={e => { setPort(e.detail.value); inspect(null); }} />
          </FormField>
        </SpaceBetween>
        {port && !invalid && <div role="status">{rows.filter(r => r["Port check"] === "Explicit match").length} explicit matches.
          Rules without a port, references and unresolved services remain visible for review.</div>}
      </SpaceBetween>}
      columnDefinitions={["Scope", "Position", "Port check", "State", "Direction", "Action", "Interface", "Source", "Destination", "Protocol", "Source port", "Destination port", "Macro", "IP version", "ICMP type", "Log"]
        .filter(k => (k !== "Scope" || scopes.length > 1) && (k === "Action" || (k === "Port check" ? port && !invalid : all.some(r => r[k] != null))))
        .map(key => ({ id: key, header: key, cell: r => {
          const target = byLabel.get(r.Scope);
          const value = r[key] ?? "—";
          if (key === "Scope" && target.href) return <Link href={target.href}>{value}</Link>;
          if (key === "Action" && r.Direction === "group") return <SpaceBetween size="xxs">
            <Link href={"#groups/" + encodeURIComponent(value)}>{value}</Link>
            {!nested && <Button variant="inline-link" onClick={() => inspect({ group: true, token: "Group " + value,
              owner: r.Scope, lookups: [{ label: "Group definition", url: "/cluster/groups?name=" + encodeURIComponent(value) }] })}>
              Inspect group {value}</Button>}
          </SpaceBetween>;
          if (key === "Macro" && r.Macro) return <Button variant="inline-link" onClick={() => inspect({
            macro: true, token: "Macro " + value, name: value, owner: r.Scope,
            lookups: [{ label: "Proxmox macro", url: "/cluster/macros" }] })}>{value}</Button>;
          if (key !== "Source" && key !== "Destination") return String(value);
          const refs = ruleReferences(value, target);
          return refs.length ? <SpaceBetween size="xxs">{value}{refs.map(ref =>
            <Button variant="inline-link" key={ref.token} onClick={() => inspect(ref)}>Inspect {ref.token}</Button>)}</SpaceBetween> : value;
        } }))} />
  </SpaceBetween>;
}
