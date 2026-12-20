import React, { useEffect, useState } from "react";
import {
  Alert, Button, ExpandableSection, FormField, Input, Link,
  Select, SpaceBetween, StatusIndicator,
} from "@cloudscape-design/components";
import { guestKinds, nativeLinks } from "./data";

const labels = {
  start: "Start", shutdown: "Shut down", reboot: "Reboot",
  migrate: "Migrate", snapshot: "Create snapshot", backup: "Back up now",
};

async function request(path, payload) {
  const response = await fetch(path, payload && {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (response.status === 401) location.assign("/");
  if (!response.headers.get("content-type")?.includes("application/json"))
    throw Error("Check the Activity log before retrying.");
  const data = await response.json();
  if (!response.ok) throw Error(data.error || "Request failed. Check Activity log.");
  return data;
}

export default function GuestActions({ item, nodes, management, protectedIds, refresh }) {
  const [action, choose] = useState("");
  const [plan, setPlan] = useState(null);
  const [busy, setBusy] = useState(false);
  const [result, report] = useState(null);
  const [snapshot, setSnapshot] = useState("");
  const targets = nodes.filter(n => n.Host !== item.Host && n.State === "online")
    .map(n => ({ label: n.Host, value: n.Host, description: n.Memory + " RAM" }));
  const [target, select] = useState(targets.length === 1 ? targets[0] : null);
  const store = "nash-task-" + item.ID;
  const [task, track] = useState(() => sessionStorage.getItem(store));
  const power = item.State === "running" ? ["reboot", "shutdown"] :
    item.State === "stopped" ? ["start"] : [];
  const isPower = power.includes(action);
  const title = labels[action] + " · " + item.Name + " (" + item.Type + " " + item.ID + ") · " +
    item.Host + (action === "migrate" && target ? " → " + target.value :
      action === "snapshot" ? " · " + snapshot : action === "backup" ? " → Mnemosyne" : "");

  useEffect(() => {
    if (!task) return;
    let timer, cancelled = false;
    const end = Date.now() + 30 * 60 * 1000;
    async function poll() {
      try {
        const { status } = await request("/guest/task/" + encodeURIComponent(task));
        if (cancelled) return;
        if (status === "completed") {
          report({ type: "success", text: "Task completed. Refreshing inventory." });
        } else if (status === "failed") {
          throw Error("Proxmox reported a task failure. Check Activity log.");
        } else if (Date.now() >= end) {
          throw Error("Tracking timed out. Check the task and guest placement before retrying.");
        } else {
          report({ type: "info", text: status === "placement" ?
            "Waiting for the guest to reach the destination in its original power state." :
            "Proxmox is processing the request. You can close this panel." });
          timer = setTimeout(poll, 4000);
          return;
        }
      } catch (e) {
        if (cancelled) return;
        report({ type: "error", text: e.message });
      }
      sessionStorage.removeItem(store);
      track(null);
      refresh(true);
    }
    poll();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [task]);

  async function submit() {
    setBusy(true);
    report(null);
    const spec = { id: item.ID, name: item.Name, kind: guestKinds[item.Type],
      host: item.Host, state: item.State, action };
    if (action === "migrate") spec.target = target.value;
    if (action === "snapshot") spec.snapshot = snapshot;
    try {
      if (!plan && !isPower) {
        setPlan(await request("/guest/review", spec));
        return;
      }
      const response = isPower ? await request("/power", spec) :
        await request("/guest/confirm", { review: plan.review });
      if (isPower) {
        report({ type: "success", text: "Proxmox accepted the request. Check Activity log for completion." });
        setTimeout(() => refresh(true), 2500);
      } else {
        sessionStorage.setItem(store, response.task);
        track(response.task);
      }
      choose("");
    } catch (e) {
      report({ type: "error", text: e.message + " Check Activity log before retrying." });
      if (plan || isPower) choose("");
    } finally {
      if (plan) setPlan(null);
      setBusy(false);
    }
  }
  return (
    <SpaceBetween size="s">
      {result && <Alert type={result.type} dismissible={!task} onDismiss={() => report(null)}>
        {result.text} <Link href="#activity">Activity log</Link>
      </Alert>}
      {protectedIds.includes(item.ID) ? (
        <StatusIndicator type="info">This access service is protected from dashboard changes.</StatusIndicator>
      ) : action ? (
        <Alert type={plan || isPower ? "warning" : "info"} header={title}>
          <SpaceBetween size="s">
            {isPower ? (action === "start" ? "This allocates host resources." :
              "This interrupts running services and connections.") :
              plan ? <><ul>{plan.notes.map((note, i) => <li key={i}>{note}</li>)}</ul>
                Review expires after two minutes. Proxmox checks run again on confirmation.</> :
              action === "migrate" ? (
                <FormField label="Destination host" description="Check storage, HA rules and downtime before moving the guest.">
                  <Select selectedOption={target} options={targets} disabled={busy}
                    placeholder="Select a host" empty="No other online hosts"
                    onChange={({ detail }) => select(detail.selectedOption)} />
                </FormField>
              ) : action === "snapshot" ? (
                <FormField label="Snapshot name" description="Start with a letter. Use up to 40 letters, numbers, hyphens or underscores.">
                  <Input value={snapshot} disabled={busy} onChange={({ detail }) => setSnapshot(detail.value)} />
                </FormField>
              ) : "Check availability for a single guest backup to Mnemosyne."}
            <SpaceBetween direction="horizontal" size="xs">
              <Button disabled={busy} onClick={() => { choose(""); setPlan(null); report(null); }}>Cancel</Button>
              <Button variant="primary" loading={busy} onClick={submit}
                disabled={(action === "migrate" && !target) || (action === "snapshot" && !snapshot)}>
                {plan || isPower ? "Confirm " + labels[action].toLowerCase() : "Review"}
              </Button>
            </SpaceBetween>
          </SpaceBetween>
        </Alert>
      ) : (
        <SpaceBetween direction="horizontal" size="xs">
          {[...power, "migrate", "snapshot", "backup"].map(a => (
            <Button key={a} disabled={!!task} onClick={() => { report(null); choose(a); }}>
              {labels[a]}
            </Button>
          ))}
        </SpaceBetween>
      )}
      <NativeLinks management={management} item={item} />
    </SpaceBetween>
  );
}

export function NativeLinks({ management, item }) {
  return (
    management?.length > 0 && (
        <ExpandableSection headerText="Open in Proxmox">
          <SpaceBetween size="s">
            <span>Requires native Proxmox access. Keep Terraform-managed hardware changes in Terraform.</span>
            {management.map(host => (
              <SpaceBetween key={host} size="xs">
                <strong>{host}</strong>
                <SpaceBetween direction="horizontal" size="s">
                  {nativeLinks(host, item).map(({ href, label }) =>
                    <Link key={label} external href={href}>{label}</Link>)}
                </SpaceBetween>
              </SpaceBetween>
            ))}
          </SpaceBetween>
        </ExpandableSection>
      )
  );
}
