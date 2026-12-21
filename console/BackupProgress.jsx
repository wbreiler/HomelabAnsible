import React, { useState } from "react";
import { Header, Link, ProgressBar, SpaceBetween, StatusIndicator, Table, TextFilter } from "@cloudscape-design/components";
import { backupResults } from "./backupRun";

export default function BackupProgress({ run, done, backups = [] }) {
  const [query, filter] = useState("");
  const rows = backupResults(run, done, backups);
  const count = result => rows.filter(r => r.result === result).length;
  return <SpaceBetween size="xs">
    <Header variant="h3">Guest backup results</Header>
    <div role="status">{count("Finished")} finished · {count("Failed")} failed · {count("Incomplete")} incomplete · {count("In progress")} in progress</div>
    <Table variant="embedded" wrapLines
      filter={<TextFilter filteringAriaLabel="Filter guest backup results" filteringPlaceholder="Find VMID, type, mode or result"
        filteringText={query} onChange={e => filter(e.detail.filteringText)} />}
      items={rows.filter(r => [r.id, r.type, r.type === "qemu" ? "VM" : "", r.mode, r.result].join(" ").toLowerCase().includes(query.toLowerCase()))}
      empty={query ? "No matches" : done ? "No recognized guest results. Check the task output." : "Waiting for guest events…"}
      columnDefinitions={[
        { id: "guest", header: "Guest", cell: r => (r.type === "lxc" ? "LXC " : r.type === "qemu" ? "VM " : "ID ") + r.id },
        { id: "result", header: "Result", cell: r => <StatusIndicator type={
          { Finished: "success", Failed: "error", Incomplete: "warning", "In progress": "in-progress" }[r.result]
        }>{r.result}</StatusIndicator> },
        ...(rows.some(r => r.transfer) ? [{ id: "transfer", header: "Last reported transfer", cell: r => r.transfer ?
          <ProgressBar value={r.transfer.percent} label={r.transfer.size}
            description={r.transfer.elapsed + " · Read " + r.transfer.read + " · Write " + r.transfer.write} /> : "—" }] : []),
        { id: "mode", header: "Mode", cell: r => r.mode || "—" },
        { id: "time", header: "Duration", cell: r => r.duration || "—" },
        { id: "warnings", header: "Warnings", cell: r => r.warnings ?? "—" },
        { id: "point", header: "PBS verification", cell: r => r.point ?
          <Link href={"#backups/" + encodeURIComponent(r.point.Volume)}>{r.point.Verification}</Link> :
          r.result !== "Finished" ? "—" : !r.archive ? "Not identified" : "No inventory match" },
      ]} />
    <div>Transfer progress does not confirm completion. Only recognized guest events appear here. Finished entries can have warnings.
      Refresh inventory for new PBS records. A completed task does not verify a restore.</div>
  </SpaceBetween>;
}
