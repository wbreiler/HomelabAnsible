import React, { useState } from "react";
import { Alert, Button, CopyToClipboard, Header, Link, Select, SpaceBetween, StatusIndicator, Table } from "@cloudscape-design/components";
import { date, guestKinds, matchesBackup, retentionCommand } from "./data";

export default function Retention({ options, backups }) {
  const [selection, select] = useState("");
  const [report, setReport] = useState(null);
  const [busy, wait] = useState(false);
  const [failed, fail] = useState(false);
  const target = options.find(o => o.value === selection) || (options.length === 1 && !selection ? options[0] : null);
  const guest = target?.guest;
  const command = target && retentionCommand(guest, target.job);
  const matches = data => target && data?.job === target.job && data.id === guest.ID &&
    data.kind === guestKinds[guest.Type] && data.host === guest.Host && data.name === guest.Name;
  async function check() {
    select(target.value);
    wait(true); fail(false); setReport(null);
    try {
      const res = await fetch("/inspect/guest/" + guest.ID + "/retention?job=" + encodeURIComponent(target.job));
      if (res.status === 401) return location.assign("/");
      if (!res.ok) throw Error();
      const data = await res.json();
      if (!matches(data) || !Array.isArray(data.rows)) throw Error();
      setReport(data);
    } catch { fail(true); }
    finally { wait(false); }
  }
  if (!options.length) return null;
  const rows = matches(report) ? report.rows : null;
  const count = mark => rows.filter(r => r.mark === mark).length;
  return <SpaceBetween size="xs">
    <Header variant="h3" description="Check this schedule against all existing backups for the guest ID and type, including manual backups. A reused ID can include older guests. Nothing will be deleted.">Retention preview</Header>
    <Select ariaLabel="Guest and backup job" options={options} filteringType="auto" disabled={busy}
      selectedOption={target || null} placeholder="Choose a guest and backup job" empty="No matching schedule"
      onChange={e => { select(e.detail.selectedOption.value); setReport(null); fail(false); }} />
    <Button onClick={check} disabled={!target} loading={busy}>{rows ? "Recheck retention" : "Preview retention"}</Button>
    {command && <CopyToClipboard variant="inline" wrapText textToCopy={command} copyButtonAriaLabel="Copy retention preview"
      copySuccessText="Command copied" copyErrorText="Select the command and copy it manually" />}
    {(failed || (report && !rows)) && <Alert type="warning">Cannot verify retention. Refresh inventory and check guest placement, schedule membership and backup access.</Alert>}
    {rows && <>
      <div>Checked {date(report.checked)} · {report.policy.replaceAll(",", ", ")}. Results can change after the next backup.</div>
      <Table variant="embedded" wrapLines items={rows} empty="No recovery points reported for this backup group."
        header={<StatusIndicator type={count("remove") ? "warning" : "info"}>
          {count("keep")} keep · {count("protected")} protected · {count("remove")} would remove
        </StatusIndicator>}
        columnDefinitions={[
          { id: "time", header: "Recovery point", cell: r => {
            const points = backups.filter(b => matchesBackup(guest, b) &&
              b.Volume === [b.Storage, b.Format.slice(4), guest.ID, r.ctime].join("/"));
            return points.length === 1 ? <Link href={"#backups/" + encodeURIComponent(points[0].Volume)}>{date(r.ctime)}</Link> : date(r.ctime);
          } },
          { id: "decision", header: "Proxmox preview", cell: r => r.mark === "remove" ?
            <StatusIndicator type="warning">Would remove</StatusIndicator> : r.mark === "protected" ? "Protected" : "Keep" },
        ]} />
    </>}
  </SpaceBetween>;
}
