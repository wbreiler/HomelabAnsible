import React, { useEffect, useState } from "react";
import { Alert, Button, ExpandableSection, Link, SpaceBetween, StatusIndicator, Table, TextFilter } from "@cloudscape-design/components";
import { haOverview } from "./data";

export default function HighAvailability({ inventory, children, placement, detail }) {
  const [sample, show] = useState({});
  const [version, retry] = useState(0);
  const [attention, focus] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    let timer;
    async function read(view) {
      const response = await fetch("/cluster/" + view, { signal });
      if (response.status === 401) location.assign("/");
      if (!response.ok) throw Error();
      const data = await response.json();
      if (!Array.isArray(data)) throw Error();
      return data;
    }
    async function poll() {
      const [status, rules] = await Promise.allSettled([read("hastatus"), read("affinity")]);
      if (signal.aborted) return;
      try {
        const overview = haOverview(inventory, status.value, rules.value);
        show({ ...overview, status: status.value, rules: rules.value, time: new Date().toLocaleTimeString() });
      } catch {
        show({ rows: haOverview(inventory).rows });
      }
      timer = setTimeout(poll, 5000);
    }
    poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [inventory, version]);

  const rows = sample.rows || haOverview(inventory).rows;
  const maintenance = sample.maintenance?.filter(m => m.state !== "No request") || [];
  const matched = rows.filter(r => r.Result === "At target").length;
  const review = rows.filter(r => r.Attention || !["At target", "Ignored"].includes(r.Result));
  return <SpaceBetween size="s">
    <SpaceBetween direction="horizontal" size="s" alignItems="center">
      <StatusIndicator type={!sample.rows ? "in-progress" : !sample.status || !sample.rules || sample.missing?.length || maintenance.length || review.length ? "warning" : "success"}>
        {!sample.rows ? "Reading HA services" : !sample.status ? "HA status unavailable" :
          `${matched} of ${rows.length} at target · ${review.length} to review · Read at ${sample.time}`}
      </StatusIndicator>
      <Button onClick={() => retry(v => v + 1)}>Recheck HA</Button>
      {placement ? <Link href="#ha">High availability</Link> : <>
      {detail == null && <Button onClick={() => focus(!attention)}>{attention ? "Show all services" : "Needs review"}</Button>}
      <Link href="#affinity">HA rules</Link></>}
    </SpaceBetween>
    {sample.rows && (!sample.status || !sample.rules) && <Alert type="warning">
      Could not read {!sample.status && !sample.rules ? "HA status or rules" : !sample.status ? "HA status" : "HA rules"}.
      Retrying every five seconds. Refresh inventory if registration or placement changed.
    </Alert>}
    {sample.status && !!maintenance.length && <Alert type="warning">
      Check destination maintenance before moving guests · {maintenance.map(m => m.host + " (" + m.state + ")").join(", ")}
    </Alert>}
    {!!sample.missing?.length && <Alert type="warning">
      Active rules reference hosts outside this inventory ({sample.missing.join(", ")}). Check HA rules before moving guests.
    </Alert>}
    {!placement && detail == null && sample.status && <ExpandableSection headerText="Cluster manager, quorum and fencing">
      <div>HA maintenance · {sample.maintenance.map(m => m.host + " (" + m.state + ")").join(", ")}</div>
      <Table variant="embedded" wrapLines items={sample.status.filter(r => r.type !== "service")}
        empty="No cluster manager information reported"
        columnDefinitions={["id", "node", "status"].map(key => ({ id: key, header: key, cell: r => r[key] ?? "—" }))} />
    </ExpandableSection>}
    {placement ? <PlacementRules sample={sample} /> : children(attention ? review : rows, rows)}
  </SpaceBetween>;
}

function PlacementRules({ sample }) {
  const [query, filter] = useState("");
  if (!sample.placements) return null;
  const items = sample.placements.filter(({ rule, members }) =>
    [...Object.values(rule), ...members.map(m => m.guest?.Name)].join(" ").toLowerCase().includes(query.trim().toLowerCase()));
  return <SpaceBetween size="s">
    <TextFilter filteringText={query} filteringAriaLabel="Filter HA rules" filteringPlaceholder="Rule, guest, service or host"
      onChange={({ detail }) => filter(detail.filteringText)} />
    <div>Host state comes from inventory. Reported hosts come from HA. A match does not establish migration eligibility.</div>
    {!items.length && (sample.placements.length ? "No matching rules" : "No rules reported")}
    {items.map(({ rule, enabled, members, nodes }) =>
      <ExpandableSection key={rule.rule} variant="container" headerText={rule.rule}
        headerDescription={[enabled ? "Enabled" : "Disabled", rule.type, rule.affinity,
          rule.type === "node-affinity" && (Number(rule.strict) ? "Strict" : "Preferred"),
          rule.order != null && "Order " + rule.order, rule.resources, rule.nodes].filter(Boolean).join(" · ")}>
        <SpaceBetween size="s">
          {!!nodes.length && <Table variant="embedded" items={nodes} columnDefinitions={[
            { header: "Host", cell: n => n.state === "Outside inventory" ? n.host :
              <Link href={"#nodes/" + encodeURIComponent(n.host)}>{n.host}</Link> },
            { header: "Priority", cell: n => n.priority ?? "Default" },
            { header: "Inventory state", cell: n => n.state },
          ]} />}
          <Table variant="embedded" items={members} empty="No services listed" wrapLines columnDefinitions={[
            { header: "Service", cell: m => m.live || m.configured ?
              <Link href={"#ha/" + encodeURIComponent(m.resource)}>{m.resource}</Link> : m.resource },
            { header: "Instance", cell: m => m.guest ?
              <Link href={"#instances/" + m.guest.ID}>{m.guest.Name}</Link> : "Outside inventory" },
            { header: "Inventory host", cell: m => m.guest?.Host || "—" },
            { header: "Reported host", cell: m => !sample.status ? "Unavailable" : !m.live ? "No service report" :
              m.outside ? <StatusIndicator type="warning">{m.live.node} outside strict rule</StatusIndicator> : m.live.node || "Unknown" },
            { header: "Requested", cell: m => m.live?.request_state || "—" },
            { header: "Observed", cell: m => m.live?.crm_state || "—" },
          ]} />
        </SpaceBetween>
      </ExpandableSection>)}
  </SpaceBetween>;
}
