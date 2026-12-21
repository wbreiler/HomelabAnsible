import React, { useEffect, useState } from "react";
import { Alert, Button, Header, Link, SpaceBetween, Spinner } from "@cloudscape-design/components";
import { date } from "./data";
import { launchStatus } from "./launch";
import TaskLog from "./TaskLog";

export default function LaunchStatus({ job, host, inventory }) {
  const [report, show] = useState(null);
  const [task, select] = useState(null);
  const [version, refresh] = useState(0);
  const { status, updated } = job;
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    let timer;
    async function poll() {
      try {
        const live = status === "applying";
        const query = new URLSearchParams({ host, vmid: job.spec.slot, since: job.created, until: updated });
        const [guests, activity] = await Promise.all(["/cluster/usage", live ? "/activity" : "/activity/archive?" + query].map(async url => {
          const res = await fetch(url, { signal, cache: "no-store" });
          if (res.status === 401) location.assign("/");
          if (!res.ok) throw Error();
          return res.json();
        }));
        if (signal.aborted) return;
        show({ ...launchStatus(job, host, guests, live ? activity : activity.rows), more: activity.more });
      } catch {
        if (signal.aborted) return;
        show({ message: "Cannot verify current guest and task information." });
      }
      if (status === "applying") timer = setTimeout(poll, 5000);
    }
    poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [job.id, status, updated, host, version]);

  const g = report?.guest;
  const known = g && inventory?.guests.some(x => x.vmid === g.vmid && x.type === g.type && x.name === g.name && x.node === g.node);
  return <SpaceBetween size="s">
    <Header variant="h3" actions={<Button onClick={() => refresh(v => v + 1)}>Check guest</Button>}>Current guest state</Header>
    {!report ? <Spinner /> : report.message ? <Alert type="warning">{report.message}</Alert> : <>
      <div>{g.name} · {g.vmid} · {g.node} · {g.status} · {g.uptime ?? "Unknown"} seconds uptime</div>
      {known ? <SpaceBetween size="xs" direction="horizontal">
        <Link href={"#instances/" + g.vmid}>Open instance</Link>
        <Link href={"#activity/archive?vmid=" + g.vmid}>Guest task history</Link>
      </SpaceBetween> : <Alert>Refresh the inventory to open this instance.</Alert>}
      <span>Matching create and start tasks during the job window. These are possible matches. A running VM may still be in its installer.</span>
      {report.more && <Alert type="warning">Only the first 50 archive results were checked. Use guest task history for older entries.</Alert>}
      {!report.tasks.length && "No matching tasks in these results."}
      {report.tasks.map(t => <Button key={t.ref} onClick={() => select(t)}>
        {t.type} · {date(t.starttime)} · {t.status || (t.endtime ? "Ended" : "In progress")}
      </Button>)}
      {task && <TaskLog key={task.ref} task={{ Task: task.type, Resource: task.id, Host: task.node, ref: task.ref }} rows={[]} />}
    </>}
  </SpaceBetween>;
}
