import LaunchStatus from "./LaunchStatus";
import { gib } from "./data";
import { launchSlots, launchReview, launchCapacity } from "./launch";
import React, { useState, useEffect, useRef } from "react";
import {
  Alert,
  Box,
  Button,
  ColumnLayout,
  Container,
  ExpandableSection,
  FormField,
  Header,
  Input, Link, Table, TextFilter, Spinner,
  Select,
  SpaceBetween,
  StatusIndicator,
} from "@cloudscape-design/components";

function LaunchCapacity({ form, data, inventory }) {
  const { media, rows } = launchCapacity(form, data, inventory);
  const { bridge, vlan } = data.placement;
  return <SpaceBetween size="xs">
    <Table variant="embedded" items={rows} trackBy="resource"
      header={<Header variant="h3" description="Based on the latest inventory. The runner checks again before planning and applying.">
        Estimated capacity
      </Header>}
      columnDefinitions={[
        { header: "Resource", cell: r => r.resource },
        { header: "Available", cell: r => r.free == null ? "Unknown" : gib(r.free) },
        { header: "Requested", cell: r => gib(r.requested) },
        { header: "After launch", cell: r => r.remaining == null ? "—" : r.remaining < 0
          ? <StatusIndicator type="warning">Short by {Math.ceil(-r.remaining / 2 ** 20).toLocaleString()} MiB</StatusIndicator>
          : gib(r.remaining) },
      ]} />
    {form.kind === "vm" && <Box>Disk calculation includes 4 MiB for EFI.</Box>}
    <Box>{data.node} · {bridge} · VLAN {vlan}</Box>
    <StatusIndicator type={media ? "success" : "warning"}>
      {media ? "Listed in inventory" : "Installer unconfirmed"} · {data.placement[form.kind]}
    </StatusIndicator>
  </SpaceBetween>;
}

function summary(s, data) {
  if (s.workflow === "guest-copy")
    return [s.operation === "clone" ? "Full clone" : "Restore", s.name, "ID " + s.id, s.target, s.storage].join(" · ");
  if (s.workflow === "guest-edit")
    return [s.name, "ID " + s.id, s.host, s.field === "onboot" ?
      "Start at boot → " + (s.value ? "Enabled" : "Disabled") :
      s.field === "boot_order" ? "Boot order → " + s.value.join(" → ") :
      s.field === "tag-add" ? "Add tag " + s.value : s.field === "tag-remove" ? "Remove tag " + s.value :
      s.field + " → " + s.value, "Terraform controller"].join(" · ");
  if (s.workflow) return s.workflow + " · Controller · " + s.tool;
  return s.tool === "terraform"
    ? [
        s.name,
        s.kind.toUpperCase(),
        data.node,
        "ID " + s.slot,
        data.slots[s.slot],
        s.cores + " vCPU",
        s.memory / 1024 + " GiB RAM",
        s.disk + " GiB disk",
      ].join(" · ")
    : [
        s.target.replaceAll("_", "-") + "-guests.yml",
        data.targets[s.target]?.name,
        "Tags " + s.tag,
      ].join(" · ");
}

export function ControllerStatus({ data, guest = false }) {
  const scopes = data?.watchers;
  const all = scopes?.includes("all");
  const limited = scopes?.includes("guests");
  const job = data?.jobs?.[0];
  const working = job?.spec?.workflow && ["checking", "applying"].includes(job.status);
  const waiting = guest ? !all && !limited : !all;
  return <StatusIndicator type={!scopes || working ? "info" : waiting ? "warning" : "success"}>
    {working ? "The Mac controller has claimed a job. Check its progress in Automation jobs." :
      !scopes ? "Mac watcher status unavailable." :
      all ? "Mac watcher checked in for all controller workflows in the last 30 seconds." :
      limited ? "Mac watcher checked in for guest edits and copies only in the last 30 seconds." :
      "No Mac watcher check-in in the last 30 seconds."}
    {" "}{!working && (waiting || !scopes) && (guest ?
      "Queued previews can wait for manual processing." : "Controller jobs outside the reported scope may need manual processing.")}
  </StatusIndicator>;
}

export default function Automation({ tool, inventory, initialKind, jobId }) {
  const tf = tool === "terraform";
  const [data, setData] = useState(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const [form, set] = useState(
    tf
      ? {
          tool,
          kind: initialKind || "lxc",
          slot: "",
          name: "",
          cores: "2",
          memory: "2048",
          disk: "32",
          key: "",
        }
      : { tool, target: "librespeed", tag: "all" },
  );
  const [workflow, selectWorkflow] = useState("");
  const choices = Object.entries(data?.workflows || {}).filter(
    ([name, engine]) => !["guest-edit", "guest-copy"].includes(name) && engine === tool,
  );
  const [query, filter] = useState("");
  const [attempt, retry] = useState(0);
  const seq = useRef(0);
  async function sync(body) {
    const n = ++seq.current;
    if (body) setBusy(true);
    try {
      const response = await fetch(
        "/automation",
        body
          ? {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(body),
            }
          : {},
      );
      if (response.status === 401)
        throw Error("Session expired. Sign in again.");
      const next = await response.json();
      if (!response.ok) throw Error(next.error || "Worker unavailable");
      if (seq.current === n) {
        setData(next);
        setError("");
      }
    } catch (e) {
      if (seq.current === n) { setError(e.message); retry(v => v + 1); }
    } finally {
      if (body) setBusy(false);
    }
  }
  const head = data?.jobs[0];
  const latest = jobId ? data?.jobs.find(j => j.id === jobId && j.spec.tool === tool) : head;
  const resize = latest?.spec.workflow === "guest-edit" && ["disk", "cores", "memory"].includes(latest.spec.field);
  const current = latest && latest === head;
  const active = ["checking", "applying"].includes(latest?.status);
  const queued = current && ["queued", "approved"].includes(latest?.status);
  const review = current && latest?.status === "review";
  useEffect(() => {
    if (!busy) {
      const fast = active || queued || (tool === "automation" && ["checking", "applying", "queued", "approved"].includes(head?.status));
      const timer = setTimeout(
        () => sync(),
        error ? 5000 : !data ? 0 : fast ? 1500 : 10000,
      );
      return () => clearTimeout(timer);
    }
  }, [data, busy, error, active, attempt, queued, tool, head]);
  const slots = tf && data ? launchSlots(data, inventory) : [];
  const launch = tf && !workflow ? launchReview(form, slots, inventory) : null;
  function field(k, label, choices, placeholder) {
    const value = form[k];
    const options = k === "slot" ? slots :
      choices &&
      Object.entries(choices).map(([value, label]) => ({ value, label }));
    return (
      <FormField label={label}>
        {options ? (
          <Select
            placeholder={k === "slot" ? "Choose a slot" : "Choose an option"}
            options={options}
            selectedOption={options.find((o) => o.value === value) || null}
            onChange={({ detail }) =>
              set({ ...form, [k]: detail.selectedOption.value })
            }
          />
        ) : (
          <Input
            value={value}
            placeholder={placeholder}
            onChange={({ detail }) => set({ ...form, [k]: detail.value })}
          />
        )}
      </FormField>
    );
  }
  function preview() {
    if (workflow) return sync({ action: "preview", spec: { tool, workflow } });
    const spec = tf ? launch.spec : form;
    if (!spec) return;
    sync({ action: "preview", spec });
  }
  const jobLink = j => "#" + j.spec.tool + "/job/" + j.id;
  function output(j) {
    return (
      <SpaceBetween size="xs">
        <Box variant="small">
          {new Date(j.created * 1000).toLocaleString()} · {j.actor} ·{" "}
          {jobId ? j.status : <Link href={jobLink(j)}>Follow job {j.id.slice(0, 8)}</Link>}
        </Box>
        <strong>{summary(j.spec, data)}</strong>
        <div aria-live="polite" className="job-output">
          {j.events.join("\n")}
        </div>
      </SpaceBetween>
    );
  }
  return (
    <SpaceBetween size="m">
      {error && (
        <Alert
          type="error"
          action={
            <Button disabled={busy} onClick={() => sync()}>
              Retry
            </Button>
          }
        >
          {error}
        </Alert>
      )}
      {!data && !error && <Spinner />}
      {data && !resize && (tool === "automation" || workflow || latest?.spec?.workflow) &&
        <ControllerStatus data={error ? null : data} guest={tool !== "automation" && !workflow && ["guest-edit", "guest-copy"].includes(latest?.spec?.workflow)} />}
      {data && tool === "automation" && <Table wrapLines trackBy="id"
        header={<Header variant="h2">Job history</Header>}
        filter={<TextFilter filteringText={query} filteringAriaLabel="Search automation jobs" filteringPlaceholder="Find a job ID, guest, actor or status"
          onChange={e => filter(e.detail.filteringText)} />}
        items={data.jobs.filter(j => [j.id, j.spec.tool, j.status, j.actor, summary(j.spec, data)].join(" ").toLowerCase().includes(query.toLowerCase()))}
        empty="No matching jobs." columnDefinitions={[
          { id: "job", header: "Job", cell: j => <Link href={jobLink(j)}>{j.id.slice(0, 8)}</Link> },
          { id: "status", header: "Status", cell: j => j.status },
          { id: "tool", header: "Tool", cell: j => j.spec.tool },
          { id: "summary", header: "Request", cell: j => summary(j.spec, data) },
          { id: "actor", header: "Requested by", cell: j => j.actor },
          { id: "updated", header: "Updated", cell: j => new Date(j.updated * 1000).toLocaleString() },
        ]} />}
      {data && tool !== "automation" && (
        <>
          {jobId && !latest && <Alert type="warning">This job is no longer available for this tool. Check Automation jobs.</Alert>}
          {!jobId && <Container
            header={
              <Header
                variant="h2"
                description={
                  workflow
                    ? "The controller keeps private inputs and credentials. Jobs wait here while it is offline."
                    : tf
                      ? "Debian 13 on " +
                        data.node +
                        " · New guests only · Locked local state"
                      : "Run a check before applying. Each playbook is bound to its approved host."
                }
              >
                {workflow
                  ? "Controller workflow"
                  : tf
                    ? "Create a guest"
                    : "Run a playbook"}
              </Header>
            }
          >
            <SpaceBetween size="m">
              {choices.length > 0 && (
                <FormField label="Workflow">
                  <Select
                    selectedOption={{
                      value: workflow,
                      label:
                        workflow ||
                        (tf
                          ? "New guest · Runner"
                          : "Packaged playbook · Runner"),
                    }}
                    options={[
                      {
                        value: "",
                        label: tf
                          ? "New guest · Runner"
                          : "Packaged playbook · Runner",
                      },
                      ...choices.map(([value]) => ({
                        value,
                        label: value + " · Controller",
                      })),
                    ]}
                    onChange={({ detail }) =>
                      selectWorkflow(detail.selectedOption.value)
                    }
                  />
                </FormField>
              )}
              {workflow ? null : tf ? (
                <>
                  <ColumnLayout columns={3}>
                    {field("kind", "Guest type", {
                      lxc: "Unprivileged LXC",
                      vm: "Virtual machine",
                    })}
                    {field("name", "Guest name", null, "nc-web01")}
                    {field("slot", "VMID and address")}
                    {field("cores", "vCPUs", {
                      1: "1",
                      2: "2",
                      3: "3",
                      4: "4",
                    })}
                    {field("memory", "Memory", {
                      2048: "2 GiB",
                      4096: "4 GiB",
                      8192: "8 GiB",
                    })}
                    {field("disk", "Disk size in GiB", null, form.kind === "vm" ? "24–64" : "8–64")}
                  </ColumnLayout>
                  {data.placement && <LaunchCapacity form={form} data={data} inventory={inventory} />}
                  {!slots.some(s => !s.disabled) && <Alert type="warning">No unclaimed slots are available. Check the runner and inventory before requesting a new reservation.</Alert>}
                  {form.kind === "lxc" ? (
                    field("key", "Root SSH public key", null, "ssh-ed25519 …")
                  ) : (
                    <Alert>
                      Finish the Debian ISO installation in the Proxmox console.
                      Use the selected address and gateway {data.gateway}.
                      Minimum disk size is 24 GiB.
                    </Alert>
                  )}
                  {launch.error ? <Box>{launch.error}</Box> :
                    <Alert header="Review the request before planning">
                      {summary(launch.spec, data)} · Starts after approval · Start at boot enabled
                      <div>Equivalent CLI preview{form.kind === "lxc" && " using the same public key"}</div>
                      <code>{launch.command}</code>
                    </Alert>}
                </>
              ) : (
                <ColumnLayout columns={2}>
                  {field(
                    "target",
                    "Playbook and host",
                    Object.fromEntries(
                      Object.entries(data.targets).map(([k, t]) => [
                        k,
                        k.replaceAll("_", "-") + "-guests.yml · " + t.name,
                      ]),
                    ),
                  )}
                  {field("tag", "Task tags", {
                    all: "All configuration",
                    services: "Services only",
                  })}
                </ColumnLayout>
              )}
              <Button
                variant="primary"
                disabled={active || queued || review || busy || !!launch?.error || !!error}
                onClick={preview}
              >
                {tf ? "Create plan" : "Run check"}
              </Button>
            </SpaceBetween>
          </Container>}
          {latest && (
            <Container
              header={
                <Header
                  variant="h2"
                  actions={
                    <StatusIndicator
                      type={
                        active
                          ? "in-progress"
                          : review
                            ? "pending"
                            : latest.status === "completed"
                              ? "success"
                              : ["failed", "interrupted"].includes(
                                    latest.status,
                                  )
                                ? "error"
                                : "stopped"
                      }
                    >
                      {latest.status}
                    </StatusIndicator>
                  }
                >
                  {jobId ? "Automation job" : "Latest automation job"}
                </Header>
              }
            >
              <SpaceBetween size="m">
                {output(latest)}
                {jobId && latest.spec.slot && ["applying", "completed", "failed", "interrupted"].includes(latest.status) &&
                  <LaunchStatus job={latest} host={data.node} inventory={inventory} />}
                {jobId && !resize && <code>console/nash status {latest.id}</code>}
                {review && <Box>Review expires at {new Date((latest.updated + 900) * 1000).toLocaleString()}.</Box>}
                {queued && resize && <Alert type="info">{!data.resizeEnabled ? "Automatic resizing is awaiting activation." :
                  data.watchers?.includes("resize") ? "Waiting for the resize controller. This page updates automatically." :
                  "The resize controller is offline. Your request is saved."}</Alert>}
                {queued && !resize && (
                  <Alert type="info">
                    Waiting for the Mac controller. To process this phase
                    manually, run{" "}
                    <code>console/nash work {latest.id.slice(0, 8)}</code> from
                    the repository root.
                  </Alert>
                )}
                {queued && (
                  <Button
                    disabled={busy}
                    onClick={() => sync({ action: "discard", id: latest.id })}
                  >
                    Cancel queued job
                  </Button>
                )}
                {review &&
                  (latest.spec.tool !== tool ? (
                    <a href={jobLink(latest)}>
                      Open {latest.spec.tool} to review the pending job
                    </a>
                  ) : (
                    <>
                      <Alert type="warning">
                        {latest.spec.workflow
                          ? "The controller will run the reviewed workflow. Check all changes before approval."
                          : tf
                            ? "This starts a new guest using the saved plan."
                            : "Applying reruns the checked tasks against current host state. Services may restart."}{" "}
                        Review the job above. {!jobId && "Edits to the form do not change this job."}
                      </Alert>
                      <SpaceBetween direction="horizontal" size="s">
                        <Button
                          disabled={busy}
                          onClick={() =>
                            sync({ action: "discard", id: latest.id })
                          }
                        >
                          Discard
                        </Button>
                        <Button
                          variant="primary"
                          disabled={busy || !!error}
                          onClick={() =>
                            sync({ action: "apply", id: latest.id })
                          }
                        >
                          {latest.spec.workflow
                            ? latest.spec.workflow === "guest-copy" ? "Approve isolated copy" :
                              latest.spec.workflow === "guest-edit" ? "Approve guest change" : "Approve workflow"
                            : tf
                              ? "Apply saved plan"
                              : "Apply checked tasks"}
                        </Button>
                      </SpaceBetween>
                    </>
                  ))}
              </SpaceBetween>
            </Container>
          )}
          {!jobId && data.jobs.length > 1 && (
            <ExpandableSection
              headerText="Previous automation jobs"
              variant="container"
            >
              {data.jobs.slice(1).map((j) => (
                <ExpandableSection
                  key={j.id}
                  headerText={j.status + " · " + summary(j.spec, data)}
                >
                  {output(j)}
                </ExpandableSection>
              ))}
            </ExpandableSection>
          )}
        </>
      )}
    </SpaceBetween>
  );
}
