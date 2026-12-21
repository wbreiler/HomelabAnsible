const vmPhases = new Map([
  ["INFO: starting kvm to execute backup task", "Starting backup process"],
  ["INFO: issuing guest-agent 'fs-freeze' command", "Filesystem freeze requested"],
  ["INFO: issuing guest-agent 'fs-thaw' command", "Filesystem thaw requested"],
  ["INFO: Waiting for server to finish backup validation...", "Waiting for server validation"],
  ["INFO: stopping kvm after backup task", "Stopping backup process"],
  ["INFO: aborting backup job", "Aborting backup"],
]);

function vmEvent(text) {
  const phase = vmPhases.get(text);
  if (phase) return { Phase: phase };
  const bitmap = /^INFO: ((?:scsi|sata|virtio|ide|efidisk|tpmstate)\d{1,3}(?:-backup)?): dirty-bitmap status: (created new|disabled \((?:no support|old bitmap cleared)\)|OK \((?:drive clean|\d+(?:\.\d+)? (?:[KMGTPE]i)?B of \d+(?:\.\d+)? (?:[KMGTPE]i)?B dirty)\)|existing bitmap was invalid and has been cleared|expected bitmap was missing and has been recreated)$/.exec(text);
  if (bitmap) return { [bitmap[1] + " bitmap"]: bitmap[2] };
  const delta = /^INFO: using fast incremental mode \(dirty-bitmap\), (\d+(?:\.\d+)? (?:[KMGTPE]i)?B) dirty of (\d+(?:\.\d+)? (?:[KMGTPE]i)?B) total$/.exec(text);
  if (delta) return { "Changed blocks": delta[1] + " of " + delta[2] };
  const reused = /^INFO: backup was done incrementally, reused (\d+(?:\.\d+)? (?:[KMGTPE]i)?B) \((\d{1,3})%\)$/.exec(text);
  if (reused && Number(reused[2]) <= 100) return { Reused: reused[1] + " (" + reused[2] + "%)" };
  const sent = /^INFO: transferred (\d+(?:\.\d+)? (?:[KMGTPE]i)?B) in (\d+|<1) seconds(?: \((\d+(?:\.\d+)? (?:[KMGTPE]i)?B\/s)\))?$/.exec(text);
  if (sent) return { Phase: "Transfer reported", Transferred: sent[1] + " in " + sent[2] + "s" + (sent[3] ? " · " + sent[3] : "") };
}

// Keep compact per-attempt results even when the console drops older output.
export function backupChunk(previous, lines) {
  const entries = previous.entries.slice();
  let storage = previous.storage;
  for (const { n, text } of lines) {
    if (text.startsWith("INFO: starting new backup job: vzdump ")) {
      const stores = [...text.matchAll(/ --storage (\S+)/g)];
      storage = stores.length === 1 && stores[0][1] === "mnemosyne";
      continue;
    }
    const start = /^INFO: Starting Backup of VM (\d+) \((lxc|qemu)\)$/.exec(text);
    if (start) {
      entries.push({ n, id: Number(start[1]), type: start[2], warnings: 0 });
      continue;
    }
    const last = entries.at(-1);
    const fail = /^ERROR: Backup of VM (\d+) failed(?: -|$)/.exec(text);
    const finish = /^INFO: Finished Backup of VM (\d+) \((\d+:\d+:\d+)\)$/.exec(text);
    if (fail || finish) {
      const id = Number((fail || finish)[1]);
      const result = fail ? "Failed" : "Finished";
      if (last && !last.result && last.id === id) {
        entries[entries.length - 1] = { ...last, result, duration: finish?.[2] };
      } else {
        entries.push({ n, id, result, duration: finish?.[2] });
      }
      continue;
    }
    if (!last || last.result) continue;
    if (last.type === "lxc") {
      const progress = /^INFO: processed (\d+(?:\.\d+)? (?:[KMGTPE]i)?B) in (\d+[dhms](?: \d+[hms]){0,3}), uploaded (\d+(?:\.\d+)? (?:[KMGTPE]i)?B)$/.exec(text);
      if (progress) {
        const [, processed, elapsed, uploaded] = progress;
        entries[entries.length - 1] = { ...last, phase: "Directory upload", upload: { processed, elapsed, uploaded } };
        continue;
      }
      const sync = /^INFO: (first|final) sync finished - transferred (\d+(?:\.\d+)?[KMGTPE]?) bytes in (\d+)s$/.exec(text);
      const resumed = /^INFO: guest is online again after (\d+) seconds?$/.exec(text);
      const phase = text.startsWith("INFO: starting first sync ") ? "Initial sync" :
        text === "INFO: suspending guest" ? "Suspending" :
        text.startsWith("INFO: starting final sync ") ? "Final sync" :
        text === "INFO: resuming guest" ? "Resuming" :
        text.startsWith("INFO: Upload directory ") ? "Directory upload" : null;
      if (sync || resumed || phase) {
        const event = sync ? { phase: sync[1] === "first" ? "Initial sync complete" : "Final sync complete",
          [sync[1] + "Sync"]: sync[2] + " bytes in " + sync[3] + "s" } :
          resumed ? { phase: "Guest resumed", resumedAfter: resumed[1] + "s" } : { phase };
        entries[entries.length - 1] = { ...last, ...event };
        continue;
      }
    }
    if (last.type === "qemu") {
      const event = vmEvent(text);
      if (event) {
        entries[entries.length - 1] = { ...last, vm: { ...last.vm, ...event } };
        continue;
      }
    }
    const device = last.type === "qemu" ?
      /^INFO: (include|exclude) disk '((?:scsi|sata|virtio|ide|efidisk|tpmstate)\d{1,3})' '[^']+'(?: .*)?$/.exec(text) :
      /^INFO: (including|excluding (?:bind|device|volume)) mount point (rootfs|mp\d{1,3}) \('[^']+'\) (in backup|from backup \(.+\))$/.exec(text);
    if (device) {
      const key = device[1].startsWith("in") ? "included" : "excluded";
      if (device[3] && (key === "included") !== (device[3] === "in backup")) continue;
      const seen = last[key] || [];
      if (!seen.includes(device[2])) entries[entries.length - 1] = { ...last, [key]: [...seen, device[2]] };
      continue;
    }
    const progress = /^INFO: +(\d{1,3})% \((\d+(?:\.\d+)? (?:[KMGTPE]i)?B of \d+(?:\.\d+)? (?:[KMGTPE]i)?B)\) in ([0-9dhms ]+), read: (\d+(?:\.\d+)? (?:[KMGTPE]i)?B\/s), write: (\d+(?:\.\d+)? (?:[KMGTPE]i)?B\/s)$/.exec(text);
    if (progress && last.type === "qemu" && Number(progress[1]) <= 100) {
      const [, percent, size, elapsed, read, write] = progress;
      entries[entries.length - 1] = { ...last, vm: { ...last.vm, Phase: Number(percent) === 100 ? "Transfer at 100%" : "Transferring" },
        transfer: { percent: Number(percent), size, elapsed, read, write } };
      continue;
    }
    const mode = /^INFO: backup mode: (snapshot|suspend|stop)$/.exec(text);
    const archive = /^INFO: creating Proxmox Backup Server archive '(ct|vm)\/(\d+)\/(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)'$/.exec(text);
    if (mode) entries[entries.length - 1] = { ...last, mode: mode[1] };
    if (/^WARN(?:ING)?:/.test(text)) entries[entries.length - 1] = { ...last, warnings: last.warnings + 1 };
    if (storage && archive) {
      const matches = archive[2] === String(last.id) && archive[1] === (last.type === "lxc" ? "ct" : "vm");
      const stamp = Date.parse(archive[3]);
      const valid = Number.isFinite(stamp) && new Date(stamp).toISOString() === archive[3].replace("Z", ".000Z");
      const key = archive[1] + "/" + last.id + "/" + stamp / 1000;
      const unique = last.archive === undefined || last.archive === key;
      entries[entries.length - 1] = { ...last, archive: matches && valid && unique ? key : null };
    }
  }
  return { entries, storage };
}

export function backupResults(run, done, backups) {
  return run.entries.map((entry, index) => {
    const matches = entry.archive && entry.result === "Finished" ? backups.filter(b =>
      b.ID === entry.id && b.Format === (entry.type === "lxc" ? "pbs-ct" : "pbs-vm") &&
      b.Volume?.endsWith("/" + entry.archive)) : [];
    return { ...entry, point: matches.length === 1 ? matches[0] : null,
      result: entry.result || (done || index < run.entries.length - 1 ? "Incomplete" : "In progress") };
  });
}

// A restore point may appear while its batch is still running. Batch tasks often have no VMID.
export async function backupOrigin(point, recent, archive, read) {
  const stamp = Number(point.Volume.split("/").at(-1));
  const kind = { "pbs-vm": "vm", "pbs-ct": "ct" }[point.Format];
  if (!kind || !Number.isSafeInteger(stamp) || stamp <= 0 ||
    point.Volume !== [point.Storage, kind, point.ID, stamp].join("/")) throw Error("Invalid backup identity");
  const tasks = new Map();
  const inScope = t => t.starttime >= stamp - 86400 && t.starttime <= stamp &&
    (!t.id || String(t.id) === String(point.ID));
  for (const t of recent) {
    if (t.type === "vzdump" && t.ref && Number.isSafeInteger(t.starttime) && !t.endtime && inScope(t))
      tasks.set(t.ref, t);
  }
  for (let page = 0; ; page++) {
    if (page === 5) throw Error("Too many archive pages");
    const batch = await archive(new URLSearchParams({ type: "vzdump", since: Math.max(0, stamp - 86400), until: stamp, page }));
    if (typeof batch.more !== "boolean") throw Error("Incomplete task archive");
    for (const t of batch.rows) {
      if (t.type !== "vzdump" || !t.ref || !Number.isSafeInteger(t.starttime) || !Number.isSafeInteger(t.endtime))
        throw Error("Incomplete task archive");
      if (inScope(t) && stamp <= t.endtime)
        tasks.set(t.ref, t);
    }
    if (!batch.more) break;
  }
  let match;
  for (const task of tasks.values()) {
    let run = { entries: [] }, running;
    for (let start = 0; ; start += 200) {
      if (start >= 10000) throw Error("Log too long");
      const page = await read(task.ref, start);
      running = page.running;
      if (typeof running !== "boolean" || (task.endtime && running) || page.lines.length > 200 ||
        page.lines.some((l, i) => l.n !== start + i + 1 || typeof l.text !== "string") ||
        page.more !== (page.lines.length === 200)) throw Error("Incomplete output");
      run = backupChunk(run, page.lines);
      if (!page.more) break;
    }
    for (const entry of backupResults(run, !running, [point])) {
      if (entry.archive !== kind + "/" + point.ID + "/" + stamp) continue;
      if (match) throw Error("Ambiguous backup");
      match = { task, entry, running };
    }
  }
  return match || null;
}
