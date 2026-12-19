import assert from "node:assert/strict";
import { inventory, labels } from "./data.js";

const source = {
  guests: [
    { vmid: 1, type: "lxc", name: "sample", maxcpu: 2, maxmem: 2 ** 30 },
    { vmid: 2, type: "qemu", name: "template", template: 1 },
  ],
  nodes: [],
  networks: [],
  volumes: [],
  jobs: [],
  groups: [],
  activity: [],
  snapshots: [],
  replication: [],
  ha: [],
  terraform: [],
  ansible: [],
  images: [],
  backups: [
    { vmid: 1, ctime: 100 },
    { vmid: 3, ctime: 200 },
  ],
  storage: ["a", "b"].flatMap((node) => [
    { node, storage: "local" },
    { node, storage: "shared", shared: 1 },
  ]),
};
const rows = inventory(source);
assert.deepEqual(
  Object.keys(rows).sort(),
  Object.keys(labels)
    .filter((k) => k !== "home")
    .sort(),
);
assert.equal(rows.storage.length, 3);
assert.equal(rows.images.length, 1);
assert.equal(rows.instances.length, 0);
assert.equal(rows.containers.length, 1);
assert.equal(rows.types[0].Guests, 1);
assert.deepEqual(
  rows.backups.map((b) => b.Guest),
  ["Guest 3", "sample"],
);
