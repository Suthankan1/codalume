const assert = require("node:assert/strict");
const { createHash } = require("node:crypto");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { test } = require("node:test");
const { checkCore, runVersion } = require("../out/core.js");

const revision = "a".repeat(40);
const version = "0.1.0a3";
const payload = Buffer.from("candidate launcher fixture");
const sha256 = (bytes) => createHash("sha256").update(bytes).digest("hex");

async function context(t) {
  const base = await fs.mkdtemp(path.join(os.tmpdir(), "codalume extension test "));
  t.after(() => fs.rm(base, { recursive: true, force: true }));
  const extensionPath = path.join(base, "extension");
  const workspacePath = path.join(base, "project with spaces");
  await fs.mkdir(extensionPath);
  await fs.mkdir(workspacePath);
  return { extensionPath, workspacePath, trusted: true, localDesktop: true, platform: "linux", arch: "x64" };
}

async function install(env, files = [{ path: "codalume", size: payload.length, sha256: sha256(payload) }]) {
  const cores = path.join(env.extensionPath, "cores");
  const bundle = path.join(cores, "linux-x64");
  await fs.mkdir(bundle, { recursive: true });
  const manifest = Buffer.from(JSON.stringify({
    schema_version: 1, source_revision: revision, version, target: "linux-x64", files,
  }));
  await fs.writeFile(path.join(bundle, "candidate-manifest.json"), manifest);
  await fs.writeFile(path.join(cores, "linux-x64.json"), JSON.stringify({
    sourceRevision: revision, version, manifestSha256: sha256(manifest),
  }));
  const launcher = path.join(bundle, "codalume");
  await fs.writeFile(launcher, payload);
  return launcher;
}

test("untrusted and unsupported workspaces never resolve or start a core", async () => {
  const env = {
    extensionPath: "missing", workspacePath: "missing", trusted: false,
    localDesktop: true, platform: "linux", arch: "x64",
  };
  const probe = () => assert.fail("unexpected core launch");
  assert.equal((await checkCore(env, probe)).state, "untrusted");
  assert.equal((await checkCore({ ...env, trusted: true, localDesktop: false }, probe)).state, "unsupported");
  assert.equal((await checkCore({ ...env, trusted: true, arch: "ia32" }, probe)).state, "unsupported");
});

test("missing or altered core files produce actionable status without execution", async (t) => {
  const env = await context(t);
  const probe = () => assert.fail("unexpected core launch");
  assert.equal((await checkCore(env, probe)).state, "missing");
  const launcher = await install(env);
  await fs.writeFile(launcher, Buffer.alloc(payload.length, 1));
  assert.equal((await checkCore(env, probe)).state, "damaged");
  await fs.writeFile(launcher, payload);
  await fs.writeFile(path.join(path.dirname(launcher), "unexpected.dll"), "extra");
  assert.equal((await checkCore(env, probe)).state, "damaged");
});

test("only the manifest-pinned core launches from the selected folder", async (t) => {
  const env = await context(t);
  const launcher = await install(env);
  const observed = [];
  const status = await checkCore(env, async (...args) => {
    observed.push(args);
    return `codalume ${version}`;
  });
  assert.equal(status.state, "ready");
  assert.equal(status.version, version);
  assert.deepEqual(observed, [[path.join(await fs.realpath(path.dirname(launcher)), "codalume"), env.workspacePath]]);
  assert.equal((await checkCore(env, async () => "codalume 9.0.0")).state, "failed");
});

test("invalid manifest paths are rejected before the core is started", async (t) => {
  const env = await context(t);
  await install(env, [{ path: "../escape", size: payload.length, sha256: sha256(payload) }]);
  assert.equal((await checkCore(env, () => assert.fail("unexpected launch"))).state, "damaged");
});

test("version subprocess uses a direct executable with a spaced working directory", async (t) => {
  const env = await context(t);
  assert.equal(await runVersion(process.execPath, env.workspacePath), process.version);
});

test("the version subprocess timeout stops a stalled launcher", { skip: process.platform === "win32" }, async (t) => {
  const env = await context(t);
  const stalled = path.join(env.extensionPath, "stalled launcher");
  await fs.writeFile(stalled, "#!/bin/sh\nexec /bin/sleep 30\n", { mode: 0o700 });
  await assert.rejects(runVersion(stalled, env.workspacePath, 60), /did not finish in time/);
});
