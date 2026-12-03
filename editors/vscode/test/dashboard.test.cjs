const assert = require("node:assert/strict");
const Module = require("node:module");
const test = require("node:test");
const { dashboardSummary, describeFinding } = require("../out/dashboard-state.js");

const analyzed = { id: "python:check", state: "analyzed", message: "Analysis completed." };
const missing = { id: "terraform:check", state: "missing", message: "Install Terraform." };

test("distinguish empty, running, partial, stale, cancelled and failed results", () => {
  assert.equal(dashboardSummary(undefined, 0), "Run your first analysis");
  assert.equal(dashboardSummary({ state: "running" }, 0), "Analyzing project");
  assert.equal(dashboardSummary({ state: "completed", coverage: [] }, 0), "No supported source files found");
  assert.equal(dashboardSummary({ state: "partial", coverage: [analyzed, missing] }, 0), "Partial · 0 findings");
  assert.match(dashboardSummary({ state: "completed", coverage: [analyzed], published: 1 }, 0), /Stale.*shown/);
  assert.match(dashboardSummary({ state: "partial", coverage: [analyzed, missing], omitted: 1 }, 1), /Partial.*shown/);
  assert.equal(dashboardSummary({ state: "cancelled" }, 0), "Analysis cancelled");
  assert.equal(dashboardSummary({ state: "failed" }, 0), "Analysis unavailable");
});

test("explain known findings and conservatively describe unknown rules", () => {
  assert.match(describeFinding("F401", "lib/__init__.py").fix, /public API/);
  assert.equal(describeFinding("GO001", "main.go").category, "Formatting");
  assert.equal(describeFinding("PY001", "example.py").category, "Readability");
  assert.match(describeFinding("F821", "example.py").reason, /NameError/);
  assert.match(describeFinding("constructor", "example.py").fix, /unknown/);
});

test("native rows expose actions, screen-reader labels, coverage counts and source ranges", () => {
  const folder = { name: "fixture", uri: new URL("file:///project/") };
  const source = new URL("file:///project/example.py");
  const range = { start: { line: 2, character: 5 }, end: { line: 2, character: 9 } };
  const fixture = [{ source: "Codalume", code: "F821", message: "Undefined name", range, severity: 0 }];
  const disposable = () => ({ dispose() {} });
  let provider;
  const mocked = {
    EventEmitter: class { fire() {} },
    TreeItem: class { constructor(label, collapsibleState) { Object.assign(this, { label, collapsibleState }); } },
    ThemeIcon: class { constructor(id) { this.id = id; } },
    TreeItemCollapsibleState: { None: 0, Collapsed: 1 },
    DiagnosticSeverity: { Error: 0, 0: "Error" },
    window: {
      createTreeView(id, options) { assert.equal(id, "codalume.project"); provider = options.treeDataProvider; return disposable(); },
      onDidChangeActiveTextEditor: disposable,
    },
    languages: { onDidChangeDiagnostics: disposable },
    workspace: {
      isTrusted: true, getWorkspaceFolder: () => folder, asRelativePath: () => "example.py",
      onDidGrantWorkspaceTrust: disposable, onDidChangeWorkspaceFolders: disposable,
    },
  };
  const load = Module._load;
  let registerDashboard;
  try {
    Module._load = function (name, ...args) { return name === "vscode" ? mocked : load.call(this, name, ...args); };
    ({ registerDashboard } = require("../out/dashboard.js"));
  } finally {
    Module._load = load;
  }
  const diagnostics = { forEach: (callback) => callback(source, fixture) };
  const show = registerDashboard({ subscriptions: [] }, diagnostics, () => folder);
  show(folder, { state: "partial", coverage: [analyzed, missing], published: 1 });
  const [, summary, action, coverage, lint] = provider.getChildren();
  assert.match(summary.label, /Partial · 1 finding/);
  assert.equal(provider.getTreeItem(action).command.command, "codalume.analyze");
  assert.equal(coverage.label, "1 of 2 checks analyzed");
  const missingItem = provider.getTreeItem(provider.getChildren(coverage)[1]);
  assert.match(missingItem.accessibilityInformation.label, /terraform check. missing/);
  assert.equal(missingItem.tooltip, "Install Terraform.");
  const problem = provider.getChildren(lint)[0];
  const item = provider.getTreeItem(problem);
  assert.deepEqual(item.command, { title: "Open source location", command: "vscode.open", arguments: [source, { selection: range }] });
  assert.match(item.accessibilityInformation.label, /Undefined name. F821 · example.py, line 3. Open source location/);
  assert.match(provider.getChildren(problem)[1].label, /NameError/);
  mocked.workspace.isTrusted = false;
  assert.match(provider.getChildren()[0].label, /^Trust/);
});
