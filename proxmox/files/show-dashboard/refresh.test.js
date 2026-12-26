const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

test('abort a stalled status request and recover on the next poll', async () => {
  const html = fs.readFileSync(__dirname + '/index.html', 'utf8');
  const elements = {};
  const timers = new Map();
  const context = vm.createContext({
    AbortController,
    document: {getElementById: id => elements[id] ??= {}},
    setInterval() {},
    setTimeout(fn, ms) { timers.set(ms, fn); return ms; },
    clearTimeout: ms => timers.delete(ms),
    fetch: (_, {signal}) => new Promise((resolve, reject) => signal.addEventListener('abort', reject)),
  });
  const pending = vm.runInContext(html.match(/<script>([\s\S]*?)<\/script>/)[1], context);
  timers.get(12000)();
  await pending;
  assert.match(elements.status.textContent, /Retrying/);
  context.fetch = async () => ({ok: true, json: async () => ({timezone: 'UTC', moon: 'full_moon'})});
  await timers.get(60000)();
  assert.equal(elements.phase.textContent, 'Full moon');
  assert.equal(elements.status.textContent, '');
  assert.equal(timers.has(12000), false);
});
