# VS Code preview candidates

Run the **Standalone candidate** workflow with `editor=true` on the approved
revision. Each native job builds the standalone core, verifies its archive
and checksum, and packages that core into a platform-specific VSIX. The
candidate workflow retains the inspected VSIX, SHA-256 sidecar, and installed
editor smoke results as Actions artifacts.

| Desktop host | VSIX target |
| --- | --- |
| Linux x64 | `linux-x64` |
| Linux arm64 | `linux-arm64` |
| macOS arm64 | `darwin-arm64` |
| Windows x64 | `win32-x64` |

From the checked-out source revision, build a candidate for the current host
from an already verified native archive and its adjacent `.sha256` file.

```sh
npm --prefix editors/vscode ci --ignore-scripts
uv run --locked python -m scripts.build_vscode_candidate \
  /path/to/native-candidate.zip --source-revision APPROVED_COMMIT --out-dir dist/vsix
```

The packager stages only the extension manifest, compiled JavaScript, README,
license and the checked native core with its notices. It inspects ZIP member
names, platform and extension identity, and hashes the expected content
against the staging directory. Development dependencies and tests remain
outside the VSIX. This uses the official platform-target option. [VS Code packaging documentation](https://code.visualstudio.com/api/working-with-extensions/publishing-extension#platform-specific-extensions)

To use a candidate, verify its SHA-256 sidecar and choose **Extensions: Install
from VSIX** in VS Code. Open a trusted local folder and run **Codalume: Set Up
Project Tools** if the detected checks require cached tools. **Codalume: Analyze
Project** reports available findings and partial coverage before tools have
been prepared. VS Code manages installation and removal of the extension.

The workflow verifies fresh installation, upgrade from a synthetic older
version, Restricted Mode, read-only analysis on an empty tool PATH, and
uninstall in disposable profiles. The Python fixture checks built-in
readability before tool setup and expects partial coverage. Marketplace
publication requires maintainer approval and approved platform signatures.
Compatibility is scoped to the listed desktop VS Code targets. Remote and
browser workspaces, Cursor, and other VS Code derivatives are outside the
verified scope.
