import React, { useState } from "react";
import { Checkbox, Header, Link, ProgressBar, SpaceBetween, StatusIndicator, Table, TextFilter } from "@cloudscape-design/components";
import { backupResults } from "./backupRun";

export default function BackupProgress({ run, done, backups = [] }) {
  const [query, filter] = useState("");
  const [exclusions, limit] = useState(false);
  const rows = backupResults(run, done, backups);
  const count = result => rows.filter(r => r.result === result).length;
  return <SpaceBetween size="xs">
    <Header variant="h3">Guest backup results</Header>
    <div role="status">{count("Finished")} finished · {count("Failed")} failed · {count("Incomplete")} incomplete · {count("In progress")} in progress</div>
    <Table variant="embedded" wrapLines
      filter={<SpaceBetween size="xs"><TextFilter filteringAriaLabel="Filter guest backup results" filteringPlaceholder="Find VMID, device, mode, phase or result"
        filteringText={query} onChange={e => filter(e.detail.filteringText)} />
        <Checkbox checked={exclusions} onChange={e => limit(e.detail.checked)}>Reported exclusions only</Checkbox>
      </SpaceBetween>}
      items={rows.filter(r => (!exclusions || r.excluded) && [r.id, r.type, r.type === "qemu" ? "VM" : "", r.mode, r.phase, Object.entries(r.vm || {}).flat(), r.result, r.included, r.excluded, r.point?.Payload, r.point?.Verification].join(" ").toLowerCase().includes(query.toLowerCase()))}
      empty={query || exclusions ? "No matches" : done ? "No recognized guest results. Check the task output." : "Waiting for guest events…"}
      columnDefinitions={[
        { id: "guest", header: "Guest", cell: r => (r.type === "lxc" ? "LXC " : r.type === "qemu" ? "VM " : "ID ") + r.id },
        { id: "result", header: "Result", cell: r => <StatusIndicator type={
          { Finished: "success", Failed: "error", Incomplete: "warning", "In progress": "in-progress" }[r.result]
        }>{r.result}</StatusIndicator> },
        { id: "devices", header: "Task log selection", cell: r => r.included || r.excluded ? <>
          {r.included && <div>Included · {r.included.join(", ")}</div>}
          {r.excluded && <StatusIndicator type="warning">Excluded · {r.excluded.join(", ")}</StatusIndicator>}
        </> : "Not reported" },
        ...(rows.some(r => r.vm) ? [{ id: "vm", header: "VM backup events", cell: r => r.vm ?
          Object.entries(r.vm).map(([key, value]) => <div key={key}>{key === "Phase" ? <strong>{value}</strong> : key + " · " + value}</div>) : "—" }] : []),
        ...(rows.some(r => r.transfer || r.phase) ? [{ id: "transfer", header: "Last reported transfer", cell: r => r.phase ?
          <><strong>{r.phase}</strong>
            {r.upload && <><div>Processed · {r.upload.processed} in {r.upload.elapsed}</div>
              <div>Uploaded · {r.upload.uploaded}</div></>}
            {r.firstSync && <div>Initial sync · {r.firstSync}</div>}
            {r.finalSync && <div>Final sync · {r.finalSync}</div>}
            {r.resumedAfter && <div>Guest resumed after {r.resumedAfter}</div>}</> : r.transfer ?
          <ProgressBar value={r.transfer.percent} label={r.transfer.size}
            description={r.transfer.elapsed + " · Read " + r.transfer.read + " · Write " + r.transfer.write} /> : "—" }] : []),
        { id: "mode", header: "Mode", cell: r => r.mode || "—" },
        { id: "time", header: "Duration", cell: r => r.duration || "—" },
        { id: "warnings", header: "Warnings", cell: r => r.warnings ?? "—" },
        { id: "point", header: "PBS verification", cell: r => r.point ?
          <><Link href={"#backups/" + encodeURIComponent(r.point.Volume)}>{r.point.Verification}</Link>
            <div>{r.point.Payload}</div></> :
          r.result !== "Finished" ? "—" : !r.archive ? "Not identified" : "No inventory match" },
      ]} />
    <div>Transfer progress does not confirm completion. Only recognized guest events appear here. Finished entries can have warnings.
      Device IDs reflect explicit log messages. PBS filesystem metadata cannot verify individual mounts.
      Refresh inventory for new PBS records. A completed task does not verify a restore.</div>
  </SpaceBetween>;
}
