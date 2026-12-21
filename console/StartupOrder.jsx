import React, { useState } from "react";
import { Alert, Link, SegmentedControl, SpaceBetween, Table, TextFilter } from "@cloudscape-design/components";
import { hostSequence } from "./data";

export default function StartupOrder({ data }) {
  const [mode, choose] = useState("start");
  const [query, search] = useState("");
  const shutdown = mode === "stop";
  const rows = hostSequence(data.guests, shutdown);
  const incomplete = rows.some(g => g.unavailable);
  return <SpaceBetween size="s">
    <SegmentedControl label="Host operation" selectedId={mode} onChange={e => choose(e.detail.selectedId)}
      options={[{ id: "start", text: "Start at boot" }, { id: "stop", text: "Host shutdown" }]} />
    <strong>{rows.filter(g => g.position).length} in sequence · {rows.filter(g => g.ha).length} managed by HA
      {!shutdown && " · Initial host delay " + data.delay + " s"}</strong>
    {data.disarmed && <Alert type="warning">HA is disarmed in ignore mode. Registered guests follow local ordering.</Alert>}
    {incomplete && <Alert type="warning">Some settings are unavailable. Positions cover verified entries only. Refresh before maintenance.</Alert>}
    <div>{shutdown ? "Shutdown reverses priority and VMID order. It includes manual-start guests if running. Timeouts use the default host shutdown options." :
      "Lower priorities start first. Unspecified priorities follow in VMID order. Delay is the wait after launching each guest."}
      {" "}Guests at the same priority can run in parallel. Positions show dispatch order, not completion times.</div>
    <Table variant="embedded" wrapLines empty="No matching instances"
      items={rows.filter(g => [g.name, g.vmid, g.type, g.status, g.reason].join(" ").toLowerCase().includes(query.toLowerCase()))}
      filter={<TextFilter filteringAriaLabel="Filter startup sequence" filteringPlaceholder="Filter by name, ID, type or status"
        filteringText={query} onChange={e => search(e.detail.filteringText)} />}
      columnDefinitions={[
        { id: "position", header: "Sequence", cell: g => g.position ?? g.reason },
        { id: "guest", header: "Instance", cell: g => <><Link href={"#instances/" + g.vmid}>{g.name || g.vmid}</Link>
          <div>{g.type === "qemu" ? "VM" : "LXC"} {g.vmid}{g.ignored && " · HA ignored"}</div></> },
        { id: "state", header: "Now", cell: g => g.status },
        { id: "boot", header: "Start at boot", cell: g => g.unavailable ? "Unknown" : g.onboot ? "Enabled" : "Disabled" },
        { id: "order", header: "Priority", cell: g => g.unavailable ? "Unknown" : g.order ?? "Unspecified" },
        { id: "delay", header: shutdown ? "Shutdown timeout" : "Start delay",
          cell: g => g.unavailable ? "Unknown" : (shutdown ? g.down : g.up) + " s" },
      ]} />
    <div>HA targets follow <Link href="#hastatus">cluster policy</Link>. Current settings exclude <Link href="#pending">pending changes</Link>.
      This view does not start or stop guests.</div>
  </SpaceBetween>;
}
