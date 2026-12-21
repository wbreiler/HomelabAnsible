import React, { useEffect, useState } from "react";
import { Alert, Button, Header, Link, Select, SpaceBetween, StatusIndicator, Table, TextFilter } from "@cloudscape-design/components";
import { gib, guestUsage, pct } from "./data";

export function rate(n) {
  if (n == null) return "—";
  const i = Math.min(3, Math.floor(Math.log2(Math.max(n, 1)) / 10));
  return (n / 1024 ** i).toLocaleString("en-US", { maximumFractionDigits: 2 }) + " " + ["B", "KiB", "MiB", "GiB"][i] + "/s";
}

const columns = [
  ["name", "Instance", (v, r) => <Link href={"#instances/" + r.id}>{v} ({r.id})</Link>],
  ["host", "Host"], ["type", "Type"], ["state", "State"],
  ["cpu", "CPU", pct], ["memory", "RAM %", pct], ["mem", "RAM used", gib], ["disk", "Root disk", pct],
  ["netin", "Received", rate], ["netout", "Sent", rate], ["diskread", "Read", rate], ["diskwrite", "Written", rate],
].map(([key, header, format]) => ({ id: key, header, sortingField: key, cell: r => format ? format(r[key], r) : r[key] }));

export default function GuestUsage({ instances, hosts, host }) {
  const [sample, show] = useState(null);
  const [paused, pause] = useState(false);
  const [query, filter] = useState("");
  const [sort, order] = useState({ sortingColumn: columns.find(c => c.id === "cpu"), isDescending: true });
  useEffect(() => {
    if (paused) return;
    const controller = new AbortController();
    const { signal } = controller;
    let timer, previous = [];
    async function poll() {
      try {
        const res = await fetch("/cluster/usage", { signal, cache: "no-store" });
        if (res.status === 401) return location.assign("/");
        if (!res.ok) throw Error();
        const data = await res.json();
        if (!Array.isArray(data) || data.some(r => !r?.vmid)) throw Error();
        const rows = guestUsage(instances, data, previous);
        if (signal.aborted) return;
        show({ rows, time: new Date().toLocaleTimeString(), count: data.filter(r => !r.template).length });
        previous = data;
      } catch {
        if (signal.aborted) return;
        previous = [];
        show({ failed: true, rows: [] });
      }
      timer = setTimeout(poll, 10000);
    }
    show(null);
    poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [paused, instances]);
  const options = [{ label: "All hosts", value: "" }, ...hosts.map(h => ({ label: h.Host, value: encodeURIComponent(h.Host) }))];
  const key = sort.sortingColumn.sortingField;
  const rows = (sample?.rows || []).filter(r => (!host || encodeURIComponent(r.host) === host) &&
    [r.name, r.host, r.id, r.type, r.state].join(" ").toLowerCase().includes(query.toLowerCase())).sort((a, b) => {
      if (a[key] == null || b[key] == null) return Number(a[key] == null) - Number(b[key] == null);
      const diff = typeof a[key] === "number" ? a[key] - b[key] : a[key].localeCompare(b[key]);
      return (sort.isDescending ? -diff : diff) || a.id - b.id;
    });
  return <SpaceBetween size="s">
    <SpaceBetween direction="horizontal" size="s" alignItems="center">
      <StatusIndicator type={sample?.failed ? "error" : paused ? "stopped" : sample ? "success" : "in-progress"}>
        {paused ? "Paused" : sample?.failed ? "Read failed" : sample ? "Polling every 10 seconds" : "Reading guest usage"}
        {sample?.time && " · Sampled at " + sample.time}
      </StatusIndicator>
      <Button onClick={() => pause(!paused)}>{paused ? "Resume updates" : "Pause updates"}</Button>
      <Select ariaLabel="Limit to host" placeholder="Unknown host" options={options}
        selectedOption={options.find(o => o.value === (host || "")) || null}
        onChange={e => { location.hash = "usage" + (e.detail.selectedOption.value ? "/" + e.detail.selectedOption.value : ""); }} />
    </SpaceBetween>
    {sample?.failed ? <Alert type="error">Usage unavailable. {paused ? "Resume to retry." : "Retrying in ten seconds."}</Alert> :
      sample && (sample.count !== instances.length || sample.rows.some(r => r.state === "Unavailable")) &&
      <Alert type="warning">Live guest identities or placement differ from inventory. Refresh before comparing hosts.</Alert>}
    <Table loading={!sample && !paused} loadingText="Reading live guest usage" wrapLines stickyHeader
      items={rows} trackBy="id" columnDefinitions={columns} sortingColumn={sort.sortingColumn}
      sortingDescending={sort.isDescending} onSortingChange={e => order(e.detail)}
      header={<Header variant="h2" counter={"(" + rows.length + ")"}
        description="Rates use two running samples. Missing values and reset counters show a dash. Root disk usage is available for containers only.">Guest resources</Header>}
      filter={<TextFilter filteringText={query} filteringAriaLabel="Filter guest usage" filteringPlaceholder="Find a guest, ID, type, state or host"
        onChange={e => filter(e.detail.filteringText)} />} empty={sample?.failed ? "No current readings" : "No matching guests"} />
  </SpaceBetween>;
}
