import React, { useEffect, useRef, useState } from "react";
import { Alert, Button, CopyToClipboard, Link, SegmentedControl, SpaceBetween, Table, TextFilter } from "@cloudscape-design/components";
import { hostSequence, sequenceCheck } from "./data";

export default function StartupOrder({ data, host }) {
  const [mode, choose] = useState("start");
  return <SpaceBetween size="s">
    <SegmentedControl label="Host operation" selectedId={mode} onChange={e => choose(e.detail.selectedId)}
      options={[{ id: "start", text: "Start at boot" }, { id: "stop", text: "Host shutdown" }]} />
    <Sequence key={mode} mode={mode} data={data} host={host} />
  </SpaceBetween>;
}

function Sequence({ mode, data, host }) {
  const [query, search] = useState("");
  const [ids, select] = useState([]);
  const [reports, show] = useState({});
  const [running, busy] = useState(false);
  const controller = useRef(null);
  useEffect(() => () => controller.current?.abort(), []);
  const shutdown = mode === "stop";
  const rows = hostSequence(data.guests, shutdown);
  const incomplete = rows.some(g => g.unavailable);
  const visible = rows.filter(g => [g.name, g.vmid, g.type, g.status, g.reason].join(" ").toLowerCase().includes(query.toLowerCase()));
  const selected = rows.filter(g => ids.includes(g.vmid));
  const action = shutdown ? "shutdown" : "start";
  const completed = selected.filter(g => reports[g.vmid]);
  const passed = completed.filter(g => reports[g.vmid].result === "Passed");
  async function check() {
    const queue = [...selected];
    const { signal } = controller.current = new AbortController();
    busy(true);
    show({});
    async function worker() {
      while (queue.length && !signal.aborted) {
        const g = queue.shift();
        let result;
        try {
          const response = await fetch("/inspect/guest/" + g.vmid + "/power-check?action=" + action, { signal });
          if (response.status === 401) return location.assign("/");
          if (response.ok) result = await response.json();
        } catch { /* Report unavailable rows independently. */ }
        if (!signal.aborted) show(old => ({ ...old, [g.vmid]: sequenceCheck(g, host, shutdown, result || {}) }));
      }
    }
    await Promise.all([worker(), worker(), worker()]);
    if (!signal.aborted) busy(false);
  }
  return <SpaceBetween size="s">
    <strong>{rows.filter(g => g.position).length} in sequence · {rows.filter(g => g.ha).length} managed by HA
      {!shutdown && " · Initial host delay " + data.delay + " s"}</strong>
    {data.disarmed && <Alert type="warning">HA is disarmed in ignore mode. Registered guests follow local ordering.</Alert>}
    {incomplete && <Alert type="warning">Some settings are unavailable. Positions cover verified entries only. Refresh before maintenance.</Alert>}
    <div>{shutdown ? "Shutdown reverses priority and VMID order. It includes manual-start guests if running. Timeouts use the default host shutdown options." :
      "Lower priorities start first. Unspecified priorities follow in VMID order. Delay is the wait after launching each guest."}
      {" "}Guests at the same priority can run in parallel. Positions show dispatch order, not completion times.</div>
    <Table variant="embedded" wrapLines empty="No matching instances"
      items={visible} selectionType="multi" trackBy="vmid" selectedItems={selected}
      isItemDisabled={g => running || !sequenceCheck(g, host, shutdown)}
      ariaLabels={{ selectionGroupLabel: "Guest checks", allItemsSelectionLabel: () => "Select visible guests",
        itemSelectionLabel: (_, g) => "Select " + g.name + " for " + action }}
      onSelectionChange={({ detail }) => {
        select([...new Set([...selected.filter(g => !visible.includes(g)), ...detail.selectedItems].map(g => g.vmid))]);
        show({});
      }}
      header={<SpaceBetween size="xs">
        <div>Select managed {shutdown ? "running" : "stopped"} guests in sequence for individual checks. No capacity is reserved.</div>
        <SpaceBetween direction="horizontal" size="s">
          <Button loading={running} disabled={!selected.length} onClick={check}>Check selected ({selected.length})</Button>
          <Button disabled={running || !ids.length} onClick={() => { select([]); show({}); }}>Clear selection</Button>
          <span role="status">{selected.filter(g => !visible.includes(g)).length} hidden · {completed.length} checked · {passed.length} passed</span>
        </SpaceBetween>
      </SpaceBetween>}
      filter={<TextFilter filteringAriaLabel="Filter startup sequence" filteringPlaceholder="Filter by name, ID, type or status"
        filteringText={query} onChange={e => search(e.detail.filteringText)} />}
      columnDefinitions={[
        { id: "position", header: "Sequence", cell: g => g.position ?? g.reason },
        { id: "guest", header: "Instance", cell: g => <><Link href={"#instances/" + g.vmid}>{g.name || g.vmid}</Link>
          <div>{g.type === "qemu" ? "VM" : "LXC"} {g.vmid}{g.ignored && " · HA ignored"}</div></> },
        { id: "state", header: "Now", cell: g => g.status },
        { id: "check", header: "Power check", cell: g => {
          const report = reports[g.vmid];
          return <SpaceBetween size="xxs">
            {g.access && <strong>Access service</strong>}
            {!g.managed ? "Outside management" : report ? <>
              <strong>{report.result}</strong>
              {report.notes.map(note => <div key={note}>{note}</div>)}
              {report.href && <Link href={report.href}>Review {action} for {g.name}</Link>}
              {report.command && <CopyToClipboard variant="inline" wrapText textToCopy={report.command}
                copyButtonAriaLabel={"Copy check for " + g.name} copySuccessText="Copied" copyErrorText="Copy manually" />}
            </> : running && ids.includes(g.vmid) ? "Checking…" : "—"}
          </SpaceBetween>;
        } },
        { id: "boot", header: "Start at boot", cell: g => g.unavailable ? "Unknown" : g.onboot ? "Enabled" : "Disabled" },
        { id: "order", header: "Priority", cell: g => g.unavailable ? "Unknown" : g.order ?? "Unspecified" },
        { id: "delay", header: shutdown ? "Shutdown timeout" : "Start delay",
          cell: g => g.unavailable ? "Unknown" : (shutdown ? g.down : g.up) + " s" },
      ]} />
    <div>HA targets follow <Link href="#hastatus">cluster policy</Link>. Current settings exclude <Link href="#pending">pending changes</Link>.
      This view does not start or stop guests.</div>
  </SpaceBetween>;
}
