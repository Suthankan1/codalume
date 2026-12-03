# Codalume for VS Code development

This local desktop extension scaffold provides **Codalume: Check Core Status**.
The command verifies a bundled native core for the platform and checks its
version. It requires a trusted local folder and does not download a core or
look up a global `codalume` executable. The supported candidate targets are
Linux x64 and arm64, macOS arm64, and Windows x64.

Use **Codalume: Set Up Project Tools** in a trusted workspace. A single
confirmation lists the pinned downloads needed by the detected languages.
You can approve those downloads or use offline mode with cached tools.
The progress notification can cancel a running setup. The Codalume output
shows any unavailable scopes, with a message about how to retry.
The desktop setup smoke reached ready with a verified cached Ruff, reported
partial coverage with an empty cache in offline mode, and blocked setup in
Restricted Mode without creating a managed cache.

Run **Codalume: Analyze Project** to publish findings in the Problems panel.
In a multi-root workspace Codalume uses the active file’s folder or asks you
to select one. Analysis reads files on disk and leaves source files unchanged.
Save editor changes and rerun analysis to refresh affected findings. The
notification supports cancellation. Partial results show available findings
and list unavailable checks in the Codalume output.

Open **Codalume** in the Explorer sidebar for the selected project
summary, check coverage, and findings grouped by category. Expand a
finding for its explanation, or press Enter to open the reported source
location. The Problems panel shows the full list for large reports.

Use **Codalume: Analyze Current File** for one saved file or
**Codalume: Analyze Changed Files** for Git working-tree changes. Enable
`codalume.liveAnalysis` to analyze supported files after saving them in a
trusted workspace. Live analysis is off by default and uses the same local
tools and exclusions as manual analysis. It groups rapid saves and updates
just the saved file’s diagnostics.

Save a supported Python file and run **Codalume: Preview Python
Improvement** to compare the original and proposed changes in a read-only
diff. Choose safe lint fixes, formatting, or both. On platforms with
guarded writes, use **Codalume: Apply Reviewed Change** while the diff is
active and confirm the selected file. Codalume checks that the source still
matches the review, then refreshes diagnostics after a confirmed write.

To opt in to Python format-on-save, select **Codalume** as the language’s
Default Formatter and enable **Editor: Format On Save** for Python.

```json
"[python]": {
  "editor.defaultFormatter": "codalume.codalume",
  "editor.formatOnSave": true
}
```

The native whole-document provider formats the current buffer using cached
Ruff. VS Code owns saving the result. Another selected formatter keeps
control of its language. Use a supported, trusted local workspace and an
existing Python source file. Unsaved edits in that file can be formatted.

See [VS Code preview candidates](../../docs/vscode-candidate.md) for
platform packages and installation verification.

Build and test the TypeScript extension using Node.js 22 or newer.

```sh
cd editors/vscode
npm ci --ignore-scripts
npm test
```

After editing the CLI explanation rules, run
`uv run --locked python -m scripts.export_vscode_explanations` from the
repository root to refresh the bundled catalog.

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
