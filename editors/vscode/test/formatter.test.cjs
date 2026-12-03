const assert = require("node:assert/strict");
const Module = require("node:module");
const test = require("node:test");
const { invokeCore } = require("../out/process.js");

test("core process reads the supplied UTF-8 buffer without a shell", async () => {
  const input = Buffer.from("draft= 'é'\n", "utf8");
  const result = await invokeCore(process.execPath, ["-e", "process.stdin.pipe(process.stdout)"], process.cwd(), {
    timeoutMs: 5000, maxBytes: 4096, input,
  });
  assert.equal(result.code, 0);
  assert.equal(result.stdout, input.toString("utf8"));
});

test("native provider respects the selected language formatter and drops stale or cancelled work", async () => {
  let provider;
  let selected;
  let runCore;
  let coreCalls = 0;
  let configurationScope;
  let scopedToken;
  const warnings = [];
  const document = {
    languageId: "python", version: 1, isClosed: false, isDirty: true,
    uri: { fsPath: "/fixture/file.py", toString: () => "file:///fixture/file.py" },
    getText: () => "draft=1\n", positionAt: (offset) => offset,
  };
  const dispose = () => ({ dispose() {} });
  const folder = { uri: { fsPath: "/fixture", toString: () => "file:///fixture" } };
  const vs = {
    Disposable: class { constructor(dispose) { this.dispose = dispose; } },
    Range: class { constructor(start, end) { Object.assign(this, { start, end }); } },
    TextEdit: { replace: (range, newText) => ({ range, newText }) },
    languages: { registerDocumentFormattingEditProvider(selector, object) {
      assert.deepEqual(selector, { language: "python", scheme: "file" });
      provider = object;
      return dispose();
    } },
    workspace: {
      isTrusted: true, getWorkspaceFolder: () => folder,
      getConfiguration(name, scope) {
        assert.equal(name, "editor");
        configurationScope = scope;
        return { get: () => selected };
      },
    },
    window: { showWarningMessage: (message) => { warnings.push(message); } },
  };
  class CoreCancelled extends Error {}
  const process = { CoreCancelled, invokeCore: (...args) => runCore(...args) };
  const core = { async resolveCore() { coreCalls++; return { state: "ready", executable: "/verified/core" }; } };
  const load = Module._load;
  let registerFormatter;
  try {
    Module._load = function (name, ...args) {
      if (name === "vscode") return vs;
      if (name === "./core") return core;
      if (name === "./process") return process;
      return load.call(this, name, ...args);
    };
    ({ registerFormatter } = require("../out/formatter.js"));
  } finally { Module._load = load; }
  registerFormatter({ subscriptions: [] }, { appendLine() {} }, () => ({ localDesktop: true }));
  const token = { isCancellationRequested: false, onCancellationRequested(callback) { scopedToken = callback; return dispose(); } };
  const provide = () => provider.provideDocumentFormattingEdits(document, {}, token);
  assert.deepEqual(await provide(), []);
  selected = "someone.else";
  assert.deepEqual(await provide(), []);
  assert.equal(coreCalls, 0);
  selected = "codalume.codalume";
  runCore = async (executable, args, root, options) => {
    assert.equal(executable, "/verified/core");
    assert.deepEqual(args, ["format-buffer", "--file=file.py"]);
    assert.equal(root, "/fixture");
    assert.equal(options.input.toString(), "draft=1\n");
    return { code: 0, stdout: "draft = 1\n" };
  };
  const [edit] = await provide();
  assert.equal(edit.range.end, 8);
  assert.equal(edit.newText, "draft = 1\n");
  assert.equal(configurationScope.languageId, "python");
  assert.equal(configurationScope.uri, document.uri);
  runCore = async () => { document.version++; return { code: 0, stdout: "stale" }; };
  assert.deepEqual(await provide(), []);
  runCore = async (_core, _args, _root, { signal }) => {
    scopedToken();
    assert.equal(signal.aborted, true);
    return { code: 0, stdout: "cancelled" };
  };
  assert.deepEqual(await provide(), []);
  vs.workspace.isTrusted = false;
  assert.deepEqual(await provide(), []);
  assert.match(warnings.at(-1), /trusted local workspace/);
});
