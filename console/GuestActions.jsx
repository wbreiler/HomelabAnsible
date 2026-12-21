import { ControllerStatus } from "./Automation";
import { DestinationCapacity } from "./MigrationChecks";
import PendingChanges from "./PendingChanges";
import { GuestTaskLinks } from "./TaskPanel";
import TaskLog, { readPage } from "./TaskLog";
import { backupOrigin } from "./backupRun";
import GuestConsole, { AccessWarning } from "./GuestConsole";
import React, { useEffect, useState } from "react";
import {
  Alert, Button, ButtonDropdown, Checkbox, CopyToClipboard, ExpandableSection, FormField, Input, Link,
  Pagination, TextFilter, Select, SpaceBetween, StatusIndicator, Table,
} from "@cloudscape-design/components";
import { activityRows, archiveGroup, compareArchiveFiles, backupLabel, snapshotOverview, copyCommand, componentRows, hardwareEdit, bootCommand, guestCommand, actionChoices, deletionLink, offlineStep, reviewLink, bootSource, consoleLink, consoleTarget, date, gib, guestKinds, matchesBackup, nativeLinks } from "./data";

const labels = {
  start: "Start", shutdown: "Shut down", reboot: "Reboot",
  migrate: "Migrate", snapshot: "Create snapshot", backup: "Back up now",
  pause: "Pause VM", resume: "Resume VM", reset: "Hard reset",
  stop: "Force stop", "delete-snapshot": "Delete snapshot",
};

function ActionRow({ title, children, caution = false }) {
  return <div role="group" aria-label={title} className={"action-row" + (caution ? " caution" : "")}>
    <strong>{title}</strong>
    <div>{children}</div>
  </div>;
}

const taskKey = item => ["nash-task", item.ID, item.Type, item.Name].join("-");

function canReview(item, inventory, managed, protectedIds) {
  return managed?.includes(item.ID) && protectedIds && !protectedIds.includes(item.ID) &&
    inventory.instances.filter(g => g.ID === item.ID).length === 1 && !sessionStorage.getItem(taskKey(item));
}

export function SnapshotOverview({ inventory, errors, managed, protectedIds }) {
  const [query, filter] = useState("");
  const [page, turn] = useState(1);
  const rows = snapshotOverview(inventory, errors);
  const matches = rows.filter(({ guest, support, devices }) =>
    [guest.Name, guest.ID, guest.Host, guest.Type, guest.Lock, support, devices].join(" ").toLowerCase().includes(query.trim().toLowerCase()));
  const pages = Math.max(1, Math.ceil(matches.length / 8));
  const current = Math.min(page, pages);
  const supported = rows.filter(r => r.support === "Supported").length;
  return <ExpandableSection variant="container" headerText={`Snapshot support by instance · ${supported} of ${rows.length} confirmed`}>
    <Table variant="embedded" wrapLines
      header="Configured disks can include pending changes. Review checks current attachments. Verified PBS backups match by guest type and ID, which can be reused."
      filter={<TextFilter filteringAriaLabel="Filter snapshot support" filteringPlaceholder="Find an instance, host, storage or support status"
        filteringText={query} onChange={e => { filter(e.detail.filteringText); turn(1); }} />}
      pagination={<Pagination currentPageIndex={current} pagesCount={pages} onChange={e => turn(e.detail.currentPageIndex)} />}
      items={matches.slice((current - 1) * 8, current * 8)} empty="No matching instances"
      columnDefinitions={[
        { header: "Instance", cell: ({ guest: g }) => <><Link href={"#instances/" + g.ID}>{g.Name}</Link><div>{g.Type} {g.ID} · {g.Host}</div></> },
        { header: "Local support", cell: r => <StatusIndicator type={r.support === "Supported" ? "success" : "info"}>{r.support}</StatusIndicator> },
        { header: "Configured disks", cell: r => r.devices },
        { header: "Named snapshots", cell: r => r.count },
        { header: "Latest verified PBS backup", cell: r => <Link href={"#coverage/" + r.guest.ID}>{r.verified}</Link> },
        { header: "Review", cell: ({ guest: g, support }) => {
          if (!canReview(g, inventory, managed, protectedIds)) return "View only";
          if (g.Lock) return <Link href={"#activity/archive?vmid=" + g.ID}>Locked · {g.Lock}</Link>;
          if (!["running", "stopped"].includes(g.State)) return g.State;
          return <SpaceBetween size="xxs">
            {support === "Supported" && <Link href={reviewLink(g, "snapshot")}>Create snapshot</Link>}
            <Link href={reviewLink(g, "backup")}>Back up now</Link>
          </SpaceBetween>;
        } },
      ]} />
  </ExpandableSection>;
}

export function InstanceMenu({ item, inventory, managed, protectedIds, scope }) {
  const items = [];
  if (canReview(item, inventory, managed, protectedIds)) {
    const link = consoleLink(item);
    if (consoleTarget(link, inventory.instances, managed, protectedIds))
      items.push({ id: "console", text: "Console in new tab", external: true, href: link });
    const { actions, disabled } = actionChoices(item, inventory.snapshots.some(s => s.ID === item.ID && s.State === "available"));
    for (const id of actions) {
      if (!disabled(id)) items.push({ id, text: labels[id], href: reviewLink(item, id) + scope });
    }
  }
  items.push({ id: "history", text: "Task history", href: "#activity/archive?vmid=" + item.ID },
    { id: "coverage", text: "Backup coverage", href: "#coverage/" + item.ID },
    { id: "bridges", text: "Bridge checks", href: "#bridges/" + item.ID });
  return <ButtonDropdown variant="inline-icon" ariaLabel={"Actions for " + item.Name + " (" + item.ID + ")"} items={items} />;
}

async function request(path, payload, signal) {
  const response = await fetch(path, payload ? {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  } : { signal });
  if (response.status === 401) location.assign("/");
  if (!response.headers.get("content-type")?.includes("application/json"))
    throw Error("Check the Activity log before retrying.");
  const data = await response.json();
  if (!response.ok) throw Object.assign(Error(data.error || "Request failed. Check Activity log."), { status: response.status });
  return data;
}

export default function GuestPanel(props) {
  const { item, inventory } = props;
  const store = taskKey(item);
  const [result, report] = useState(null);
  const [log, setLog] = useState(() => sessionStorage.getItem(store + "-log"));
  const [selected, select] = useState(null);
  function remember(ref) {
    if (ref) sessionStorage.setItem(store + "-log", ref);
    else sessionStorage.removeItem(store + "-log");
    setLog(ref);
  }
  const recent = log && inventory.activity.find(x => x.ref === log);
  const [missing, markMissing] = useState(null);
  useEffect(() => {
    if (recent) select(old => old?.ref === recent.ref ? old : recent);
  }, [recent]);
  const output = selected?.ref === log ? selected : recent;
  useEffect(() => {
    if (!log || output) return;
    let cancelled = false;
    const timer = setTimeout(async () => {
      try {
        const { rows } = await request("/inspect/guest/" + item.ID + "/tasks?page=0");
        const row = rows.find(r => r.ref === log);
        if (row && !cancelled) {
          select({ ref: row.ref, Task: row.type, Host: row.node, Resource: row.id,
            Started: date(row.starttime), start: row.starttime });
          return;
        }
      } catch { /* Recent activity keeps polling independently. */ }
      if (!cancelled) markMissing(log);
    }, 6000);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [log, output, item.ID]);
  return <SpaceBetween size="s">
    <GuestActions key={item.Host + "/" + item.State} {...props} store={store} result={result} report={report} log={log} setLog={remember} />
    {log && <SpaceBetween size="xs">
      <SpaceBetween direction="horizontal" size="s">
        <strong>{output ? [output.Task, output.Host, output.Started].join(" · ") :
          missing === log ? "Output unavailable. Check Task history for older records." : "Waiting for task in Activity log"}</strong>
        <Button onClick={() => remember(null)}>Hide output</Button>
      </SpaceBetween>
      {output && <TaskLog key={log} backups={inventory.backups} task={output} rows={inventory.activity} onTransfer={row => {
        select(row); remember(row.ref);
      }} />}
    </SpaceBetween>}
  </SpaceBetween>;
}

function GuestActions({ item, reviewPath, archives, restoreVolume, destination, nodes, inventory, errors = [], management, protectedIds, managed, refresh, store, result, report, log, setLog }) {
  const [acknowledged, acknowledge] = useState(false);
  const gated = !!item.Access && !acknowledged;
  const accessConfirmation = item.Access && acknowledged ? item.Name : undefined;
  const [plan, setPlan] = useState(null);
  const [busy, setBusy] = useState(false);
  const [memory, includeMemory] = useState(false);
  const [confirmation, confirm] = useState("");
  const local = inventory.snapshots.filter(s => s.ID === item.ID);
  const backups = inventory.backups.filter(b => matchesBackup(item, b));
  const snapshots = local.filter(s => s.State === "available" && s.Host === item.Host &&
    Number.isSafeInteger(s.epoch) && s.epoch > 0 && local.filter(p => p.Snapshot === s.Snapshot).length === 1)
    .map(s => ({ label: s.Snapshot, value: deletionLink(item, s.Snapshot, s.epoch), description: s.Created, created: s.epoch }));
  const points = result?.backup && !errors.includes("PBS backup inventory") ? backups.filter(b => b.Volume === result.backup) : [];
  const verified = result?.snapshot && snapshots.find(s => s.label === result.snapshot && s.created === result.created);
  const linked = snapshots.find(s => s.value === reviewPath);
  const [input, setSnapshot] = useState(linked?.value || "");
  const targets = nodes.filter(n => n.Host !== item.Host && n.State === "online")
    .map(n => ({ label: n.Host, value: n.Host, description: n.Memory + " RAM" }));
  const requested = targets.find(t => t.value === destination);
  const [target, select] = useState(requested || (targets.length === 1 ? targets[0] : null));
  const [task, track] = useState(() => sessionStorage.getItem(store));
  const { actions, power, vmActions, disabled } = actionChoices(item, snapshots.length);
  const [action, choose] = useState(() => {
    if (task || !managed || protectedIds.includes(item.ID) || item.Lock) return "";
    if (requested && !item.Migration) return "migrate";
    if (!reviewPath || inventory.instances.filter(g => g.ID === item.ID).length !== 1) return "";
    if (linked) return "delete-snapshot";
    return actions.find(a => !disabled(a) && reviewLink(item, a) === reviewPath) || "";
  });
  const deleting = action === "delete-snapshot";
  const point = deleting && snapshots.find(s => s.value === input);
  const snapshot = deleting ? point?.label || "" : input;
  const expected = deleting ? snapshot : ["stop", "reset"].includes(action) ? item.Name : null;
  const isPower = power.includes(action);
  const command = !gated && guestCommand(item, action, snapshot, memory, target?.value, point?.created);
  const arrival = action === "migrate" && target && guestCommand({ ...item, Host: target.value }, "placement");
  const title = labels[action] + " · " + item.Name + " (" + item.Type + " " + item.ID + ") · " +
    item.Host + (action === "migrate" && target ? " → " + target.value :
      (action === "snapshot" || deleting) ? " · " + snapshot : action === "backup" ? " → Mnemosyne" : "");

  useEffect(() => {
    if (!task) return;
    let timer, cancelled = false;
    const end = Date.now() + 30 * 60 * 1000;
    async function poll() {
      let data;
      try {
        data = await request("/guest/task/" + encodeURIComponent(task));
      } catch (e) {
        if (cancelled) return;
        if ((!e.status || e.status >= 500 || e.status === 429) && Date.now() < end) {
          report({ type: "warning", text: "Status unavailable. Retrying the status check in 5 seconds." });
          timer = setTimeout(poll, 5000);
          return;
        }
        report({ type: "error", text: e.message + " Verify the task before retrying." });
      }
      if (cancelled) return;
      if (data) {
        const { status, observed, target, desired } = data;
        const position = observed?.node ? " Observed " + observed.status + " on " + observed.node + "." : "";
        if (status === "completed") {
          const message = data.backup ? "Restore point found on Mnemosyne. " + (data.verified ? "PBS verification passed." : "PBS verification pending or unavailable.") :
            data.snapshot ? `Confirmed snapshot ${data.snapshot} · ${data.memory ? "Disk and memory" : "Disk only"}.` :
            data.removed ? "Confirmed removal of snapshot " + data.removed + "." : "Task completed." + position;
          report({ type: "success", text: message + " Refreshing inventory.", backup: data.backup, snapshot: data.snapshot, created: data.created });
        } else if (status === "unverified") {
          report({ type: "warning", text: "Proxmox reported success. " + data.reason + " Check task output and inventory before retrying." });
        } else if (status === "warning") {
          report({ type: "warning", text: "Proxmox ended the task with warnings. Inspect the output and verify guest state." });
        } else if (status === "failed") {
          report({ type: "error", text: "Proxmox reported a task failure. Check Activity log." });
        } else if (Date.now() >= end) {
          report({ type: "warning", text: "Tracking timed out. Verify the task and placement before retrying." });
        } else {
          report({ type: "info", text: data.reason ? data.reason + position : target ?
            "Waiting for " + desired + " on " + target + "." + position :
            "Tracking the Proxmox task. Reopen this instance to resume." });
          timer = setTimeout(poll, 4000);
          return;
        }
      }
      sessionStorage.removeItem(store);
      track(null);
      refresh(true);
    }
    poll();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [task]);

  const guided = reviewPath?.split("/")[3] === "offline";
  const move = guided && offlineStep(reviewPath, item, inventory.instances, nodes);
  const canEdit = !gated && !protectedIds.includes(item.ID) && managed === true && !item.Lock && !action && !task;
  const history = {
    id: item.ID, local, backups, archives,
    snapshotError: errors.includes(`/nodes/${item.Host}/${guestKinds[item.Type]}/${item.ID}/snapshot`),
    backupError: errors.includes("PBS backup inventory"),
  };
  function begin(next, name = "") {
    report(null); confirm(""); setSnapshot(name); includeMemory(false); choose(next);
  }

  async function submit() {
    setBusy(true);
    report(null);
    const spec = { id: item.ID, name: item.Name, kind: guestKinds[item.Type],
      host: item.Host, state: item.State, action };
    if (action === "migrate") spec.target = target.value;
    if (action === "snapshot" || deleting) spec.snapshot = snapshot;
    if (deleting) spec.created = point.created;
    if (action === "snapshot" && memory) spec.memory = true;
    try {
      if (!plan) {
        setPlan(await request("/guest/review", spec));
        return;
      }
      setLog(null);
      const response = await request("/guest/confirm", { review: plan.review, accessConfirmation, confirmation: expected ? confirmation : undefined });
      if (!response.task || !response.log) throw Error("Task tracking unavailable.");
      sessionStorage.setItem(store, response.task);
      setLog(response.log);
      track(response.task);
      choose("");
    } catch (e) {
      report({ type: "error", text: e.message + (plan ?
        " Check Activity log before retrying." : " No operation was submitted."), reviewOnly: !plan });
      if (plan) choose("");
    } finally {
      if (plan) acknowledge(false);
      if (plan) setPlan(null);
      setBusy(false);
    }
  }
  return (
    <SpaceBetween size="s">
      {result && <Alert type={result.type} dismissible={!task} onDismiss={() => report(null)}>
        {result.text} {verified && <Link href={"#snapshots/" + encodeURIComponent(item.ID + "|" + verified.label)}>Open snapshot</Link>}{" "}
        {points.length === 1 && <Link href={"#backups/" + encodeURIComponent(result.backup)}>Open restore point</Link>}{" "}
        {!result.reviewOnly && (log ?
          <Link href={"#activity/" + log}>View task output</Link> : <Link href="#activity">Activity log</Link>)}
      </Alert>}
      {reviewPath?.includes("/review/delete-snapshot/") && reviewPath.split("/").length > 7 && !linked &&
        <Alert type="warning">Snapshot selection changed or unavailable. Refresh inventory and select it again.</Alert>}
      {guided && (move ? <Alert type="info" header={"Offline move · " + move.source + " → " + move.target}>
        <SpaceBetween size="xs">
          <div>Shut down → Migrate while stopped → Start if needed. Each step needs its own review and confirmation.
            Services stay offline until startup. Check task output before continuing.</div>
          <div>Inventory shows {item.State} on {item.Host}.</div>
          {canEdit && !busy && actions.includes(move.step) && !disabled(move.step) &&
            <Button onClick={() => {
              if (move.step === "migrate") select(targets.find(t => t.value === move.target));
              begin(move.step);
            }}>Prepare {labels[move.step].toLowerCase()} on {move.step === "shutdown" ? move.source : move.target}</Button>}
        </SpaceBetween>
      </Alert> : <Alert type="warning">Offline move paused. Check guest identity, state, locks and both hosts. Refresh migration checks before continuing.</Alert>)}
      {item.Access && managed && <AccessWarning item={item} acknowledged={acknowledged} acknowledge={acknowledge} busy={busy} />}
      {protectedIds.includes(item.ID) ? (
        <StatusIndicator type="info">This access service is protected from dashboard changes.</StatusIndicator>
      ) : managed === false ? (
        <StatusIndicator type="info">This guest is outside the dashboard management scope.</StatusIndicator>
      ) : action ? (
        <Alert type={plan ? "warning" : "info"} header={title}>
          <SpaceBetween size="s">
            {plan ? <><DestinationCapacity rows={plan.capacity} /><ul>{plan.notes.map((note, i) => <li key={i}>{note}</li>)}</ul>
                Review expires after two minutes. Proxmox checks run again on confirmation.
                {expected && <FormField label={`Type ${expected} to confirm`}>
                  <Input value={confirmation} disabled={busy} onChange={({ detail }) => confirm(detail.value)} />
                </FormField>}</> :
              isPower ? "Check live power state, permissions, HA and pending settings." :
              deleting ? <FormField label="Snapshot to delete" description="Permanently remove one local snapshot.">
                <Select options={snapshots} selectedOption={point || null}
                  disabled={busy} placeholder="Choose a snapshot" empty="No available snapshots"
                  onChange={({ detail }) => setSnapshot(detail.selectedOption.value)} />
              </FormField> :
              vmActions.includes(action) ? "Check VM runtime and permissions before " + labels[action].toLowerCase() + "." :
              action === "stop" ? "Force stop can lose unsaved data. Use only if a graceful shutdown is unsuitable." :
              action === "migrate" ? (
                <FormField label="Destination host" description="Check storage, HA rules and downtime before moving the guest.">
                  <Select selectedOption={target} options={targets} disabled={busy}
                    placeholder="Select a host" empty="No other online hosts"
                    onChange={({ detail }) => select(detail.selectedOption)} />
                </FormField>
              ) : action === "snapshot" ? (
                <SpaceBetween size="xs"><FormField label="Snapshot name" description="Start with a letter. Use up to 40 letters, numbers, hyphens or underscores.">
                  <Input value={snapshot} disabled={busy} onChange={({ detail }) => setSnapshot(detail.value)} />
                </FormField>
                {item.Type === "VM" && item.Runtime === "running" && <Checkbox checked={memory}
                  disabled={busy} onChange={e => includeMemory(e.detail.checked)}>
                  Include VM memory and device state. Saved RAM can contain secrets and uses extra storage.
                </Checkbox>}</SpaceBetween>
              ) : "Check availability for a single guest backup to Mnemosyne."}
            {command && <ExpandableSection headerText="Recheck with CLI or Codex">
              <CopyToClipboard variant="inline" wrapText textToCopy={command} copyButtonAriaLabel="Copy guest check"
                copySuccessText="Command copied" copyErrorText="Select the command and copy it manually" />
              {arrival && <FormField label="Verify placement after the move">
                <CopyToClipboard variant="inline" wrapText textToCopy={arrival} copyButtonAriaLabel="Copy placement check"
                  copySuccessText="Command copied" copyErrorText="Select the command and copy it manually" />
              </FormField>}
              <div>Read-only check. This cannot submit or approve the operation.</div>
            </ExpandableSection>}
            {(isPower || action === "stop" || action === "migrate" || action === "snapshot") && <PendingChanges item={item} />}
            <SpaceBetween direction="horizontal" size="xs">
              <Button disabled={busy} onClick={() => { choose(""); setPlan(null); report(null); }}>Cancel</Button>
              <Button variant="primary" loading={busy} onClick={submit}
                disabled={gated || (action === "migrate" && !target) || ((action === "snapshot" || deleting) && !snapshot)
                  || Boolean(plan && expected && confirmation !== expected)}>
                {plan ? "Confirm " + labels[action].toLowerCase() : "Review"}
              </Button>
            </SpaceBetween>
          </SpaceBetween>
        </Alert>
      ) : (
        <SpaceBetween size="xs">
          {item.Lock && <SpaceBetween direction="horizontal" size="xs">
            <StatusIndicator type="warning">Guest lock · {item.Lock}. Refresh after the task ends.</StatusIndicator>
            <Button onClick={() => refresh(true)}>Refresh inventory</Button>
          </SpaceBetween>}
          {item.Lock === "backup" && <Link href="#runs">Backup runs</Link>}
          {!task && <GuestTaskLinks guest={item} tasks={inventory.activity} follow={t => setLog(t.ref)} />}
          {item.Migration && <StatusIndicator type="info">{item.Migration}.</StatusIndicator>}
          {item.Snapshots === "Unavailable" &&
            <StatusIndicator type="info">Local snapshots are unavailable. Use Back up now for a PBS restore point.</StatusIndicator>}
          {[
            ["Power", [...power, ...vmActions.filter(a => a !== "reset")]],
            ["Placement", ["migrate"]],
            ["Protection", ["snapshot", "backup"]],
            ["Disruptive actions", ["stop", "reset", "delete-snapshot"], true],
          ].map(([title, keys, caution]) => {
            const available = keys.filter(a => actions.includes(a));
            return available.length > 0 && <ActionRow key={title} title={title} caution={caution}>
              {available.map(a => <Button key={a} variant="inline-link" disabled={gated || !!task || disabled(a)}
                onClick={() => begin(a)}>{labels[a]}</Button>)}
            </ActionRow>;
          })}
        </SpaceBetween>
      )}
      {!gated && managed && !protectedIds.includes(item.ID) && item.State === "running" && !item.Lock && !action && !task &&
        <GuestConsole item={item} accessConfirmation={accessConfirmation} />}
      {restoreVolume && !canEdit && !gated && <Alert type="warning">Restore selection unavailable. Check guest access, locks and active tasks.</Alert>}
      {canEdit ? <GuestSettings key={taskKey(item) + ":" + item.Host} restoreVolume={restoreVolume} item={item} inventory={inventory} accessConfirmation={accessConfirmation}
        history={history} remove={s => begin("delete-snapshot", deletionLink(item, s.Snapshot, s.epoch))} /> :
        !action && <><Components key={item.Host} item={item} volumes={inventory.volumes} /><RecoveryHistory {...history} /></>}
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

function BackupOrigin({ item, points }) {
  const [search, find] = useState(0);
  const [result, show] = useState(null);
  const [open, expand] = useState(false);
  useEffect(() => {
    if (!search) return;
    const controller = new AbortController();
    const { signal } = controller;
    request("/activity", null, signal)
      .then(recent => backupOrigin(item, recent, query => request("/activity/archive?" + query, null, signal),
        (ref, start) => readPage(ref, start, signal)))
      .then(match => {
        if (!signal.aborted) show(match ? { ...match, task: activityRows([match.task])[0] } : {});
      })
      .catch(() => { if (!signal.aborted) show({ failed: true }); });
    return () => controller.abort();
  }, [search, item.Volume]);
  const busy = search > 0 && !result;
  const { task, entry } = result || {};
  return <SpaceBetween size="s">
    <SpaceBetween direction="horizontal" size="s" alignItems="center">
      <Button onClick={() => { show(null); expand(false); find(busy ? 0 : search + 1); }}>
        {busy ? "Cancel search" : result ? "Recheck backup task" : "Find backup task"}
      </Button>
      {busy ? <StatusIndicator type="loading">Checking live and archived logs</StatusIndicator> :
        "Checks jobs started on any host up to 24 hours before the backup timestamp."}
    </SpaceBetween>
    {result && !task && <Alert type="warning">{result.failed ?
      "Could not confirm one task. Logs may be incomplete, unavailable or ambiguous." :
      "No exact match in the search window. The job may still be running or its output may have expired."}
      {" "}<Link href="#activity/archive?type=vzdump">Browse archived backup runs</Link>
    </Alert>}
    {task && <>
      <div><strong>{task.Resource ? "Single guest" : "Batch"} · {task.Host}</strong> · Started {task.Started} · Task at lookup · {result.running ? "Running" : task.State === "In progress" ? "Ended" : task.State}</div>
      <div>Guest {entry.id} · {entry.result}{entry.duration && " in " + entry.duration} · {entry.warnings} warnings{entry.mode && " · " + entry.mode}
        {entry.excluded?.length > 0 && " · Excluded " + entry.excluded.join(", ")}</div>
      {entry.result !== "Finished" && <Alert type="warning">No successful finish confirmed for this guest at lookup. Recheck after the job ends.</Alert>}
      <Button onClick={() => expand(!open)}>{open ? "Hide task output" : "Show task output"}</Button>
      {open && <TaskLog key={task.ref} task={task} rows={[task]} backups={points} />}
    </>}
  </SpaceBetween>;
}

const archiveSize = f => f.size == null ? "Unknown" : f.size.toLocaleString() + " bytes";
const archiveMode = f => ({ encrypt: "Encrypted", "sign-only": "Signed only", none: "None" })[f.mode] || "Unknown";

function ArchiveComparison({ item, files, group }) {
  const [volume, select] = useState(null);
  const [changes, filter] = useState(false);
  const options = Array.from(group.values()).filter(r => r.point.Volume !== item.Volume && r.files?.length)
    .map(({ point }) => ({ label: backupLabel(point), value: point.Volume,
      description: [point.Size, point.Verification, point.Payload].join(" · ") }));
  if (!options.length && !volume) return null;
  const selected = options.find(o => o.value === volume);
  const peer = selected && group.get(volume);
  const column = key => ({ id: key, header: key === "left" ? "Selected · " + backupLabel(item) : "Comparison · " + selected.label,
    cell: row => row[key].length === 0 ? "Not listed" : row[key].length > 1 ? "Multiple entries" :
      archiveSize(row[key][0]) + " · " + archiveMode(row[key][0]) });
  return <ExpandableSection headerText="Compare restore points">
    <SpaceBetween size="s">
      <Select ariaLabel="Compare restore point with" selectedOption={selected || null} options={options}
        placeholder="Choose another backup" filteringType="auto" onChange={e => select(e.detail.selectedOption.value)} />
      {volume && !selected && <Alert type="warning">Comparison unavailable. Select another backup.</Alert>}
      {peer && <>
        <SpaceBetween direction="horizontal" size="s">
          <StatusIndicator type={peer.point.Verification === "Failed" ? "error" : peer.point.Verification === "Verified" ? "success" : "info"}>
            Comparison · {peer.point.Verification}
          </StatusIndicator>
          <span>Protected · {peer.point.Protected} · {peer.point.Payload}</span>
        </SpaceBetween>
        {peer.point.Timing && <Alert type="warning">{peer.point.Timing}. Check for VMID reuse.</Alert>}
        <Checkbox checked={changes} onChange={e => filter(e.detail.checked)}>Hide matching metadata</Checkbox>
        <Table variant="embedded" wrapLines items={compareArchiveFiles(files, peer.files).filter(r => !changes || r.result !== "Same metadata")}
          empty="All listed metadata matches." columnDefinitions={[
            { id: "part", header: "Component", cell: r => r.part }, column("left"), column("right"),
            { id: "result", header: "Metadata", cell: r => r.result },
          ]} />
      </>}
      Compares listed components, sizes and PBS encryption only. Matching metadata cannot establish identical contents or guest identity.
      Choosing a comparison leaves the restore selection unchanged.
    </SpaceBetween>
  </ExpandableSection>;
}

export function ArchiveContents({ item, backups, points }) {
  const group = archiveGroup(item, backups, points);
  const source = group.get(item.Volume);
  const lookup = source && <BackupOrigin key={item.Volume} item={item} points={points} />;
  const timing = item.Timing && <Alert type="warning" header={item.Timing}>
    This archive is older than the recorded creation time of the current guest. VMIDs can be reused.
    Verify the source before restoring. PBS verification checks archive integrity.
  </Alert>;
  const files = source?.files;
  if (!files?.length || item["Recovery checks"] === "Unavailable")
    return <>{timing}{lookup}<Alert type="warning">Archive contents unavailable. Refresh the backup inventory.</Alert></>;
  const review = item["Recovery checks"];
  return <SpaceBetween size="s">
    {timing}
    {lookup}
    {review !== "—" && <Alert type="warning" header="Recovery checks">
      <ul>{review.split(" • ").map(note => <li key={note}>{note}</li>)}</ul>
    </Alert>}
    {item.Payload.startsWith("No ") && <Alert type="warning" header={item.Payload}>
      Check the source before relying on this backup. PBS can verify metadata without the guest data.
    </Alert>}
    <Table variant="embedded" header={<strong>Archive contents ({files.length})</strong>}
    items={files} wrapLines columnDefinitions={[
      { id: "part", header: "Component", cell: f => f.part },
      { id: "size", header: "Reported size", cell: archiveSize },
      { id: "mode", header: "PBS encryption", cell: archiveMode },
    ]} footer="PBS lists archive components. A filesystem archive does not identify individual mounts. Device IDs can be reused. Matching IDs do not prove disk identity or restore success." />
    <ArchiveComparison key={item.Volume} item={item} files={files} group={group} />
  </SpaceBetween>;
}

function RecoveryHistory({ id, local, backups, snapshotError, backupError, restore, remove }) {
  const [page, turn] = useState(1);
  const pages = Math.ceil(backups.length / 5);
  const current = Math.min(page, pages || 1);
  const columns = names => names.map(key => ({ id: key, header: key, cell: row => row[key] }));
  return <ExpandableSection headerText="Recovery history">
    <SpaceBetween size="m">
      <Link href={"#coverage/" + id}>View backup schedules and disk exclusions</Link>
      {snapshotError ? <Alert type="warning">Snapshot inventory unavailable. Refresh the inventory.</Alert> :
        <Table variant="embedded" header={<strong>Local snapshots ({local.length})</strong>}
          empty="No local snapshots" items={local} wrapLines columnDefinitions={[
            { id: "snapshot", header: "Compare settings", cell: s => <Link
              href={"#snapshots/" + encodeURIComponent(s.ID + "|" + s.Snapshot)}>{s.Snapshot}</Link> },
            ...columns(["Created", "Contents", "State"]),
            ...(remove ? [{ id: "delete", header: "Action", cell: s => <Button
              disabled={s.State !== "available" || !s.epoch} onClick={() => remove(s)}
              ariaLabel={"Review deletion of " + s.Snapshot}>Review deletion</Button> }] : []),
          ]} />}
      {backupError ? <Alert type="warning">PBS inventory unavailable. Refresh the inventory.</Alert> :
        <Table variant="embedded" header={<strong>Mnemosyne backups ({backups.length})</strong>}
          empty="No matching backups" wrapLines items={backups.slice((current - 1) * 5, current * 5)}
          pagination={pages > 1 && <Pagination currentPageIndex={current} pagesCount={pages}
            ariaLabels={{ nextPageLabel: "Next backups", previousPageLabel: "Previous backups", pageLabel: n => "Page " + n }}
            onChange={e => turn(e.detail.currentPageIndex)} />}
          columnDefinitions={[
            { id: "backup", header: "Created", cell: b => <><Link
              href={"#backups/" + encodeURIComponent(b.Volume)}>{b.Created}</Link>{b.Timing && <div>{b.Timing}</div>}</> },
            ...columns(["Size", "Verification", "Protected"]),
            ...(restore ? [{ id: "restore", header: "Action", cell: b => <Button
              disabled={b.Recovery !== "Check destination"} onClick={() => restore(b)}
              ariaLabel={"Select backup from " + b.Created}>Select for restore</Button> }] : []),
          ]} />}
      Matching uses guest ID and type. An older backup can belong to a previous guest. Restore creates an isolated copy after approval.
    </SpaceBetween>
  </ExpandableSection>;
}

function GuestControllerStatus({ resize }) {
  const [data, update] = useState();
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    let timer;
    async function read() {
      try {
        const state = await request("/automation", null, signal);
        if (!signal.aborted) update(state);
      } catch {
        if (!signal.aborted) update(null);
      }
      if (!signal.aborted) timer = setTimeout(read, 10000);
    }
    read();
    return () => { controller.abort(); clearTimeout(timer); };
  }, []);
  const current = data?.jobs?.[0];
  if (current && ["queued", "checking", "review", "approved", "applying"].includes(current.status))
    return <Link href={"#" + current.spec.tool + "/job/" + current.id}>Open current job · {current.spec.name || current.spec.tool} · {current.status}</Link>;
  if (resize) return data?.resizeEnabled ? null : <span>Automatic resizing is awaiting activation.</span>;
  return data === undefined ? <StatusIndicator type="loading">Checking Mac watcher</StatusIndicator> :
    <ControllerStatus data={data} guest />;
}

function Components({ item, volumes, modes, edit }) {
  const [open, expand] = useState(false);
  const [query, filter] = useState("");
  const [report, show] = useState(null);
  const [version, refresh] = useState(0);
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    const { signal } = controller;
    request("/inspect/guest/" + item.ID + "/components?node=" + encodeURIComponent(item.Host), null, signal)
      .then(data => { if (!signal.aborted) show(data); })
      .catch(() => { if (!signal.aborted) show(false); });
    return () => controller.abort();
  }, [open, version, item.ID, item.Host]);
  const rows = report && componentRows(item, report, volumes);
  return <ExpandableSection headerText="Hardware and resources" expanded={open}
    onChange={e => { show(null); expand(e.detail.expanded); }}>
    <SpaceBetween size="s">
      <SpaceBetween direction="horizontal" size="s" alignItems="center">
        <Button disabled={!report && report !== false} onClick={() => { show(null); refresh(v => v + 1); }}>Reload hardware</Button>
        {report?.locked && <StatusIndicator type="warning">Guest locked</StatusIndicator>}
      </SpaceBetween>
      {report === null ? <StatusIndicator type="loading">Reading configuration</StatusIndicator> :
        !rows ? <Alert type="warning">Cannot match hardware to this instance. Refresh inventory and retry.</Alert> :
        <Table variant="embedded" wrapLines empty="No matching settings"
          items={rows.filter(r => [r.Key, r.Option, r.Current, r.Pending].join(" ").toLowerCase().includes(query.toLowerCase()))}
          filter={<TextFilter filteringText={query} filteringAriaLabel="Filter hardware" filteringPlaceholder="Find a setting, device or value"
            onChange={e => filter(e.detail.filteringText)} />}
          columnDefinitions={[
            { id: "option", header: "Setting or device", cell: r => <><strong>{r.Option}</strong>{r.Key !== r.Option && <div>{r.Key}</div>}</> },
            { id: "current", header: "Current", cell: r => String(r.Current) },
            { id: "pending", header: "Pending", cell: r => r.Pending === "—" ? "—" : <strong>{String(r.Pending)}</strong> },
            ...(edit ? [{ id: "action", header: "Terraform", cell: r => modes[r.edit] ?
              <Button variant="inline-link" onClick={() => edit(r.edit, r)}>{r.edit === "hardware" ? "Edit " + r.Option.toLowerCase() : modes[r.edit]}</Button> : "—" }] : []),
          ]} />}
      Explicit settings only. Some device details are hidden. The controller checks Terraform eligibility during preview.
    </SpaceBetween>
  </ExpandableSection>;
}

function GuestSettings({ item, inventory, accessConfirmation, history, remove, restoreVolume }) {
  const [mode, choose] = useState(restoreVolume ? "restore" : "");
  const [value, setValue] = useState("");
  const [field, setField] = useState(null);
  const [storage, setStorage] = useState(null);
  const [selected, setPoint] = useState(restoreVolume);
  const [target, setTarget] = useState({ label: item.Host, value: item.Host });
  const [report, show] = useState(null);
  const [error, fail] = useState("");
  const [busy, wait] = useState(false);
  const kind = guestKinds[item.Type];
  const ha = inventory.ha.find(x => x.Resource === (kind === "lxc" ? "ct:" : "vm:") + item.ID);
  const [rows, setRows] = useState(null);
  const hardware = mode === "hardware" || mode === "disk";
  useEffect(() => {
    if (!hardware) return;
    let active = true;
    request("/inspect/guest/" + item.ID + (mode === "disk" ? "/disks" : "/settings"))
      .then(data => { if (active) setRows(Array.isArray(data) ? data : false); })
      .catch(() => { if (active) setRows(false); });
    return () => { active = false; };
  }, [item.ID, mode, hardware]);
  const settings = {
    hardware: [
      { label: kind === "qemu" ? "Cores per socket" : "CPU cores", value: "cores" },
      { label: "Dedicated memory (MiB)", value: "memory" },
    ],
    tags: [{ label: "Add tag", value: "tag-add" }, { label: "Remove tag", value: "tag-remove" }],
    order: [{ label: "Boot order", value: "boot_order" }],
    boot: [{ label: "Start at boot", value: "onboot" }],
    disk: [{ label: "New total size (GiB)", value: "disk" }],
    ha: [
      { label: "Maximum local restarts", value: "max_restart", description: "Current · " + (ha?.["Max restarts"] ?? "default") },
      { label: "Maximum relocations", value: "max_relocate", description: "Current · " + (ha?.["Max relocations"] ?? "default") },
    ],
  };
  const order = item["Boot order"];
  const candidate = hardware && rows && hardwareEdit(item, field.value, rows, value, inventory.volumes);
  const change = candidate?.disk && field.volume && (candidate.disk.Volume !== field.volume || candidate.disk.Device !== field.device)
    ? { error: "The selected disk changed. Close the editor and refresh inventory." } : candidate;
  const boot = item["Start at boot"];
  const modes = { hardware: "Edit hardware", tags: "Edit tags", disk: "Grow disk",
    ...(kind === "qemu" && order && { order: "Edit boot order" }),
    ...(!ha && !item["HA target"] && boot && { boot: "Start at boot" }), ha: "HA policy", clone: "Clone", restore: "Restore" };
  const points = history.backupError ? [] : history.backups.filter(b => b.Recovery === "Check destination")
    .map(b => ({ archive: b, label: backupLabel(b), description: b.Volume + " · " + b.Size + " · " + b.Verification + " · Protected: " + b.Protected, value: encodeURIComponent(b.Volume), time: Number(b.Volume.split("/").at(-1)) }));
  const point = points.find(p => p.value === selected) || null;
  const edit = settings[mode];
  const checkCommand = copyCommand(item, mode, target.value, point?.time);
  const command = mode === "order" ? bootCommand(item, value) : edit ? change?.command :
    report && storage && copyCommand(item, mode, target.value, point?.time, storage.value);
  const tags = (item.Tags || "").split(";").filter(Boolean);
  const editable = tags.filter(tag => !/^\d+(?:\.\d+)*$/.test(tag));
  const adding = field?.value === "tag-add";
  const invalid = hardware ? !change?.valid : mode === "order" ? !order || value.join(" → ") === order : mode === "tags" ? (adding ?
    !/^[a-z0-9_][a-z0-9_.+-]{0,63}$/.test(value) || /^\d+(?:\.\d+)*$/.test(value) || tags.includes(value) :
    !editable.includes(value)) : !/^\d+$/.test(value) || (mode === "ha" && !ha);
  function reset(next, component) {
    if (next !== mode) setRows(null);
    choose(next);
    setValue(["hardware", "disk"].includes(next) ? null : next === "order" ? order.split(" → ") :
      next === "boot" ? (boot === "Enabled" ? "0" : "1") : "");
    const selected = settings[next]?.find(f => f.value === component?.Key) || settings[next]?.[0];
    setField(component?.volume ? { ...selected, volume: component.volume, device: component.Key } : selected || null);
    setPoint(null); show(null); setStorage(null); fail("");
  }
  async function preview() {
    wait(true); fail(""); show(null);
    const guest = { id: item.ID, host: item.Host, kind, name: item.Name };
    try {
      if (edit || report) {
        const change = edit ? { workflow: "guest-edit", field: field.value, value: mode === "tags" || mode === "order" ? value : Number(value) } :
          { workflow: "guest-copy", operation: mode, target: target.value, storage: storage.value,
            time: mode === "restore" ? point.time : 0 };
        const result = await request("/automation", { action: "preview", accessConfirmation, spec: {
          ...guest, tool: "terraform", ...change,
        } });
        location.hash = "terraform/job/" + result.jobs[0].id;
      } else {
        setStorage(null);
        show(await request("/guest/recovery", {
          ...guest, action: mode, target: target.value, time: point ? point.time : undefined,
        }));
      }
    } catch (e) { fail(e.message); }
    finally { wait(false); }
  }
  return (
    <SpaceBetween size="s">
      {[
        ["Configuration", ["hardware", "tags", "disk"]],
        ["Startup and HA", ["order", "boot", "ha"]],
        ["Copies", ["clone", "restore"]],
      ].map(([title, keys]) => <ActionRow key={title} title={title}>
        {keys.filter(id => modes[id]).map(id =>
          <Button key={id} disabled={busy} variant={mode === id ? "primary" : "inline-link"}
            onClick={() => reset(id)}>{modes[id]}</Button>)}
      </ActionRow>)}
      {!mode && <Components item={item} volumes={inventory.volumes} modes={modes} edit={reset} />}
      {!mode && <RecoveryHistory {...history} remove={remove} restore={b => {
        reset("restore"); setPoint(encodeURIComponent(b.Volume));
      }} />}
      {mode && (
        <SpaceBetween size="s">
          {mode === "order" ? <>
            <Alert type="warning">Current order · {order}. Network boot can start a PXE installer on the next reboot.
              The controller requires a matching editable Terraform list.</Alert>
            <Table variant="embedded" header={<strong>Proposed boot order</strong>} items={value}
              columnDefinitions={[
                { id: "position", header: "Priority", cell: device => value.indexOf(device) + 1 },
                { id: "device", header: "Device", cell: device => device },
                { id: "source", header: "Boot source", cell: device => bootSource(inventory, item, device) },
                { id: "move", header: "Move", cell: device => <SpaceBetween direction="horizontal" size="xs">
                  {[-1, 1].map(step => {
                    const i = value.indexOf(device), j = i + step;
                    const label = step < 0 ? "Up" : "Down";
                    return <Button key={step} ariaLabel={label + " " + device} disabled={busy || j < 0 || j >= value.length}
                      onClick={() => setValue(value.with(i, value[j]).with(j, device))}>{label}</Button>;
                  })}
                </SpaceBetween> },
              ]} />
          </> : mode === "boot" ? (
            <Alert type="warning" header={value === "1" ? "Enable start at boot?" : "Disable start at boot?"}>
              Currently {boot.toLowerCase()}. This affects future host restarts. Disabling it can leave this guest offline.
              The controller must find one editable Terraform declaration and verify the guest is outside HA.
            </Alert>
          ) : edit ? mode === "ha" && !ha ? (
            <Alert>This guest has no HA registration. Check High availability before adding it to Terraform.</Alert>
          ) : (
            <>
              {edit.length > 1 && <FormField label="Setting">
                <Select selectedOption={field} options={edit} disabled={busy}
                  onChange={({ detail }) => { setField(detail.selectedOption); setValue(hardware ? null : ""); fail(""); }} />
              </FormField>}
              {mode === "tags" ? <>
                <FormField label={field.label} description={"Current tags · " + (tags.join(", ") || "None")}
                  constraintText="Use one lowercase tag of up to 64 characters. Numeric address tags are maintained automatically.">
                  {adding ? <Input value={value} disabled={busy} onChange={e => setValue(e.detail.value)} /> :
                    <Select options={editable.map(tag => ({ label: tag, value: tag }))}
                      selectedOption={value ? { label: value, value } : null} disabled={busy}
                      placeholder="Choose a user tag" empty="No editable tags"
                      onChange={e => setValue(e.detail.selectedOption.value)} />}
                </FormField>
                <Alert type="warning">Changing tags can affect which guests automation selects. All other tags will be preserved.</Alert>
              </> : hardware && !change ? rows === false ?
                <Alert type="error">Cannot read hardware. Close and reopen the editor to retry.</Alert> :
                <StatusIndicator type="loading">Reading current hardware</StatusIndicator> :
                change?.error ? <Alert type="warning">{change.error}</Alert> :
                <FormField label={field.label} description={change ? [change.summary, change.context].filter(Boolean).join(" · ") : field.description}
                constraintText={mode === "disk" ? "Growth is permanent. Enter a larger total size up to 16384 GiB." :
                  mode === "ha" ? "Choose a retry limit from 0 to 10. This does not move or stop the guest." :
                    field.value === "memory" ? "Use a multiple of 128 MiB up to 524288 MiB." : "Choose 1 to 64 cores."}>
                <Input type="number" value={value ?? String(change.current)} disabled={busy} onChange={({ detail }) => setValue(detail.value)} />
              </FormField>}
              <span>Review the Terraform plan before approving. Repeating a resize opens the same active job.</span>
            </>
          ) : (
            <>
              <Alert>The controller creates a new stopped guest only after approval. Automatic startup stays off and network adapters are disconnected. Existing guests cannot be overwritten.</Alert>
              {mode === "restore" && !point && selected && <Alert type="warning">Backup unavailable. Choose another restore point.</Alert>}
              {mode === "restore" && <FormField label="Mnemosyne restore point" constraintText={point && decodeURIComponent(point.value)}>
                <Select options={points} selectedOption={point} disabled={busy}
                  filteringType="auto" placeholder="Choose a backup" empty="No matching backup for this guest type"
                  onChange={({ detail }) => { setPoint(detail.selectedOption.value); show(null); setStorage(null); fail(""); }} />
              </FormField>}
              {mode === "restore" && point && <ArchiveContents item={point.archive} backups={history.archives} points={inventory.backups} />}
              <FormField label="Destination host">
                <Select selectedOption={target} disabled={busy}
                  options={inventory.nodes.filter(n => n.State === "online").map(n => ({ label: n.Host, value: n.Host }))}
                  onChange={({ detail }) => { setTarget(detail.selectedOption); show(null); setStorage(null); fail(""); }} />
              </FormField>
              {checkCommand && <FormField label="Check destination with CLI or Codex" description="Read only. No preview or copy is queued.">
                <CopyToClipboard variant="inline" wrapText textToCopy={checkCommand} copyButtonAriaLabel="Copy destination check"
                  copySuccessText="Command copied" copyErrorText="Copy manually" />
              </FormField>}
              {report && <SpaceBetween size="s">
                <Alert header="Isolated recovery">
                  <ul>{report.notes.map(note => <li key={note}>{note}</li>)}</ul>
                  The Mac controller checks reserved IDs and disk capacity. Review the final guest ID before approval.
                </Alert>
                {report.required != null && <div>Provisioned disks · {gib(report.required)} · Adapters to disconnect · {report.adapters.join(", ") || "None"}</div>}
                {report.stores.every(s => s.capacity === "Insufficient") && <Alert type="warning">No storage has enough space. Choose another host.</Alert>}
                <FormField label="Destination storage">
                  <Select selectedOption={storage} disabled={busy}
                    options={report.stores.map(s => ({ label: s.name, value: s.name, description: gib(s.free) + " free · " + s.capacity, disabled: s.capacity === "Insufficient" }))}
                    placeholder="Choose storage" onChange={({ detail }) => setStorage(detail.selectedOption)} />
                </FormField>
              </SpaceBetween>}
            </>
          )}
          <GuestControllerStatus resize={hardware} />
          {command && <FormField label="Queue this preview with CLI or Codex"
            description="Use either interface to review the same resize.">
            <CopyToClipboard variant="inline" wrapText textToCopy={command} copyButtonAriaLabel="Copy Terraform preview"
              copySuccessText="Command copied" copyErrorText="Select the command and copy it manually" />
          </FormField>}
          {error && <Alert type="error">{error}</Alert>}
          <SpaceBetween direction="horizontal" size="xs">
            <Button disabled={busy} onClick={() => reset("")}>Close</Button>
            <Button variant="primary" loading={busy} onClick={preview}
              disabled={edit ? invalid : (!!report && !storage) || (mode === "restore" && !point)}>
              {edit ? "Queue Terraform preview" : report ? "Queue copy for review" : "Check destination"}
            </Button>
          </SpaceBetween>
        </SpaceBetween>
      )}
    </SpaceBetween>
  );
}
