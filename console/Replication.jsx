import InlineDetails from "./InlineDetails";
import React, { useEffect, useState } from "react";
import { Alert, Button, Checkbox, ExpandableSection, Link, SpaceBetween, StatusIndicator, Table } from "@cloudscape-design/components";
import TaskLog from "./TaskLog";
import { activityRows, concurrentBackups, date, replicationOverview } from "./data";

function Attempts({ attempts, tasks, backups }) {
  const [task, open] = useState(null);
  const [only, filter] = useState(false);
  const rows = attempts.map(a => ({ ...a, matches: tasks && concurrentBackups(a, tasks) }));
  return <ExpandableSection headerText={"Observed replication attempts (" + rows.length + ")"}>
    <SpaceBetween size="s">
      <div>Latest 50 completed attempts seen on this page. Proxmox reports only the latest attempt per job.
        Sampling can miss runs. Times use the reported start and duration.</div>
      <div>Matches use recent completed backup tasks on the source host. Open the backup log to check guest
        membership. Timing alone cannot establish a lock conflict.</div>
      <Checkbox checked={only} disabled={!tasks} onChange={e => filter(e.detail.checked)}>Only overlaps with recent backups</Checkbox>
      <Table variant="embedded" wrapLines items={only && tasks ? rows.filter(a => a.matches.length) : rows}
        empty="No matching attempts observed."
        columnDefinitions={[
          { id: "job", header: "Job", cell: a => <Link href={"#replication/" + encodeURIComponent(a.job)}>{a.job}</Link> },
          { id: "route", header: "Route", cell: a => a.source + " → " + a.target },
          { id: "start", header: "Started", cell: a => date(a.start) },
          { id: "duration", header: "Duration", cell: a => a.duration.toFixed(2) + " s" },
          { id: "result", header: "Result", cell: a => a.result },
          { id: "backup", header: "Concurrent host backups", cell: a => !a.matches ? "Feed unavailable" :
            !a.matches.length ? "None observed" : <SpaceBetween size="xxs">{a.matches.map(t =>
              <Link key={t.ref} href={"#runs/" + t.ref} onFollow={e => { e.preventDefault(); open(activityRows([t])[0]); }}>{date(t.starttime)} · {t.status || "Unknown"}</Link>)}</SpaceBetween> },
        ]} />
      {task && <InlineDetails key={task.ref} closeLabel="Close backup" onClose={() => open(null)}
        title={"Backup on " + task.Host + " · " + task.Started}>
        <TaskLog key={task.ref} task={task} rows={[]} backups={backups} />
      </InlineDetails>}
      <Link href="#schedules">Compare upcoming starts</Link>
    </SpaceBetween>
  </ExpandableSection>;
}

export default function Replication({ inventory, tasks, children, detail }) {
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
      const time = new Date().toLocaleTimeString();
      show(previous => ({ ...replicationOverview(inventory, reports,
        previous?.inventory === inventory ? previous.attempts : []), inventory, failed, time }));
      timer = setTimeout(poll, 10000);
    }
    poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [inventory, retry]);
  const rows = sample?.inventory === inventory ? sample.rows : replicationOverview(inventory, []).rows;
  const review = rows.filter(r => !["Last sync succeeded", "Running", "Disabled"].includes(r.Result));
  const count = result => rows.filter(r => r.Result === result).length;
  return <SpaceBetween size="s">
    <SpaceBetween direction="horizontal" size="s" alignItems="center">
      <StatusIndicator type={!sample ? "in-progress" : review.length || sample.failed.length ? "warning" : "info"}>
        {!sample ? "Reading replication jobs" :
          `${count("Last sync succeeded")} last succeeded · ${count("Running")} running · ${count("Disabled")} disabled · ${review.length} to review · Read at ${sample.time}`}
      </StatusIndicator>
      <Button onClick={() => reload(n => n + 1)}>Recheck jobs</Button>
      {detail == null && <Button onClick={() => focus(!attention)}>{attention ? "Show all jobs" : "Needs review"}</Button>}
    </SpaceBetween>
    {!!sample?.failed.length && <Alert type="warning">Replication status unavailable for {sample.failed.join(", ")}. Retrying in ten seconds.</Alert>}
    {detail == null && sample?.inventory === inventory && <Attempts attempts={sample.attempts} tasks={tasks} backups={inventory.backups} />}
    {children(attention ? review : rows, rows)}
  </SpaceBetween>;
}
