export function launchSlots(data, inventory) {
  return Object.entries(data.slots).map(([value, address]) => {
    const taken = inventory?.guests.some(g => String(g.vmid) === value);
    const inUse = inventory?.networks.some(n => n.ip?.split("/")[0] === address.split("/")[0]);
    const reason = !Array.isArray(data.occupied) ? "Runner status unavailable" :
      data.occupied.includes(value) ? "Occupied or awaiting reconciliation" :
      taken ? "VMID in use" : inUse ? "Configured address in use" :
      !inventory || inventory.errors?.includes("/cluster/resources") ? "Inventory unavailable" : "";
    return { value, label: value + " · " + address, disabled: !!reason, description: reason || "Unclaimed · verify in plan" };
  });
}

function validDisk(form) {
  return /^\d+$/.test(form.disk) && Number(form.disk) >= (form.kind === "vm" ? 24 : 8) && Number(form.disk) <= 64;
}

export function launchCapacity(form, { node, placement }, inventory) {
  const vm = form.kind === "vm";
  const hosts = inventory?.nodes?.filter(h => h.node === node) || [];
  const stores = inventory?.storage?.filter(s => s.node === node && s.storage === placement.storage) || [];
  const host = hosts.length === 1 && hosts[0].status === "online" && hosts[0];
  const pool = stores.length === 1 && stores[0].status === "available" &&
    stores[0].content?.split(",").includes(vm ? "images" : "rootdir") && stores[0];
  const media = inventory?.images?.some(i => i.volid === placement[form.kind] &&
    (i.node === node || i.node === "Shared") && i.content === (vm ? "iso" : "vztmpl") && i.size > 0);
  function row(resource, total, used, requested) {
    const free = Number.isFinite(total) && Number.isFinite(used) && total > 0 && used >= 0 && used <= total
      ? total - used : null;
    return { resource, free, requested, remaining: free == null || requested == null ? null : free - requested };
  }
  return { media, rows: [
    row("RAM · " + node, host?.maxmem, host?.mem, Number(form.memory) * 2 ** 20),
    row("Disk · " + placement.storage, pool?.maxdisk, pool?.disk,
      validDisk(form) ? Number(form.disk) * 2 ** 30 + (vm ? 4 * 2 ** 20 : 0) : null),
  ] };
}

export function launchReview(form, options, inventory) {
  const slot = options.find(o => o.value === form.slot);
  if (!slot || slot.disabled) return { error: slot?.description || "Choose an unclaimed VMID and address." };
  if (!/^nc-[a-z][a-z0-9-]{0,36}[a-z0-9]$/.test(form.name))
    return { error: "Use nc- followed by 2–38 lowercase letters, digits or hyphens. Start with a letter and end with a letter or digit." };
  if (inventory.guests.some(g => g.name === form.name)) return { error: "This guest name is already in use." };
  const vm = form.kind === "vm";
  const min = vm ? 24 : 8;
  if (!validDisk(form))
    return { error: "Choose a whole disk size from " + min + " to 64 GiB." };
  const key = vm ? "" : form.key.trim().split(/\s+/).slice(0, 2).join(" ");
  if (!vm && !/^ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI[A-P][A-Za-z0-9+/]{42}$/.test(key))
    return { error: "Paste an Ed25519 public key from a .pub file." };
  const spec = { ...form, key, cores: Number(form.cores), memory: Number(form.memory), disk: Number(form.disk) };
  return { spec, command: "console/nash plan " + [form.kind, form.slot, form.name, "--cores", spec.cores,
    "--memory", spec.memory, "--disk", spec.disk].join(" ") + (vm ? "" : " --key PATH.pub") };
}

export function launchStatus(job, host, guests, tasks) {
  const s = job.spec;
  const kind = s.kind === "vm" ? "qemu" : "lxc";
  const matches = guests.filter(g => String(g.vmid) === s.slot);
  if (!matches.length) return { message: "Guest ID is not present in the current cluster report." };
  const g = matches[0];
  if (matches.length !== 1 || g.type !== kind || g.name !== s.name || g.node !== host || g.template)
    return { message: "Guest identity or placement differs. Check the instance inventory." };
  const types = kind === "qemu" ? ["qmcreate", "qmstart"] : ["vzcreate", "vzstart"];
  return { guest: g, tasks: tasks.filter(t => types.includes(t.type) && t.node === g.node &&
    String(t.id) === s.slot && t.ref && t.starttime >= job.created &&
    (job.status === "applying" || t.starttime <= job.updated)) };
}
