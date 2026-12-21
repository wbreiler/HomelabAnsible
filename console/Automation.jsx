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
  Input,
  Select,
  SpaceBetween,
  StatusIndicator,
} from "@cloudscape-design/components";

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

export default function Automation({ tool }) {
  const tf = tool === "terraform";
  const [data, setData] = useState(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const [form, set] = useState(
    tf
      ? {
          tool,
          kind: "lxc",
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
      if (seq.current === n) setError(e.message);
    } finally {
      if (body) setBusy(false);
    }
  }
  const latest = data?.jobs[0];
  const active = ["checking", "applying"].includes(latest?.status);
  const queued = ["queued", "approved"].includes(latest?.status);
  const review = latest?.status === "review";
  useEffect(() => {
    if (!busy) {
      const timer = setTimeout(
        () => sync(),
        !data ? (error ? 5000 : 0) : active || queued ? 1500 : 10000,
      );
      return () => clearTimeout(timer);
    }
  }, [data, busy, error, active]);
  function field(k, label, choices, placeholder) {
    const value = form[k];
    const options =
      choices &&
      Object.entries(choices).map(([value, label]) => ({ value, label }));
    return (
      <FormField label={label}>
        {choices ? (
          <Select
            placeholder="Choose a slot"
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
    const spec = tf
      ? {
          ...form,
          cores: Number(form.cores),
          memory: Number(form.memory),
          disk: Number(form.disk),
          key: form.kind === "vm" ? "" : form.key.trim(),
        }
      : form;
    sync({ action: "preview", spec });
  }
  function output(j) {
    return (
      <SpaceBetween size="xs">
        <Box variant="small">
          {new Date(j.created * 1000).toLocaleString()} · {j.actor} ·{" "}
          {j.id.slice(0, 8)}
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
      {data && (
        <>
          <Container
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
                    {field(
                      "slot",
                      "VMID and address",
                      Object.fromEntries(
                        Object.entries(data.slots).map(([id, ip]) => [
                          id,
                          id + " · " + ip,
                        ]),
                      ),
                    )}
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
                    {field("disk", "Disk size in GiB", null, "8–64")}
                  </ColumnLayout>
                  {form.kind === "lxc" ? (
                    field("key", "Root SSH public key", null, "ssh-ed25519 …")
                  ) : (
                    <Alert>
                      Finish the Debian ISO installation in the Proxmox console.
                      Use the selected address and gateway {data.gateway}.
                      Minimum disk size is 24 GiB.
                    </Alert>
                  )}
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
                disabled={active || queued || review || busy}
                onClick={preview}
              >
                {tf ? "Create plan" : "Run check"}
              </Button>
            </SpaceBetween>
          </Container>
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
                  Latest automation job
                </Header>
              }
            >
              <SpaceBetween size="m">
                {output(latest)}
                {queued && (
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
                    <a href={"#" + latest.spec.tool}>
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
                        Review the job above. Edits to the form do not change
                        this job.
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
          {data.jobs.length > 1 && (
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
