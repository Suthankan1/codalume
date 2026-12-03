const assert = require("node:assert/strict");
const test = require("node:test");
const { SavedAnalysis, supportedSavedSource } = require("../out/saved-analysis.js");

async function until(predicate) {
  const end = Date.now() + 1000;
  while (!predicate() && Date.now() < end) await new Promise(resolve => setTimeout(resolve, 5));
  assert.ok(predicate(), "scheduled analysis did not reach the expected state");
}

test("debounce rapid saves and discard superseded results with one active analysis", async () => {
  const started = [];
  const published = [];
  const queue = new SavedAnalysis(async (value, signal) => {
    const entry = { value, signal };
    const done = new Promise(resolve => { entry.finish = resolve; });
    started.push(entry);
    await done;
    if (!signal.aborted) published.push(value);
  }, 10);
  queue.schedule("file", 1);
  queue.schedule("file", 2);
  await until(() => started.length === 1);
  assert.equal(started[0].value, 2);
  queue.schedule("file", 3);
  queue.schedule("sibling", 4);
  assert.equal(started[0].signal.aborted, true);
  started[0].finish();
  await until(() => started.length === 2);
  assert.equal(started[1].value, 3);
  assert.deepEqual(published, []);
  started[1].finish();
  await until(() => started.length === 3);
  assert.equal(started[2].value, 4);
  started[2].finish();
  await until(() => published.length === 2);
  assert.deepEqual(published, [3, 4]);
});

test("drop renamed work and cap pending saved paths", async () => {
  const finished = [];
  const queue = new SavedAnalysis(async (value) => { finished.push(value); }, 10);
  for (let number = 0; number < 24; number++) queue.schedule(String(number), number);
  queue.cancel("23");
  await until(() => finished.length === 15);
  assert.deepEqual(finished, Array.from({ length: 15 }, (_, entry) => entry + 8));
  queue.schedule("disabled", "disabled");
  queue.cancelAll();
  queue.schedule("renamed", "renamed");
  await until(() => finished.includes("renamed"));
  assert.ok(!finished.includes("disabled"));
  assert.ok(supportedSavedSource("fixture é.pyi"));
  assert.ok(supportedSavedSource("fixture.tfvars"));
  assert.ok(!supportedSavedSource("archive.py.txt"));
});
