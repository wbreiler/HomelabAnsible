import React, { useEffect, useState } from "react";
import { Alert, Button, SpaceBetween, StatusIndicator } from "@cloudscape-design/components";
import { replicationOverview } from "./data";

export default function Replication({ inventory, children }) {
  const [sample, show] = useState(null);
  const [retry, reload] = useState(0);
  const [attention, focus] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    let timer;
    async function poll() {
      const reports = new Map(), failed = [];
      await Promise.all(inventory.nodes.map(async ({ Host }) => {
        try {
          const res = await fetch("/inspect/host/" + encodeURIComponent(Host) + "/replication", { signal });
          if (res.status === 401) return location.assign("/");
          if (!res.ok) throw Error();
          const jobs = await res.json();
          if (!Array.isArray(jobs)) throw Error();
          reports.set(Host, jobs);
        } catch { failed.push(Host); }
      }));
      if (signal.aborted) return;
      show({ reports, failed, time: new Date().toLocaleTimeString() });
      timer = setTimeout(poll, 10000);
    }
    poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [inventory, retry]);
  const rows = replicationOverview(inventory, sample?.reports || []);
  const review = rows.filter(r => !["Last sync succeeded", "Running", "Disabled"].includes(r.Result));
  const count = result => rows.filter(r => r.Result === result).length;
  return <SpaceBetween size="s">
    <SpaceBetween direction="horizontal" size="s" alignItems="center">
      <StatusIndicator type={!sample ? "in-progress" : review.length || sample.failed.length ? "warning" : "info"}>
        {!sample ? "Reading replication jobs" :
          `${count("Last sync succeeded")} last succeeded · ${count("Running")} running · ${count("Disabled")} disabled · ${review.length} to review · Read at ${sample.time}`}
      </StatusIndicator>
      <Button onClick={() => reload(n => n + 1)}>Recheck jobs</Button>
      <Button onClick={() => focus(!attention)}>{attention ? "Show all jobs" : "Needs review"}</Button>
    </SpaceBetween>
    {!!sample?.failed.length && <Alert type="warning">Replication status unavailable for {sample.failed.join(", ")}. Retrying in ten seconds.</Alert>}
    {children(attention ? review : rows, rows)}
  </SpaceBetween>;
}
