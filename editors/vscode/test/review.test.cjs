const assert = require("node:assert/strict");
const test = require("node:test");
const { applied, parsePreview } = require("../out/improvement.js");

const data = {
  schema_version: 1, operation: "fix", guarded_writes: true, state: "preview",
  path: "a é.py", token: "a".repeat(64), before: Buffer.from("import os\r\n").toString("base64"), after: "",
};
const result = (data, code = 1) => ({ stdout: JSON.stringify(data), stderr: "", code });

test("preserve exact bytes in both UTF-8 snapshots and honor write availability", () => {
  const preview = parsePreview(result(data), "fix", data.path);
  assert.deepEqual(preview, { state: "preview", writable: true, token: data.token, before: "import os\r\n", after: "" });
  assert.equal(parsePreview(result({ ...data, guarded_writes: false }), "fix", data.path).writable, false);
  assert.deepEqual(parsePreview(result({ ...data, state: "clean" }, 0), "fix", data.path), { state: "clean" });
});

test("reject malformed bytes and ambiguous or mismatched preview and apply responses", () => {
  for (const bad of [{ path: "elsewhere.py" }, { operation: "format" }, { token: "different" },
    { before: "..../" }, { before: "/w==" }, { before: "AA==" }]) {
    assert.throws(() => parsePreview(result({ ...data, ...bad }), "fix", data.path));
  }
  assert.equal(applied(result({ ...data, state: "applied" }, 0), "fix", data.path), true);
  assert.equal(applied(result({ ...data, state: "applied" }, 2), "fix", data.path), false);
  assert.equal(applied(result({ ...data, state: "applied", path: "other.py" }, 0), "fix", data.path), false);
});

test("guard the diff and apply commands across dirty buffers, cancellation, stale writes and success", async () => {
  const Module = require("node:module");
  const commands = new Map();
  const openEvents = [];
  const calls = [];
  const messages = [];
  const uri = (value) => ({ scheme: "file", path: value, fsPath: value, toString: () => value });
  const source = uri("/fixture/a é.py");
  const folder = { uri: uri("/fixture") };
  const document = { uri: source, isDirty: true };
  const disposable = () => ({ dispose() {} });
  let decide;
  let provider;
  let onEdit;
  let coreReply = result(data);
  class TextDiff {
    constructor(original, modified) { Object.assign(this, { original, modified }); }
  }
  const activeTabGroup = { activeTab: undefined };
  const mocked = {
    Uri: { from: ({ authority, path }) => uri(`${authority}${path}`) },
    TabInputTextDiff: TextDiff,
    Disposable: class { constructor(dispose) { this.dispose = dispose; } },
    ProgressLocation: { Notification: 1 },
    commands: {
      registerCommand(name, run) { commands.set(name, run); return disposable(); },
      async executeCommand(name, ...args) {
        openEvents.push(name);
        if (name === "vscode.diff") activeTabGroup.activeTab = { input: new TextDiff(...args) };
      },
    },
    window: {
      activeTextEditor: { document },
      tabGroups: { activeTabGroup, onDidChangeTabs: disposable, onDidChangeTabGroups: disposable },
      async showQuickPick(operations) { return operations[0]; },
      async showInformationMessage(message) { messages.push(message); },
      async showWarningMessage(message, options) { messages.push(message); return options?.modal ? decide() : undefined; },
      async showTextDocument() {},
      async withProgress(_options, run) { return await run({}, { isCancellationRequested: false, onCancellationRequested: disposable }); },
    },
    workspace: {
      isTrusted: true,
      textDocuments: [document],
      getWorkspaceFolder: () => folder,
      registerTextDocumentContentProvider(_scheme, object) { provider = object; return disposable(); },
      onDidChangeTextDocument(callback) { onEdit = callback; return disposable(); },
      onDidChangeWorkspaceFolders: disposable,
    },
  };
  const patchedProcess = {
    CoreCancelled: class extends Error {},
    async invokeCore(_core, args) { calls.push(args); return coreReply; },
  };
  const patchedCore = { async resolveCore() { return { state: "ready", executable: "/fixture/bin/codalume" }; } };
  const load = Module._load;
  let registerReview;
  try {
    Module._load = function (name, ...args) {
      if (name === "vscode") return mocked;
      if (name === "./core") return patchedCore;
      if (name === "./process") return patchedProcess;
      return load.call(this, name, ...args);
    };
    ({ registerReview } = require("../out/review.js"));
  } finally {
    Module._load = load;
  }
  registerReview({ subscriptions: [] }, () => ({}));
  const preview = commands.get("codalume.previewImprovement");
  const apply = commands.get("codalume.applyImprovement");
  assert.equal((await preview()).state, "unavailable");
  assert.equal(calls.length, 0);
  document.isDirty = false;
  assert.equal((await preview()).state, "preview");
  const { original, modified } = activeTabGroup.activeTab.input;
  assert.equal(provider.provideTextDocumentContent(original), "import os\r\n");
  assert.equal(provider.provideTextDocumentContent(modified), "");
  decide = () => undefined;
  assert.equal((await apply()).state, "cancelled");
  assert.equal(calls.length, 1);
  decide = () => { document.isDirty = true; onEdit({ document, contentChanges: [1] }); return "Apply Change"; };
  assert.equal((await apply()).state, "unavailable");
  assert.equal(calls.length, 1);
  document.isDirty = false;
  await preview();
  decide = () => "Apply Change";
  coreReply = { code: 2, stdout: "", stderr: "The preview changed." };
  assert.equal((await apply()).state, "failed");
  assert.ok(!openEvents.includes("codalume.analyze"));
  coreReply = result(data);
  await preview();
  coreReply = result({ ...data, state: "applied" }, 0);
  assert.equal((await apply()).state, "applied");
  assert.deepEqual(calls.at(-1), ["improve", `--file=${data.path}`, "--operation=fix", "--format=json-v1", `--apply=${data.token}`]);
  assert.ok(openEvents.includes("codalume.analyze"));
  coreReply = result({ ...data, guarded_writes: false });
  assert.equal((await preview()).writable, false);
  decide = () => assert.fail("unsupported apply showed a confirmation");
  assert.equal((await apply()).state, "unavailable");
  assert.ok(messages.some((message) => message.includes("Guarded writes are unavailable")));
});
