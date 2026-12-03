const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");
const { parseAnalysis, resolveFindingPath } = require("../out/analysis.js");

const finding = {
  path: "dossier/é 🚀.py", line: 2, column: 17, end_line: 2, end_column: 24,
  code: "F821", message: "Undefined name `missing`", severity: "error",
};
const analyzed = { id: "python:check", state: "analyzed", message: "Analysis completed." };
const missing = { id: "terraform:check", state: "missing", reason: "tool-missing", message: "Install Terraform." };

function response(outcome, coverage, findings, code) {
  return { code, stderr: "", stdout: JSON.stringify({
    schema_version: 1, operation: "analyze", request_id: "test-1", sequence: 0, event: "result",
    result: { outcome, coverage, ...(findings === undefined ? {} : {
      diagnostics: { schema_version: 2, column_encoding: "utf-16", diagnostics: findings },
    }) },
  }) };
}

test("read UTF-16 diagnostics and keep partial coverage separate from clean results", () => {
  const result = parseAnalysis(response("completed", [analyzed], [finding], 1));
  assert.deepEqual(result.findings, [{
    path: finding.path, line: 2, column: 17, endLine: 2, endColumn: 24,
    code: "F821", message: finding.message, severity: "error",
  }]);
  assert.equal(parseAnalysis(response("partial", [analyzed, missing], [], 2)).outcome, "partial");
  assert.equal(parseAnalysis(response("completed", [analyzed], [], 0)).outcome, "completed");
  const info = { ...finding, severity: "info" };
  assert.equal(parseAnalysis(response("completed", [analyzed], [info], 1)).findings[0].severity, "info");
});

test("discard malformed, inconsistent and unusable terminal reports", () => {
  assert.throws(() => parseAnalysis({ code: 2, stdout: "not JSON", stderr: "" }), SyntaxError);
  const invalidReports = [
    response("partial", [missing], [], 2),
    response("completed", [analyzed, analyzed], [], 0),
    response("completed", [analyzed], [finding], 0),
    response("completed", [analyzed], [{ ...finding, end_column: 16 }], 1),
    response("completed", [analyzed], [{ ...finding, column: 0 }], 1),
    response("failed", [], [finding], 2),
    response("cancelled", [], [finding], 2),
  ];
  for (const result of invalidReports) assert.throws(() => parseAnalysis(result), /invalid analysis report/);
  for (const outcome of ["cancelled", "blocked", "failed"]) {
    const result = parseAnalysis(response(outcome, [missing], undefined, 2));
    assert.equal(result.outcome, outcome);
    assert.deepEqual(result.findings, []);
  }
});

test("resolve Unicode and space filenames only within the selected file tree", async (t) => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "codalume-editor-"));
  t.after(() => fs.rm(root, { force: true, recursive: true }));
  const workspace = path.join(root, "workspace");
  const outside = path.join(root, "other root");
  await fs.mkdir(workspace);
  await fs.mkdir(outside);
  const file = "é 🚀.py";
  await fs.writeFile(path.join(workspace, file), "pass\n");
  await fs.writeFile(path.join(outside, "private.py"), "pass\n");
  await fs.symlink(outside, path.join(workspace, "outside"), "junction");
  const canonical = await fs.realpath(workspace);
  assert.equal(await resolveFindingPath(workspace, canonical, file), path.join(workspace, file));
  for (const bad of ["../other root/private.py", "outside/private.py", "/absolute.py", "C:/private.py", "outside", "missing.py"]) {
    assert.equal(await resolveFindingPath(workspace, canonical, bad), undefined, bad);
  }
});
