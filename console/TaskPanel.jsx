import React, { useState } from "react";
import { Alert, Button, Header, Pagination, SpaceBetween, Table, TextFilter, Toggle } from "@cloudscape-design/components";
import { activeGuestTasks, activityRows } from "./data";
import TaskLog from "./TaskLog";

export function GuestTaskLinks({ guest, tasks, follow, blocked }) {
  const runs = activeGuestTasks(guest, tasks, guest.Lock === "backup" || blocked);
  if (!runs.length) return null;
  return <SpaceBetween size="xs">
    {runs.map(t => <Button key={t.ref} variant="inline-link" onClick={() => follow(t)}>
      Follow {t.Resource ? t.Task + " · " + t.Resource : "host backup"} · {t.Started}
    </Button>)}
    {runs.some(t => !t.Resource) && <div>Host backup has no guest ID. Check guest events in the log.</div>}
  </SpaceBetween>;
}

export default function TaskPanel({ feed, error, selected, select, backups }) {
  const [query, search] = useState("");
  const [running, limit] = useState(false);
  const [page, turn] = useState(1);
  const rows = activityRows(feed || []);
  const task = selected && rows.find(r => r.ref === selected.ref);
  const matches = rows.filter(r => (!running || r.State === "In progress") &&
    [r.Task, r.Host, r.Resource, r.State].join(" ").toLowerCase().includes(query.trim().toLowerCase()));
  const pages = Math.max(1, Math.ceil(matches.length / 5));
  const current = Math.min(page, pages);
  return <SpaceBetween size="s">
    {error && <Alert type="warning">Recent tasks may be stale. Retrying in five seconds.</Alert>}
    {selected ? <>
      <Header variant="h3" actions={<Button onClick={() => select(null)}>Back to tasks</Button>}>
        {[selected.Task, selected.Resource, selected.Host, selected.Started].filter(Boolean).join(" · ")}
      </Header>
      {feed && !task && <Alert type="info">This task is outside recent activity. Its output may expire.</Alert>}
      <TaskLog key={selected.ref} task={task || selected} rows={rows} backups={backups} onTransfer={select} />
    </> : <Table variant="embedded" ariaLabels={{tableLabel:"Recent Proxmox tasks"}}
      loading={!feed && !error} loadingText="Loading tasks" empty={error ? "Tasks unavailable" : "No matching tasks"}
      items={matches.slice((current - 1) * 5, current * 5)}
      filter={<SpaceBetween direction="horizontal" size="s">
        <TextFilter filteringText={query} filteringAriaLabel="Filter recent tasks" filteringPlaceholder="Task, host, ID or state"
          onChange={({detail}) => { search(detail.filteringText); turn(1); }} />
        <Toggle checked={running} onChange={({detail}) => { limit(detail.checked); turn(1); }}>Running only</Toggle>
      </SpaceBetween>}
      pagination={pages > 1 && <Pagination pagesCount={pages} currentPageIndex={current}
        onChange={({detail}) => turn(detail.currentPageIndex)} />}
      columnDefinitions={[
        { header: "Task", cell: r => r.ref ? <Button variant="inline-link" onClick={() => select(r)}>{r.Task}</Button> : r.Task },
        ...["State","Host","Resource","Started"].map(key => ({ header: key, cell: r => r[key] || "–" }))
      ]} />}
  </SpaceBetween>;
}
