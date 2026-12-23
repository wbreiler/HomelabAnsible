import React, { useEffect, useState } from "react";
import { Alert, Button, Checkbox, ExpandableSection, FormField, Input, Modal, SpaceBetween, Table } from "@cloudscape-design/components";

const messages = {
  planning: "Checking every active guest and combined destination capacity. No moves have started.",
  blocked: "Evacuation blocked. Resolve all blockers and review again. No guests moved.",
  draining: "Rechecking the approved guest list and destination capacity…",
  submitting: "Submitting one migration. Check the activity log if interrupted.",
  moving: "Waiting for Proxmox to finish the move and verify placement…",
  between: "Checking the next guest…",
  queued: "Waiting for the host to check packages…",
  checking: "Refreshing package indexes and checking dependencies…",
  approved: "Waiting for the host to accept the approved plan…",
  installing: "Installing updates. You can leave this page and return to check progress.",
  "confirm-reboot": "Updates installed. The host will stay online unless you confirm a reboot.",
  "reboot-approved": "Reboot confirmed. Waiting for the host to check both nodes for active tasks.",
  rebooting: "Waiting for a new boot, cluster quorum and Proxmox services. Dashboard access may drop temporarily.",
  rebooted: "Reboot verified. Both nodes are online and Proxmox services are active.",
  skipped: "Updates installed. No reboot requested.",
  completed: "Installation completed.",
  expired: "The request expired. Start a new review.",
  current: "No package changes found at the last check.",
};

function Evacuation({ job, submit, sending }) {
  const [accepted, setAccepted] = useState([]);
  const services = job.moves.filter(m => m.access).map(m => m.spec.name);
  const ready = job.status === "evacuation" && job.challenge && job.mine;
  return <SpaceBetween size="s">
    <strong>{job.moved} of {job.moves.length} guests moved from {job.moves[0]?.spec.host || "this host"} to {job.target}</strong>
    {!!job.moves.length && <Table variant="embedded" wrapLines items={job.moves}
      columnDefinitions={[
        { id: "guest", header: "Guest", cell: m => m.spec.id + " · " + m.spec.name },
        { id: "move", header: "Migration", cell: m => m.block || <ExpandableSection headerText={m.mode}>
          {m.notes.map((note, i) => <div key={i}>{note}</div>)}</ExpandableSection> },
      ]} />}
    {job.moves.some(m => m.block) && <div>Capacity totals exclude blocked guests.</div>}
    {job.totals.map(r => <div key={r.resource}>{r.resource} · {(r.required / 2 ** 30).toFixed(1)} GiB required
      / {(r.free / 2 ** 30).toFixed(1)} GiB available {r.required > r.free && <strong> · Insufficient capacity</strong>}</div>)}
    {ready && <>
      <Alert type="warning">Containers restart during migration. Guests stay on {job.target}.
        If any move fails, installation stops. Reboot requires separate confirmation.</Alert>
      {services.map(name => <Checkbox key={name} checked={accepted.includes(name)}
        onChange={e => setAccepted(old => e.detail.checked ? [...old, name] : old.filter(n => n !== name))}>
        I can reach Proxmox independently if moving {name} disconnects me.
      </Checkbox>)}
      <Button variant="primary" disabled={sending || !job.online || !services.every(name => accepted.includes(name))}
        onClick={() => submit({ action: "evacuate", id: job.id, challenge: job.challenge, access: services })}>
        {job.moves.length ? "Move guests and install updates" : "Install updates on empty host"}
      </Button>
    </>}
  </SpaceBetween>;
}

function Maintenance({ host }) {
  const [job, show] = useState(null);
  const [error, report] = useState("");
  const [name, type] = useState("");
  const [offline, unavailable] = useState(false);
  const [dismissed, dismiss] = useState("");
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
    dismiss("");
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
  const confirm = job?.status === "confirm-reboot" && job.challenge && job.mine;
  const elsewhere = job?.busy && job.busy !== host;
  return <SpaceBetween size="s">
    <div>Review refreshes package indexes on {host}. Installation can restart services and interrupt access.
      Guest packages stay unchanged. Rebooting requires a separate confirmation after installation.</div>
    {error && <Alert type="error">{error}</Alert>}
    {job && !job.online && !["installing", "checking", "rebooting"].includes(job.status) &&
      <Alert type="warning">Waiting for the host worker to check in.</Alert>}
    {elsewhere && <Alert>Maintenance is active on {job.busy}. Only one host can run at a time.</Alert>}
    {job?.error && <Alert type="error">{job.error}</Alert>}
    {messages[job?.status] && <Alert type={["completed", "rebooted"].includes(job.status) ? "success" : "info"}>
      {messages[job.status]}
      {["installing", "rebooting"].includes(job.status) && Date.now() > job.until * 1000 && " Result pending. Check the worker before taking other action."}
    </Alert>}
    {job?.reboot && <Alert type="warning">The host reports that a reboot is required.</Alert>}
    {job?.moves && <Evacuation key={job.id} job={job} submit={submit} sending={sending} />}
    {confirm && <>
      <Button onClick={() => dismiss("")}>Review reboot</Button>
      <Modal visible={dismissed !== job.challenge}
        onDismiss={() => dismiss(job.challenge)} closeAriaLabel="Close reboot confirmation"
        header={"Are you sure you want to reboot " + host + "?"}
        footer={<SpaceBetween direction="horizontal" size="s">
          <Button disabled={sending} onClick={() => submit({ action: "skip", id: job.id })}>Keep running</Button>
          <span className="host-reboot"><Button variant="primary" disabled={sending || !job.online}
            onClick={() => submit({ action: "reboot", id: job.id, confirm: host, challenge: job.challenge })}>
            Reboot {host} now
          </Button></span>
        </SpaceBetween>}>
        {job.error && <Alert type="error">{job.error}</Alert>}
        <Alert type="warning" header="This will take the host offline">
          The worker will check that {host} is still empty. Host connections will drop. Confirmation expires at {new Date(job.until * 1000).toLocaleTimeString()}.
        </Alert>
      </Modal>
    </>}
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
      <SpaceBetween direction="horizontal" size="s">
        <Button variant="primary" disabled={!job.online || sending || name !== host}
          onClick={() => submit({ action: "install", id: job.id, confirm: name })}>Install updates on {host}</Button>
        <Button disabled={!job.online || sending || name !== host}
          onClick={() => submit({ action: "install-reboot", id: job.id, confirm: name })}>Update and reboot…</Button>
      </SpaceBetween>
      <div>Update and reboot starts with an evacuation plan. Review all moves before installing. Stopped guests stay in place.</div>
    </>}
  </SpaceBetween>;
}

export default function HostUpdates({ host }) {
  const [open, toggle] = useState(false);
  return <ExpandableSection headerText="Host updates" expanded={open} onChange={e => toggle(e.detail.expanded)}>
    {open && <Maintenance key={host} host={host} />}
  </ExpandableSection>;
}
