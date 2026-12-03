const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { downloadAndUnzipVSCode, runVSCodeCommand } = require("@vscode/test-electron");

async function smoke(candidate, baseline, output) {
  const version = "1.149.0";
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "codalume-vsix-smoke-"));
  try {
    const cachePath = path.join(root, "editor");
    const binary = await downloadAndUnzipVSCode({ version, cachePath });
    const extensions = path.join(root, "extensions");
    const fixture = path.join(root, "fixture extension");
    const workspace = path.join(root, "workspace source");
    const home = path.join(root, "home");
    await Promise.all([fixture, workspace, home].map(dir => fs.mkdir(dir, { recursive: true })));
    await fs.copyFile(path.join(__dirname, "vsix-host.cjs"), path.join(fixture, "index.cjs"));
    await fs.writeFile(path.join(fixture, "package.json"), JSON.stringify({
      name: "codalume-vsix-fixture", publisher: "codalume-fixture", version: "0.0.1",
      engines: { vscode: "^1.96.0" }, capabilities: { untrustedWorkspaces: { supported: true } },
    }));
    const source = path.join(workspace, "example source.py");
    await fs.writeFile(source, `def long_function():\n${"    value = 1\n".repeat(80)}    return value\n`);
    async function profile(name) {
      const directory = path.join(root, name);
      await fs.mkdir(path.join(directory, "User"), { recursive: true });
      await fs.writeFile(path.join(directory, "User", "settings.json"), JSON.stringify({
        "security.workspace.trust.enabled": true, "security.workspace.trust.startupPrompt": "never",
        "telemetry.telemetryLevel": "off", "update.mode": "none", "extensions.autoUpdate": false,
        "chat.disableAIFeatures": true,
      }));
      return directory;
    }
    const cliProfile = await profile("installer");
    const env = { ...process.env, HOME: home, USERPROFILE: home, LOCALAPPDATA: path.join(home, "AppData", "Local"), XDG_CACHE_HOME: path.join(home, "cache") };
    const cli = (...args) => runVSCodeCommand([...args, "--user-data-dir", cliProfile, "--extensions-dir", extensions], {
      version, cachePath, spawn: { env },
    });
    const verifyInstalled = async (expected) => {
      const { stdout } = await cli("--list-extensions", "--show-versions");
      const rows = stdout.trim().split(/\r?\n/);
      if (expected) assert.ok(rows.includes(`codalume.codalume@${expected}`), stdout);
      else assert.ok(!rows.some((entry) => entry.startsWith("codalume.codalume@")), stdout);
    };
    const extensionVersion = path.basename(candidate).split("-")[1];
    assert.match(extensionVersion, /^\d+\.\d+\.\d+$/);
    console.log("Check clean VSIX install and candidate upgrade.");
    await cli("--install-extension", baseline);
    await verifyInstalled("0.0.9");
    await cli("--install-extension", candidate, "--force");
    await verifyInstalled(extensionVersion);
    const evidence = [];
    for (const trusted of [false, true]) {
      const profilePath = await profile(trusted ? "trusted" : "restricted");
      const resultPath = path.join(root, `${trusted}.json`);
      const args = [workspace, "--extensions-dir", extensions, "--user-data-dir", profilePath,
        "--disable-telemetry", "--skip-welcome", "--skip-release-notes", "--password-store=basic",
        "--no-sandbox", "--disable-gpu-sandbox", `--extensionDevelopmentPath=${fixture}`,
        `--extensionTestsPath=${path.join(fixture, "index.cjs")}`];
      if (process.platform === "darwin") args.push("--use-mock-keychain");
      if (trusted) args.push("--disable-workspace-trust");
      console.log(`Check ${trusted ? "trusted analysis" : "Restricted Mode"} in installed VS Code.`);
      // vscode-test's runTests always disables Workspace Trust.
      execFileSync(binary, args, { stdio: "inherit", timeout: 120_000,
        env: { ...env, CODALUME_VSIX_EVIDENCE: resultPath, CODALUME_VSIX_VERSION: extensionVersion,
          CODALUME_VSIX_TRUSTED: String(trusted) } });
      evidence.push(JSON.parse(await fs.readFile(resultPath, "utf8")));
    }
    console.log("Check extension uninstall.");
    await cli("--uninstall-extension", "codalume.codalume");
    await verifyInstalled(undefined);
    await fs.writeFile(output, JSON.stringify({ install: true, upgrade: true, uninstall: true, evidence }, null, 2) + "\n");
  } finally {
    await fs.rm(root, { recursive: true, force: true, maxRetries: 6, retryDelay: 500 });
  }
}

const [, , candidate, baseline, output] = process.argv;
assert.ok(candidate && baseline && output, "supply candidate, baseline, and evidence paths");
smoke(path.resolve(candidate), path.resolve(baseline), path.resolve(output)).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
