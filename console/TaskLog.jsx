import BackupProgress from "./BackupProgress";
import { backupChunk } from "./backupRun";
import React, { useEffect, useRef, useState } from "react";
import { Alert, Button, Header, Link, SpaceBetween, StatusIndicator } from "@cloudscape-design/components";

export default function TaskLog({ task, rows, onTransfer, backups }) {
  const [run, record] = useState({ entries: [] });
  const backup = task.Task === "vzdump";
  const [lines, setLines] = useState([]);
  const [paused, pause] = useState(false);
  const [done, finish] = useState(false);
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
        const response = await fetch("/activity/" + task.ref + "?start=" + cursor.current, { signal });
        if (response.status === 401) return location.assign("/");
        const data = await response.json();
        if (!response.ok) throw Error(data.error || "Task log unavailable.");
        if (signal.aborted) return;
        fail("");
        if (data.lines.length) {
          cursor.current += data.lines.length;
          if (backup) record(previous => backupChunk(previous, data.lines));
          setLines(old => old.concat(data.lines).slice(-2000));
        }
        if (!data.more && !data.running) {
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
  }, [task.ref, paused, done, backup]);

  function latest() {
    follow.current = true;
    output.current.scrollTop = output.current.scrollHeight;
  }
  useEffect(() => { if (follow.current) latest(); }, [lines]);
  return <SpaceBetween size="s">
    {backup && <BackupProgress run={run} done={done} backups={backups} />}
    <Header variant="h3" actions={<SpaceBetween direction="horizontal" size="xs">
      {!done && <Button onClick={() => pause(!paused)}>{paused ? "Resume" : "Pause"}</Button>}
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
    <StatusIndicator type={error ? "warning" : done || paused ? "info" : "in-progress"}>
      {error ? error + " Retrying in 5 seconds." : done ? "End of log" : paused ? "Paused" : "Live · every 2 seconds"}
      {" · "}{lines.length === 2000 ? "Last 2,000 lines" : lines.length + " lines"}
    </StatusIndicator>
    <div ref={output} className="job-output task-output" role="region" aria-label="Task output" tabIndex={0}
      onScroll={e => { const el = e.currentTarget; follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 10; }}>
      {lines.map(line => <div key={line.n}><span>{line.n}</span><code>{line.text}</code></div>)}
      {!lines.length && (done ? "No output recorded." : "Waiting for task output…")}
    </div>
  </SpaceBetween>;
}
