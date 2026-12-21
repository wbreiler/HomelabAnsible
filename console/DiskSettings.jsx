import React, { useState } from "react";
import { Alert, Checkbox, ExpandableSection, Select, SpaceBetween, Table } from "@cloudscape-design/components";
import { diskFields } from "./data";

export default function DiskSettings({ rows }) {
  const [first, select] = useState(null);
  const [second, compare] = useState(null);
  const [changes, limit] = useState(false);
  if (!rows.length) return null;
  const choices = rows.map((r, i) => ({ value: String(i), label: [r.Device, r.State === "Pending removal" && r.Volume ? "Current · pending removal" : r.State, r.point?.name].filter(Boolean).join(" · "),
    description: r.Volume || r.Storage }));
  const left = choices[first?.value] || choices[0];
  const peers = choices.filter(o => o.value !== left.value);
  const right = peers.find(o => o.value === second?.value) || peers.find(o => rows[o.value].Device === rows[left.value].Device);
  const a = rows[left.value], b = rows[right?.value];
  const fields = diskFields(a, b);
  return <ExpandableSection headerText="Compare disk settings">
    <SpaceBetween size="s">
      <Select ariaLabel="Selected disk" options={choices} selectedOption={left} filteringType="auto"
        onChange={e => { select(e.detail.selectedOption); compare(null); limit(false); }} />
      {!!peers.length && <Select ariaLabel="Compare disk with" options={peers} selectedOption={right || null}
        placeholder="Choose another configuration" filteringType="auto" onChange={e => compare(e.detail.selectedOption)} />}
      {b && <Checkbox checked={changes} onChange={e => limit(e.detail.checked)}>Differences only</Checkbox>}
      {[a, b].some(r => r?.snapshot === "1") && <Alert type="warning">
        QEMU snapshot mode discards temporary disk writes at VM shutdown.
      </Alert>}
      <Table variant="embedded" wrapLines items={fields.filter(f => !b || !changes || f.changed)}
        empty="No differences in the displayed settings."
        columnDefinitions={[
          { id: "field", header: "Setting", cell: f => f.changed ? <strong>{f.label}</strong> : f.label },
          { id: "left", header: left.label, cell: f => f.left },
          ...(b ? [{ id: "right", header: right.label, cell: f => f.right }] : []),
        ]} />
      <div>Only explicitly reported settings are compared. A dash means no value was reported.
        Backup and replication flags do not confirm job coverage or completion.</div>
    </SpaceBetween>
  </ExpandableSection>;
}
