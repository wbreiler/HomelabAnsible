import React, { useEffect, useState } from "react";
import { Alert, Button, ExpandableSection, Link, SpaceBetween, StatusIndicator, Table } from "@cloudscape-design/components";
import { haOverview } from "./data";

export default function HighAvailability({ inventory, children }) {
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
  const matched = rows.filter(r => r.Result === "At target").length;
  const review = rows.filter(r => r.Attention || !["At target", "Ignored"].includes(r.Result));
  return <SpaceBetween size="s">
    <SpaceBetween direction="horizontal" size="s" alignItems="center">
      <StatusIndicator type={!sample.rows ? "in-progress" : !sample.status || !sample.rules || review.length ? "warning" : "success"}>
        {!sample.rows ? "Reading HA services" : !sample.status ? "HA status unavailable" :
          `${matched} of ${rows.length} at target · ${review.length} to review · Read at ${sample.time}`}
      </StatusIndicator>
      <Button onClick={() => retry(v => v + 1)}>Recheck HA</Button>
      <Button onClick={() => focus(!attention)}>{attention ? "Show all services" : "Needs review"}</Button>
      <Link href="#affinity">HA rules</Link>
    </SpaceBetween>
    {sample.rows && (!sample.status || !sample.rules) && <Alert type="warning">
      Could not read {!sample.status && !sample.rules ? "HA status or rules" : !sample.status ? "HA status" : "HA rules"}.
      Retrying every five seconds. Refresh inventory if registration or placement changed.
    </Alert>}
    {!!sample.missing?.length && <Alert type="warning">
      Active rules reference hosts outside this inventory ({sample.missing.join(", ")}). Check HA rules before moving guests.
    </Alert>}
    {sample.status && <ExpandableSection headerText="Cluster manager, quorum and fencing">
      <Table variant="embedded" wrapLines items={sample.status.filter(r => r.type !== "service")}
        empty="No cluster manager information reported"
        columnDefinitions={["id", "node", "status"].map(key => ({ id: key, header: key, cell: r => r[key] ?? "—" }))} />
    </ExpandableSection>}
    {children(attention ? review : rows, rows)}
  </SpaceBetween>;
}
