const assert = require("node:assert/strict");
const fs = require("node:fs");
const test = require("node:test");
const vm = require("node:vm");

test("a delayed save locks edits and an upload preserves a new draft", async () => {
  const elements = {};
  const el = id => elements[id] ??= {addEventListener() {}};
  const context = vm.createContext({
    window: el("window"), document: {getElementById: el}, setInterval() {},
    fetch: () => new Promise(() => {}), confirm: () => false,
  });
  vm.runInContext(fs.readFileSync(__dirname + "/editor.js", "utf8"), context);
  vm.runInContext("data.sections={}; dirty=true", context);
  let finish;
  context.api = () => new Promise(resolve => { finish = resolve; });
  const saving = el("saveSection").onclick();
  assert.equal(el("comparison").inert, true);
  assert.equal(el("rows").inert, true);
  finish();
  await saving;
  assert.equal(el("comparison").inert, false);

  el("file").files = [{name: "test", size: 1}];
  el("upload").querySelector = () => el("submit");
  const upload = el("upload").onsubmit({preventDefault() {}});
  el("draft").oninput();
  context.api = async () => [{id: "new"}];
  finish({id: "new"});
  await upload;
  assert.match(el("uploadStatus").textContent, /finishing your edit/);
  assert.equal(vm.runInContext("dirty", context), true);
});
