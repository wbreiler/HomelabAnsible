// Retain the last reported measurements even after the output window rolls over.
export function migrationChunk(previous, lines) {
  const next = { ...previous, disks: { ...previous.disks } };
  for (const { text } of lines) {
    const line = text.replace(/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d /, "");
    const start = /^starting migration of (?:CT|VM) \d+ to node '([\w.-]+)'/.exec(line);
    const clone = /^create full clone of drive ((?:scsi|sata|virtio|ide|efidisk|tpmstate)\d{1,3}) /.exec(line);
    const disk = /^(?:mirror-((?:scsi|sata|virtio|ide|efidisk|tpmstate)\d{1,3}): )?transferred (\d+(?:\.\d+)? (?:[KMGTPE]i)?B) of (\d+(?:\.\d+)? (?:[KMGTPE]i)?B) \((\d{1,3}(?:\.\d+)?)%\)(?: in ([\dhms ]+)(?:, ready)?)?$/.exec(line);
    const memory = /^migration active, transferred ([\d.]+ (?:[KMGT]i)?B) of ([\d.]+ (?:[KMGT]i)?B) VM-state, ([\d.]+ (?:[KMGT]i)?B\/s)$/.exec(line);
    const moved = /^migration completed, transferred ([\d.]+ (?:[KMGT]i)?B) VM-state$/.exec(line);
    const average = /^average migration speed: ([\d.]+ (?:[KMGT]i)?B\/s) - downtime (\d+ ms)$/.exec(line);
    const estimate = /^total estimated size is (\d+(?:\.\d+)?[KMGTPE]?)$/.exec(line);
    const finish = /^migration finished successfully \(duration (\d+:\d\d:\d\d)\)$/.exec(line);
    if (start) {
      next.target = start[1];
      next.phase = "Migration started";
    } else if (line.startsWith("copying volume ")) {
      next.phase = "Preparing disk copy";
      next.device = null;
    } else if (clone) {
      next.device = clone[1];
      next.phase = "Copying " + next.device;
    } else if (line.startsWith("adding source volume ")) {
      next.phase = "Updating disk configuration";
    } else if (line === "start replication job" || line === "replicating disk images") {
      next.phase = "Replicating disks";
    } else if (estimate) {
      next.estimate = estimate[1];
      next.phase = "Sending storage";
    } else if (line === "end replication job") next.phase = "Replication ended";
    else if (disk && Number(disk[4]) <= 100) {
      next.disks[disk[1] || next.device || "Disk copy"] = { sent: disk[2], size: disk[3], percent: Number(disk[4]), elapsed: disk[5] };
      next.phase = "Copying disk data";
    } else if (memory) {
      next.phase = "Transferring VM state";
      next.memory = memory[1] + " of " + memory[2] + " · " + memory[3];
    } else if (moved) {
      next.phase = "VM state transferred";
      next.memory = moved[1] + " transferred";
    } else if (average) next.average = average[1] + " · Downtime " + average[2];
    else if (line === "start final cleanup") next.phase = "Final cleanup";
    else if (line.startsWith("aborting phase ")) next.phase = "Aborting migration";
    else if (finish) next.phase = "Migration finish reported · " + finish[1];
    else if (line.startsWith("TASK ERROR:")) next.phase = "Task error";
    else if (line.startsWith("TASK WARNINGS:")) next.phase = "Task warnings";
  }
  return next;
}
