const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const vscode = require("vscode");

exports.run = async () => {
  const trusted = process.env.CODALUME_VSIX_TRUSTED === "true";
  const ext = vscode.extensions.getExtension("codalume.codalume");
  assert.ok(ext, "installed Codalume extension was not found");
  assert.equal(ext.packageJSON.version, process.env.CODALUME_VSIX_VERSION);
  assert.equal(vscode.workspace.isTrusted, trusted);
  await ext.activate();
  const [folder] = vscode.workspace.workspaceFolders;
  const file = vscode.Uri.joinPath(folder.uri, "example source.py");
  const original = await fs.readFile(file.fsPath, "utf8");
  const path = process.env.PATH;
  process.env.PATH = "";
  try {
    const status = await vscode.commands.executeCommand("codalume.status");
    assert.equal(status.state, trusted ? "ready" : "untrusted", status.message);
    const analysis = await vscode.commands.executeCommand("codalume.analyze");
    assert.equal(analysis.state, trusted ? "partial" : "untrusted");
    if (trusted) {
      assert.equal(analysis.coverage.find(({ id }) => id === "python:check")?.state, "missing");
      assert.ok(vscode.languages.getDiagnostics(file).some(({ source, code }) => source === "Codalume" && code === "PY001"));
    } else {
      assert.equal(vscode.languages.getDiagnostics(file).filter(({ source }) => source === "Codalume").length, 0);
    }
    assert.equal(await fs.readFile(file.fsPath, "utf8"), original);
    await fs.writeFile(process.env.CODALUME_VSIX_EVIDENCE, JSON.stringify({
      vscode: vscode.version, extension: ext.packageJSON.version, platform: process.platform,
      arch: process.arch, trusted, core: status.state, analysis: analysis.state,
    }));
  } finally {
    if (path === undefined) delete process.env.PATH;
    else process.env.PATH = path;
  }
};
