import React, { useEffect, useState } from "react";
import { Alert, Checkbox, Header, Link, Pagination, SpaceBetween, StatusIndicator, Table, TextFilter } from "@cloudscape-design/components";
import { bridgeCheck } from "./data";

export default function BridgeChecks({ adapters, hosts, guest, source, interfaces }) {
  const [reports, setReports] = useState(null);
  const [query, filter] = useState("");
  const [issues, toggle] = useState(false);
  const [page, turn] = useState(1);
  const hostNames = JSON.stringify(hosts.map(h => h.Host));
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setReports(null);
    Promise.all(JSON.parse(hostNames).map(async Host => {
      if (Host === source && interfaces) return interfaces;
      try {
        const response = await fetch("/inspect/host/" + encodeURIComponent(Host) + "/network", { signal });
        if (response.status === 401) location.assign("/");
        if (!response.ok) throw Error();
        return await response.json();
      } catch { return null; }
    })).then(data => { if (!signal.aborted) setReports(data); });
    return () => controller.abort();
  }, [hostNames, source, interfaces]);

  const checks = adapters.filter(a => !guest || String(a.ID) === guest).map(a => ({
    ...a, results: hosts.map((host, i) => bridgeCheck(a, reports?.[i])),
  }));
  const review = a => !a.results.length || a.results.some(r => r.type !== "success");
  const rows = checks.filter(a => (!issues || review(a)) &&
    [a.ID, a.Guest, a.Interface, a.State, a.Host, a.Bridge, a.VLAN, a.Trunks, ...a.results.map(r => r.text)]
      .join(" ").toLowerCase().includes(query.toLowerCase()));
  const pages = Math.ceil(rows.length / 15);
  const current = Math.min(page, pages || 1);
  return <SpaceBetween size="s">
    {guest && <Link href="#bridges">Show all adapters</Link>}
    {!hosts.length && <Alert type="warning">Host inventory unavailable.</Alert>}
    <Table wrapLines loading={!reports} loadingText="Reading host bridge configurations"
      items={rows.slice((current - 1) * 15, current * 15)}
      header={<Header variant="h2" counter={reports ? "(" + checks.filter(review).length + " of " + checks.length + " need review)" : undefined}
        description="Configured adapters may include pending changes. Results cover host bridge settings only. They cannot confirm switch trunks, reachability or migration eligibility.">
        Guest adapters by host
      </Header>}
      filter={<SpaceBetween size="xs">
        <TextFilter filteringText={query} filteringAriaLabel="Filter bridge checks" filteringPlaceholder="Find a guest, VLAN, bridge or port"
          onChange={e => { filter(e.detail.filteringText); turn(1); }} />
        <Checkbox checked={issues} onChange={e => { toggle(e.detail.checked); turn(1); }}>Needs review only</Checkbox>
      </SpaceBetween>}
      pagination={pages > 1 && <Pagination currentPageIndex={current} pagesCount={pages}
        ariaLabels={{ nextPageLabel: "Next adapters", previousPageLabel: "Previous adapters", pageLabel: n => "Page " + n }}
        onChange={e => turn(e.detail.currentPageIndex)} />}
      empty={issues || query ? "No matching adapters." : "No configured adapters in this inventory."}
      columnDefinitions={[
        { id: "guest", header: "Guest", cell: a => <Link href={"#instances/" + a.ID}>{a.Guest} ({a.ID})</Link> },
        { id: "nic", header: "Adapter", cell: a => a.State ? a.Interface + " · " + a.State : <Link href={"#networks/" + encodeURIComponent(a.ID + "|" + a.Interface)}>{a.Interface}</Link> },
        { id: "host", header: "Current host", cell: a => a.Host },
        { id: "bridge", header: "Bridge", cell: a => a.Bridge || "—" },
        { id: "tag", header: "VLAN", cell: a => a.VLAN + (a.Trunks ? " · Trunks " + a.Trunks : "") },
        ...hosts.map(({ Host }, i) => ({ id: "host-" + Host, header: <Link href={"#nodes/" + encodeURIComponent(Host)}>{Host}</Link>,
          cell: a => <StatusIndicator type={a.results[i].type}>{a.results[i].text}</StatusIndicator> })),
      ]} />
    <Link href="#migrations">Open migration checks</Link>
  </SpaceBetween>;
}
