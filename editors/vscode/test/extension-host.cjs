const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const vscode = require("vscode");

async function analyzeProjects() {
  const [first, second] = vscode.workspace.workspaceFolders;
  const firstFile = vscode.Uri.joinPath(first.uri, "é 🚀 example.py");
  const secondFile = vscode.Uri.joinPath(second.uri, "second example.py");
  const original = await Promise.all([firstFile, secondFile].map((uri) => fs.readFile(uri.fsPath, "utf8")));
  const findingsFor = (uri) => vscode.languages.getDiagnostics(uri).filter(({ source }) => source === "Codalume");
  const findUndefined = (uri) => findingsFor(uri).find(({ code }) => code === "F821");
  const document = await vscode.workspace.openTextDocument(firstFile);
  await vscode.window.showTextDocument(document);
  const complete = await vscode.commands.executeCommand("codalume.analyze");
  assert.equal(complete.state, "completed");
  const finding = findUndefined(firstFile);
  assert.ok(finding);
  assert.equal(finding.severity, vscode.DiagnosticSeverity.Error);
  assert.deepEqual([finding.range.start.line, finding.range.start.character, finding.range.end.character], [1, 16, 23]);
  await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(secondFile));
  const partial = await vscode.commands.executeCommand("codalume.analyze");
  assert.equal(partial.state, "partial");
  assert.equal(partial.coverage.find(({ id }) => id === "terraform:check").state, "missing");
  assert.ok(findUndefined(secondFile));
  assert.ok(findUndefined(firstFile));
  const editor = await vscode.window.showTextDocument(document);
  assert.ok(await editor.edit((edit) => edit.insert(new vscode.Position(0, 0), "# unsaved\n")));
  assert.equal(findingsFor(firstFile).length, 0);
  const dirty = await vscode.commands.executeCommand("codalume.analyze");
  assert.equal(dirty.state, "completed");
  assert.ok(dirty.omitted > 0);
  assert.equal(findingsFor(firstFile).length, 0);
  assert.ok(findUndefined(secondFile));
  assert.deepEqual(await Promise.all([firstFile, secondFile].map((uri) => fs.readFile(uri.fsPath, "utf8"))), original);
  return { complete: complete.state, partial: partial.state, omitted: dirty.omitted, range: [1, 16, 23] };
}

async function run() {
  const expected = process.env.CODALUME_VSCODE_TEST_STATE || "ready";
  assert.equal(vscode.workspace.isTrusted, expected !== "untrusted");
  assert.equal(vscode.env.remoteName, undefined);
  const extension = vscode.extensions.getExtension("codalume.codalume");
  assert.ok(extension);
  await extension.activate();
  const priorPath = process.env.PATH;
  process.env.PATH = "";
  try {
    if (process.env.CODALUME_VSCODE_TEST_ANALYSIS && expected !== "untrusted") {
      const first = vscode.workspace.workspaceFolders[0];
      const path = vscode.Uri.joinPath(first.uri, "é 🚀 example.py");
      await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(path));
    }
    const status = await vscode.commands.executeCommand("codalume.status");
    const expectedSetup = process.env.CODALUME_VSCODE_TEST_SETUP;
    const setup = expectedSetup && await vscode.commands.executeCommand("codalume.setup", "offline");
    const analysis = process.env.CODALUME_VSCODE_TEST_ANALYSIS && (
      expected === "untrusted" ? await vscode.commands.executeCommand("codalume.analyze") : await analyzeProjects()
    );
    if (expected === "untrusted" && analysis) assert.equal(analysis.state, "untrusted");
    if (process.env.CODALUME_VSCODE_TEST_EVIDENCE) {
      await fs.writeFile(process.env.CODALUME_VSCODE_TEST_EVIDENCE, JSON.stringify({
        editorVersion: vscode.version, status, setup, analysis,
      }));
    }
    assert.equal(status.state, expected, status.message);
    if (expectedSetup) assert.equal(setup.state, expectedSetup);
    if (expected === "ready") assert.match(status.version, /^\d+\.\d+\.\d+/);
  } finally {
    if (priorPath === undefined) delete process.env.PATH;
    else process.env.PATH = priorPath;
  }
}

exports.run = async function () {
  try {
    await run();
  } catch (error) {
    if (process.env.CODALUME_VSCODE_TEST_EVIDENCE) {
      await fs.writeFile(process.env.CODALUME_VSCODE_TEST_EVIDENCE, JSON.stringify({ error: error.stack }));
    }
    throw error;
  }
};
