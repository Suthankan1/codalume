# Codalume for VS Code development

This local desktop extension scaffold provides **Codalume: Check Core Status**.
The command verifies a bundled native core for the platform and checks its
version. It requires a trusted local folder and does not download a core or
look up a global `codalume` executable. The supported candidate targets are
Linux x64 and arm64, macOS arm64, and Windows x64.

Build and test the TypeScript extension using Node.js 22 or newer.

```sh
cd editors/vscode
npm ci --ignore-scripts
npm test
```

From the repository root, stage the verified native ZIP and SHA-256 sidecar
from a [standalone candidate](../../docs/standalone-candidate.md). Supply the
full approved source revision from its workflow run. The staging command
verifies the archive before preparing the package-local core and its pin.

```sh
uv run --locked python -m scripts.stage_vscode_core \
  /path/to/codalume-candidate.zip --source-revision APPROVED_COMMIT
```

Launch a trusted disposable project with VS Code's extension development
mode, then run the status command from the Command Palette. For a local
extension host smoke, pass `--extensionTestsPath` with the absolute path to
`test/extension-host.cjs`. The smoke checks the real command after clearing
the extension host's PATH. Building and staging the extension requires the
development tools. A packaged extension with its verified core does not.

The macOS arm64 desktop smoke exercised VS Code 1.149.0 with a native core
from the verified standalone workflow, an empty PATH, and a project path
containing spaces. Separate disposable profiles confirmed ready status in
a trusted folder and blocked startup in Restricted Mode.
