const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const vscode = require("vscode");

exports.run = async function () {
  const expected = process.env.CODALUME_VSCODE_TEST_STATE || "ready";
  assert.equal(vscode.workspace.isTrusted, expected !== "untrusted");
  assert.equal(vscode.env.remoteName, undefined);
  const extension = vscode.extensions.getExtension("codalume.codalume");
  assert.ok(extension);
  await extension.activate();
  const priorPath = process.env.PATH;
  process.env.PATH = "";
  try {
    const status = await vscode.commands.executeCommand("codalume.status");
    const expectedSetup = process.env.CODALUME_VSCODE_TEST_SETUP;
    const setup = expectedSetup && await vscode.commands.executeCommand("codalume.setup", "offline");
    if (process.env.CODALUME_VSCODE_TEST_EVIDENCE) {
      await fs.writeFile(process.env.CODALUME_VSCODE_TEST_EVIDENCE, JSON.stringify({
        editorVersion: vscode.version, status, setup,
      }));
    }
    assert.equal(status.state, expected, status.message);
    if (expectedSetup) assert.equal(setup.state, expectedSetup);
    if (expected === "ready") assert.match(status.version, /^\d+\.\d+\.\d+/);
  } finally {
    if (priorPath === undefined) delete process.env.PATH;
    else process.env.PATH = priorPath;
  }
};
