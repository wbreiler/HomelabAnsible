import React, { useEffect, useState } from "react";
import { Alert, Button, ExpandableSection, FormField, Input, SpaceBetween, Table } from "@cloudscape-design/components";

const messages = {
  queued: "Waiting for the host to check packages…",
  checking: "Refreshing package indexes and checking dependencies…",
  approved: "Waiting for the host to accept the approved plan…",
  installing: "Installing updates. You can leave this page and return to check progress.",
  completed: "Installation completed.",
  expired: "The request expired. Start a new review.",
  current: "No package changes found at the last check.",
};

function Maintenance({ host }) {
  const [job, show] = useState(null);
  const [error, report] = useState("");
  const [name, type] = useState("");
  const [offline, unavailable] = useState(false);
  const [sending, send] = useState(false);
  const [version, reload] = useState(0);
  const url = "/host-updates/" + encodeURIComponent(host);
  useEffect(() => { type(""); }, [job?.id]);
  useEffect(() => {
    const controller = new AbortController();
    let timer;
    async function poll() {
      try {
        const response = await fetch(url, { signal: controller.signal });
        if (!response.ok) throw Error();
        const data = await response.json();
        if (!controller.signal.aborted) { show(data); unavailable(false); }
      } catch {
        if (!controller.signal.aborted) { show(null); unavailable(true); }
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(poll, 4000);
      }
    }
    poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [url, version]);

  async function submit(body) {
    send(true);
    report("");
    type("");
    try {
      const response = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body) });
      if (!response.ok) report("Request declined. Check the latest host status and review again.");
    } catch {
      report("Request outcome unknown. Check the host status before retrying.");
    } finally {
      show(null);
      reload(v => v + 1);
      send(false);
    }
  }

  const review = job?.status === "review" && job.mine && !job.busy;
  const elsewhere = job?.busy && job.busy !== host;
  return <SpaceBetween size="s">
    <div>Review refreshes package indexes on {host}. Installation can restart services and interrupt access.
      Guests stay outside this update. Nash Cloud will not reboot the host.</div>
    {error && <Alert type="error">{error}</Alert>}
    {job && !job.online && job.status !== "installing" && job.status !== "checking" &&
      <Alert type="warning">Waiting for the host worker to check in.</Alert>}
    {elsewhere && <Alert>Maintenance is active on {job.busy}. Only one host can run at a time.</Alert>}
    {job?.error && <Alert type="error">{job.error}</Alert>}
    {messages[job?.status] && <Alert type={job.status === "completed" ? "success" : "info"}>
      {messages[job.status]}
      {job.status === "installing" && Date.now() > job.until * 1000 && " Result pending. Check the worker before taking other action."}
    </Alert>}
    {job?.reboot && <Alert type="warning">The host reports that a reboot is required. Schedule it separately.</Alert>}
    <Button disabled={!job?.online || !!job?.busy || sending} onClick={() => submit({ action: "review" })}>
      Review updates
    </Button>
    {!job && !sending && <span>{offline ? " Cannot read host update status. Retrying…" : " Waiting for update status…"}</span>}
    {job?.status === "review" && !job.mine && <Alert>Start a fresh review in this session to install.</Alert>}
    {!!job?.packages?.length && <Table variant="embedded" wrapLines items={job.packages}
      header={<strong>{job.packages.length} reviewed package {job.packages.length === 1 ? "change" : "changes"}</strong>}
      columnDefinitions={["Package", "Installed", "Candidate"].map((header, i) => ({
        id: header, header, cell: row => row[i] === "-" ? "New" : row[i],
      }))} />}
    {review && <>
      <FormField label={"Type " + host + " to confirm installation"}
        description={"Review expires at " + new Date(job.until * 1000).toLocaleTimeString() + ". A changed plan requires another review."}>
        <Input value={name} onChange={e => type(e.detail.value)} autoComplete={false} />
      </FormField>
      <Button variant="primary" disabled={!job.online || sending || name !== host}
        onClick={() => submit({ action: "install", id: job.id, confirm: name })}>Install updates on {host}</Button>
    </>}
  </SpaceBetween>;
}

export default function HostUpdates({ host }) {
  const [open, toggle] = useState(false);
  return <ExpandableSection headerText="Host updates" expanded={open} onChange={e => toggle(e.detail.expanded)}>
    {open && <Maintenance key={host} host={host} />}
  </ExpandableSection>;
}
