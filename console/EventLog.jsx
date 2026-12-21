import React, { useEffect, useState } from "react";
import { Alert, Button, SpaceBetween, Spinner, TextFilter } from "@cloudscape-design/components";

export default function EventLog({ url, replication = false }) {
  const [page, show] = useState(null);
  const [history, navigate] = useState([]);
  const [paused, pause] = useState(false);
  const [query, search] = useState("");
  const [error, fail] = useState("");
  const [retry, refresh] = useState(0);
  const end = history.at(-1) ?? "latest";
  const live = end === "latest" && !paused;
  useEffect(() => {
    if (paused) return;
    const controller = new AbortController();
    const { signal } = controller;
    let timer;
    async function read() {
      try {
        const res = await fetch(url + "?end=" + end, { signal });
        if (res.status === 401) return location.assign("/");
        const result = await res.json();
        if (!res.ok) throw Error(result.error || "Log unavailable.");
        if (signal.aborted) return;
        show({ ...result, time: new Date().toLocaleTimeString() });
        fail("");
      } catch (e) {
        if (signal.aborted) return;
        fail(e.message);
      }
      if (live) timer = setTimeout(read, 5000);
    }
    read();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [url, end, paused, live, retry]);

  function go(next) {
    navigate(next);
    show(null);
    fail("");
    pause(false);
    refresh(v => v + 1);
  }
  const matches = page?.rows.filter(r => r.Event.toLowerCase().includes(query.toLowerCase())).reverse();
  return <SpaceBetween size="s">
    <SpaceBetween direction="horizontal" size="xs">
      {end === "latest" && <Button disabled={!page} onClick={() => pause(!paused)}>{paused ? "Resume" : "Pause"}</Button>}
      <Button disabled={!page?.start || !!error} onClick={() => go(history.length ? [...history, page.start] : [page.end, page.start])}>Older</Button>
      <Button disabled={history.length < 2} onClick={() => go(history.slice(0, -1))}>Newer</Button>
      <Button onClick={() => go([])}>Latest events</Button>
    </SpaceBetween>
    {error && <Alert type="warning">{error} {page && "Displayed entries are stale."} {live && "Retrying every 5 seconds."}</Alert>}
    {!page && !error && <Spinner />}
    {page && <div role="status">
      {error ? "Unavailable" : live ? "Live · every 5 seconds" : paused ? "Paused" : "History"}
      {" · Read at "}{page.time} · {matches.length} of {page.rows.length} shown · {page.total} in current log
    </div>}
    <TextFilter filteringText={query} filteringAriaLabel={replication ? "Filter replication events" : "Filter firewall events"}
      filteringPlaceholder={replication ? "Search this page of the job log" : "Search this page by address, port or action"}
      onChange={e => search(e.detail.filteringText)} />
    {page && <div className="job-output task-output" role="region" aria-label={replication ? "Replication events, newest first" : "Firewall events, newest first"} tabIndex={0}>
      {matches.map(row => <div key={row.Line}><span>{row.Line}</span><code>{row.Event}</code></div>)}
      {!matches.length && (page.rows.length ? "No matching events on this page." : "No recorded guest events on this page.")}
    </div>}
    <div>Newest first. Each page shows up to 200 entries from the current host. Log rotation or busy periods can cause gaps.
      {replication ? "A new run can replace this log." : "An empty log does not establish that traffic was allowed."}</div>
  </SpaceBetween>;
}
