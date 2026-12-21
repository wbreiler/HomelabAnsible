import React, { useEffect, useState } from "react";
import { Alert, Button, Container, FormField, Input, Select, SpaceBetween, Spinner } from "@cloudscape-design/components";
import { activityRows } from "./data";

const results = [
  { label: "All results", value: "" }, { label: "Errors", value: "error" },
  { label: "Warnings", value: "warning" }, { label: "Successful", value: "ok" },
  { label: "Unknown", value: "unknown" },
];
const periods = [
  { label: "All retained", value: "" }, { label: "Last 24 hours", value: "24" },
  { label: "Last 7 days", value: "168" }, { label: "Last 30 days", value: "720" },
];

export default function ActivityArchive({ hosts, query: route, scope, children, detail }) {
  const [local, navigate] = useState(() => scope && new URLSearchParams(scope).toString());
  const query = scope ? local : route;
  const params = new URLSearchParams(query);
  const page = Number(params.get("page") || 0);
  const [fields, set] = useState(() => {
    const hours = (Number(params.get("until")) - Number(params.get("since"))) / 3600;
    return { ...Object.fromEntries(params), period: periods.find(p => Number(p.value) === hours)?.value || "" };
  });
  const [response, update] = useState(null);
  const data = response?.query === query ? response : null;
  const [retry, reload] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    async function read() {
      update(null);
      try {
        const res = await fetch("/activity/archive?" + query, { signal });
        if (res.status === 401) return location.assign("/");
        if (!res.ok) throw Error(res.status === 400 ? "Check the task type, host, time range and VMID." :
          "Could not read every selected archive. Try one host or retry.");
        const result = await res.json();
        if (!signal.aborted) update({ query, ...result, rows: activityRows(result.rows) });
      } catch (e) {
        if (!signal.aborted) update({ query, error: e.message });
      }
    }
    read();
    return () => controller.abort();
  }, [query, retry]);

  function search() {
    const until = Math.floor(Date.now() / 1000);
    const next = new URLSearchParams({ until });
    for (const key of ["host", "status", "vmid", "type"]) {
      if (fields[key]?.trim()) next.set(key, fields[key].trim());
    }
    if (fields.period) next.set("since", until - Number(fields.period) * 3600);
    go(next);
  }
  function turn(number) {
    params.set("page", number);
    go(params);
  }
  function go(next) {
    if (next.toString() === query) reload(n => n + 1);
    else if (scope) navigate(next.toString());
    else location.hash = "#activity/archive?" + next;
  }
  function select(key, label, options) {
    return <FormField label={label}>
      <Select options={options} selectedOption={options.find(o => o.value === fields[key]) || options[0]}
        onChange={e => set({ ...fields, [key]: e.detail.selectedOption.value })} />
    </FormField>;
  }
  return <SpaceBetween size="m">
    {(detail == null || data?.error) && <Container>
      <form onSubmit={e => { e.preventDefault(); search(); }}>
        <SpaceBetween size="s">
          <SpaceBetween direction="horizontal" size="s" alignItems="end">
            {!scope?.host && select("host", "Host", [{ label: "All hosts", value: "" }, ...hosts.map(h => ({ label: h.Host, value: h.Host }))])}
            {select("status", "Result", results)}
            {select("period", "Started", periods)}
            {!scope?.vmid && <FormField label="VMID"><Input placeholder="Any ID" value={fields.vmid || ""}
              onChange={e => set({ ...fields, vmid: e.detail.value })} /></FormField>}
            <FormField label="Task type"><Input placeholder="e.g. vzdump" value={fields.type || ""}
              onChange={e => set({ ...fields, type: e.detail.value })} /></FormField>
            <Button variant="primary" formAction="submit">Search archive</Button>
          </SpaceBetween>
          <SpaceBetween direction="horizontal" size="s" alignItems="center">
            <Button formAction="none" disabled={!page || !data} onClick={() => turn(page - 1)}>Newer</Button>
            <Button formAction="none" disabled={!data?.more} onClick={() => turn(page + 1)}>Older</Button>
            <span>{scope && (scope.host || "VMID " + scope.vmid) + " · "}Batch {page + 1} · Up to 50 tasks per host. Reused VMIDs can include past guests.</span>
          </SpaceBetween>
        </SpaceBetween>
      </form>
    </Container>}
    {!data ? <Spinner /> : data.error ? <Alert type="error" action={<Button onClick={() => reload(n => n + 1)}>Retry</Button>}>
      {data.error}</Alert> : children(data.rows)}
  </SpaceBetween>;
}
