const assert = require("node:assert/strict");
const { test } = require("node:test");
const { CoreCancelled, invokeCore } = require("../out/process.js");
const { setupProject } = require("../out/setup.js");

const python = { id: "python:check", state: "ready", message: "Verified cached Ruff." };
const unavailable = { id: "terraform:check", state: "unsupported", message: "Use an approved local tool." };
const ruff = { tool: "ruff", bytes: 9496139 };
const biome = { tool: "biome", bytes: 45000000 };

function envelope(operation, coverage, downloads = []) {
  return {
    code: coverage.every(({ state }) => state === "ready") ? 0 : 2,
    stderr: "",
    stdout: JSON.stringify({ schema_version: 1, event: "result", sequence: 0, operation,
      result: { coverage }, extensions: { downloads } }),
  };
}

test("one confirmation prepares only the planned tools for a mixed workspace", async () => {
  const calls = [];
  const progress = [];
  let confirmation = 0;
  const plan = [ruff, biome];
  const result = await setupProject(async (args) => {
    calls.push(args);
    if (args[0] === "status") return envelope("status", [unavailable], plan);
    if (args.includes("--offline")) return envelope("setup", [python, unavailable]);
    return envelope("setup", [python]);
  }, async (downloads) => {
    confirmation++;
    assert.deepEqual(downloads, plan);
    return "download";
  }, (message) => progress.push(message));

  assert.equal(confirmation, 1);
  assert.deepEqual(calls, [
    ["status", "--format=json-v1"],
    ["setup", "--tool", "ruff", "--yes", "--format=json-v1"],
    ["setup", "--tool", "biome", "--yes", "--format=json-v1"],
    ["setup", "--offline", "--format=json-v1"],
  ]);
  assert.equal(progress.length, 3);
  assert.equal(result.state, "partial");
  assert.deepEqual(result.coverage, [python, unavailable]);
});

test("a single-language offline setup can become ready without approval or downloads", async () => {
  const calls = [];
  const result = await setupProject(async (args) => {
    calls.push(args);
    return args[0] === "status" ? envelope("status", [python], [ruff]) : envelope("setup", [python]);
  }, () => assert.fail("unexpected request for consent"), () => {}, true);
  assert.equal(result.state, "ready");
  assert.deepEqual(calls, [["status", "--format=json-v1"], ["setup", "--offline", "--format=json-v1"]]);
});

test("declined and invalid plans never start a download", async () => {
  let calls = 0;
  const declined = await setupProject(async () => {
    calls++;
    return envelope("status", [python], [ruff]);
  }, async () => "decline", () => {});
  assert.equal(declined.state, "declined");
  assert.equal(calls, 1);
  await assert.rejects(setupProject(async () => envelope("status", [python], [
    { tool: "unapproved-tool", bytes: 10 },
  ]), () => assert.fail("unexpected request for consent"), () => {}), /invalid download plan/);
});

test("a failed attempt retains its reason and cancellation stops later setup", async () => {
  const failed = { id: "ruff:setup", state: "failed", message: "Could not verify the archive." };
  const result = await setupProject(async (args) => args[0] === "status"
    ? envelope("status", [python], [ruff])
    : envelope("setup", args.includes("--offline") ? [unavailable] : [failed]),
  async () => "download", () => {});
  assert.deepEqual(result.attempts, [failed]);
  assert.equal(result.state, "partial");
  const launched = [];
  await assert.rejects(setupProject(async (args) => {
    if (args[0] === "status") return envelope("status", [python], [ruff, biome]);
    launched.push(args[2]);
    throw new CoreCancelled();
  }, async () => "download", () => {}), CoreCancelled);
  assert.deepEqual(launched, ["ruff"]);
});

test("core cancellation interrupts an active subprocess", async () => {
  const abort = new AbortController();
  const result = invokeCore(process.execPath, ["-e", "setTimeout(() => {}, 30000)"], process.cwd(), {
    timeoutMs: 10_000, maxBytes: 1024, signal: abort.signal,
  });
  const timer = setTimeout(() => abort.abort(), 100);
  try { await assert.rejects(result, CoreCancelled); }
  finally { clearTimeout(timer); }
});
