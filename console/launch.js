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

export function launchReview(form, options, inventory) {
  const slot = options.find(o => o.value === form.slot);
  if (!slot || slot.disabled) return { error: slot?.description || "Choose an unclaimed VMID and address." };
  if (!/^nc-[a-z][a-z0-9-]{0,36}[a-z0-9]$/.test(form.name))
    return { error: "Use nc- followed by 2–38 lowercase letters, digits or hyphens. Start with a letter and end with a letter or digit." };
  if (inventory.guests.some(g => g.name === form.name)) return { error: "This guest name is already in use." };
  const vm = form.kind === "vm";
  const min = vm ? 24 : 8;
  if (!/^\d+$/.test(form.disk) || Number(form.disk) < min || Number(form.disk) > 64)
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
