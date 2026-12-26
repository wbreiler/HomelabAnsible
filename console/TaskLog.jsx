import { taskDownload } from "./taskDownload";
import { migrationChunk } from "./migrationRun";
import BackupProgress from "./BackupProgress";
import { backupChunk } from "./backupRun";
import React, { useEffect, useRef, useState } from "react";
import { Alert, Button, Header, Link, Pagination, ProgressBar, SpaceBetween, StatusIndicator, TextFilter } from "@cloudscape-design/components";

export async function readPage(ref, start, signal) {
  const response = await fetch("/activity/" + ref + "?start=" + start, { signal });
  if (response.status === 401) return location.assign("/");
  const data = await response.json();
  if (!response.ok) throw Error(data.error || "Task log unavailable.");
  return data;
}

function DownloadLog({ taskRef, count, done }) {
  const [status, report] = useState("");
  const [error, fail] = useState("");
  const active = useRef(null);
  useEffect(() => () => active.current?.abort(), [taskRef]);
  async function download() {
    const controller = new AbortController();
    active.current = controller;
    const { signal } = controller;
    const progress = n => report(n + " of " + count + " lines");
    fail("");
    progress(0);
    try {
      const file = await taskDownload(count, start => readPage(taskRef, start, signal), progress);
      if (signal.aborted) return;
      const link = document.createElement("a");
      link.href = URL.createObjectURL(file);
      link.download = "nash-task-" + (done ? "complete-" : "snapshot-") + Date.now() + ".txt";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    } catch (e) {
      if (!signal.aborted) fail(e.message);
    } finally {
      active.current = null;
      report("");
    }
  }
  return <SpaceBetween size="xs">
    {status ? <SpaceBetween direction="horizontal" size="xs" alignItems="center">
      <StatusIndicator type="in-progress">{status}</StatusIndicator>
      <Button onClick={() => active.current?.abort()}>Cancel download</Button>
    </SpaceBetween> : <Button disabled={!count} iconName="download" onClick={download}>
      {done ? "Download all lines" : "Download snapshot"}
    </Button>}
    {error && <Alert type="error">{error}</Alert>}
  </SpaceBetween>;
}

function LogHistory({ taskRef, page, pages, turn, query }) {
  const [report, show] = useState(null);
  const [retry, refresh] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    readPage(taskRef, (page - 1) * 200, controller.signal).then(data => {
      if (!controller.signal.aborted) show({ page, lines: data.lines });
    }).catch(() => {
      if (!controller.signal.aborted) show({ page, error: true });
    });
    return () => controller.abort();
  }, [page, taskRef, retry]);
  const current = report?.page === page ? report : null;
  return <SpaceBetween size="xs">
    <Pagination currentPageIndex={page} pagesCount={pages} onChange={e => turn(e.detail.currentPageIndex)}
      ariaLabels={{ nextPageLabel: "Next log page", previousPageLabel: "Previous log page", pageLabel: n => "Log page " + n }} />
    {!current ? "Reading earlier output…" : current.error ?
      <Alert type="error" action={<Button onClick={() => { show(null); refresh(n => n + 1); }}>Retry</Button>}>
        Cannot read this log page. Reopen the task from the archive if it has expired.
      </Alert> :
      <div key={page} className="job-output task-output" role="region" aria-label="Earlier task output" tabIndex={0}>
        <LogLines lines={current.lines} query={query} empty="No output on this page." />
      </div>}
  </SpaceBetween>;
}

function LogLines({ lines, query, empty }) {
  const matches = query ? lines.filter(l => l.text.toLowerCase().includes(query.toLowerCase())) : lines;
  if (!matches.length) return query ? "No matching lines in this view." : empty;
  return matches.map(line => {
    const level = /^(?:TASK )?(ERROR|WARN(?:ING|INGS)?|OK)\b/i.exec(line.text.trimStart())?.[1].toUpperCase();
    return <div key={line.n} data-level={level}><span>{line.n}</span><code>{line.text}{line.truncated && " [truncated]"}</code></div>;
  });
}

export default function TaskLog({ task, rows, onTransfer, backups }) {
  const [run, record] = useState({ entries: [] });
  const backup = task.Task === "vzdump";
  const migration = ["vzmigrate", "qmigrate", "qmmove", "move_volume"].includes(task.Task);
  const [transferLog, sample] = useState({});
  const [lines, setLines] = useState([]);
  const [paused, pause] = useState(false);
  const [done, finish] = useState(false);
  const [result, setResult] = useState(null);
  const [query, filter] = useState("");
  const [page, turn] = useState(null);
  const [error, fail] = useState("");
  const cursor = useRef(0);
  const output = useRef(null);
  const follow = useRef(true);
  const candidates = task.Task === "hamigrate" && task.Resource ? rows.filter(x =>
    ["vzmigrate", "qmigrate"].includes(x.Task) && x.Resource === task.Resource &&
    x.Host === task.Host && x.start >= task.start && x.start - task.start < 300) : [];
  const transfer = candidates.length === 1 ? candidates[0] : null;

  useEffect(() => {
    if (paused || done) return;
    let timer;
    const controller = new AbortController();
    const { signal } = controller;
    async function read() {
      try {
        const data = await readPage(task.ref, cursor.current, signal);
        if (signal.aborted) return;
        fail("");
        if (data.lines.length) {
          cursor.current += data.lines.length;
          if (backup) record(previous => backupChunk(previous, data.lines));
          if (migration) sample(previous => migrationChunk(previous, data.lines));
          setLines(old => old.concat(data.lines).slice(-2000));
        }
        if (!data.more && !data.running) {
          setResult(data.result);
          finish(true);
          return;
        }
        timer = setTimeout(read, data.more ? 100 : 2000);
      } catch (e) {
        if (!signal.aborted) {
          fail(e.message);
          timer = setTimeout(read, 5000);
        }
      }
    }
    read();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [task.ref, paused, done, backup, migration]);

  function latest() {
    follow.current = true;
    if (page) turn(null);
    if (output.current) output.current.scrollTop = output.current.scrollHeight;
  }
  useEffect(() => { if (!page && follow.current) latest(); }, [lines, page, query]);
  const pages = Math.ceil(cursor.current / 200);
  return <SpaceBetween size="s">
    {backup && <BackupProgress run={run} done={done} backups={backups} />}
    {transferLog.phase && <SpaceBetween size="xs">
      <Header variant="h3">Transfer · {task.Host}{transferLog.target && " → " + transferLog.target}</Header>
      <StatusIndicator type={transferLog.phase === "Task error" ? "error" : transferLog.phase === "Task warnings" ? "warning" : "info"}>
        Last event · {transferLog.phase}
      </StatusIndicator>
      {Object.entries(transferLog.disks).map(([name, disk]) => <ProgressBar key={name} label={name}
        value={disk.percent} description={disk.sent + " of " + disk.size + (disk.elapsed ? " in " + disk.elapsed : "")} />)}
      {transferLog.estimate && <span>Last ZFS send estimate · {transferLog.estimate}</span>}
      {transferLog.memory && <span>VM state · {transferLog.memory}</span>}
      {transferLog.average && <span>Average speed · {transferLog.average}</span>}
      <div>Last reported measurements only. A full disk bar does not verify guest placement or power state.</div>
    </SpaceBetween>}
    <Header variant="h3" actions={<SpaceBetween direction="horizontal" size="xs">
      {!done && <Button onClick={() => pause(!paused)}>{paused ? "Resume" : "Pause"}</Button>}
      {cursor.current > 2000 && !page && <Button onClick={() => turn(1)}>Browse all pages</Button>}
      <Button onClick={latest}>Latest line</Button>
    </SpaceBetween>}>Task output</Header>
    {task.Task === "hamigrate" && <Alert type="info">
      This task requests HA placement. Proxmox logs the transfer separately.{" "}
      {transfer ? <>Check the source and start time before following this possible match.{" "}<Link href={"#activity/" + transfer.ref} onFollow={onTransfer ? e => {
        e.preventDefault();
        onTransfer(transfer);
      } : undefined}>Open {transfer.Task} output</Link></> :
        candidates.length > 1 ? "Multiple transfers match. Check Activity log for the correct task." :
        "Look for the guest’s migration task in Activity log."}
    </Alert>}
    {done && <StatusIndicator type={result || "info"}>
      {({ success: "Proxmox task succeeded", warning: "Proxmox task finished with warnings",
        error: "Proxmox task failed" })[result] || "Task exit result unavailable"}
    </StatusIndicator>}
    <StatusIndicator type={error ? "warning" : done || paused ? "info" : "in-progress"}>
      {paused ? (error ? error + " Paused." : "Paused") :
        error ? error + " Retrying in 5 seconds." : done ? "End of log" : "Live · every 2 seconds"}
      {" · "}{page ? "Browsing earlier output" : lines.length === 2000 ? "Last 2,000 lines" : lines.length + " lines"}
    </StatusIndicator>
    <TextFilter filteringText={query} filteringAriaLabel="Filter task output"
      filteringPlaceholder={page ? "Filter this page" : "Filter recent output"} onChange={e => filter(e.detail.filteringText)} />
    {page ? <LogHistory taskRef={task.ref} page={page} pages={pages} turn={turn} query={query} /> :
      <div ref={output} className="job-output task-output" role="region" aria-label="Task output" tabIndex={0}
        onScroll={e => { const el = e.currentTarget; follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 10; }}>
        <LogLines lines={lines} query={query} empty={done ? "No output recorded." : "Waiting for task output…"} />
      </div>}
    <SpaceBetween direction="horizontal" size="s" alignItems="center">
      <DownloadLog taskRef={task.ref} count={cursor.current} done={done} />
      <span>Includes all received lines, even when filtered. Check for private details before sharing.</span>
    </SpaceBetween>
  </SpaceBetween>;
}
