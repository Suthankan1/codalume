# Changelog

## 0.1.0a3 · 2026-12-03

First public alpha, distributed through GitHub Releases as `v0.1.0-alpha.3`.

- Add opt-in UTF-16 diagnostic columns through `--format json-v2`.
- Add a read-only `codalume audit` command for explicit mixed-language checks.
- Add a versioned JSON tool inventory with `codalume doctor --format json`.
- Add `codalume doctor` to report local tool availability and guarded write support.
- Include Git discovery availability in the doctor inventory.
- Reduce snapshot memory retained by external formatting checks.
- Add opt-in Go parameter-count readability with a local helper.
- Add opt-in Go function-span readability with the local helper.
- Add opt-in Go control-flow nesting readability with the local helper.
- Add opt-in cognitive-complexity readability for JavaScript and TypeScript.
- Extend isolated Biome lint to TypeScript and TSX.
- Add opt-in isolated JavaScript lint with Biome 2.6.9.
- Add C# formatting diagnostics through `check --language csharp`.
- Add Terraform formatting diagnostics through `check --language terraform`.
- Add TypeScript formatting diagnostics through `check --language typescript`.
- Add JavaScript formatting diagnostics through `check --language javascript`.
- Add Java formatting diagnostics through `check --language java`.
- Reject `check --isolated` for languages that lack an isolated check mode.

## 0.1.0a2

Second alpha candidate for local CLI testing.

- Run read-only Python lint checks with up to four concurrent Ruff processes.
- Require external temporary storage for isolated Biome configuration.
- Terminate the native tool process group when interrupting a running tool on macOS or Linux.
- Add Go formatting diagnostics through `check --language go`, with text, JSON, and GitHub output.
- Add optional Python `PY003` findings for function parameter counts above a configured threshold.
- Bound lint and readability report collection. Oversized reports return status 2 before emitting findings.
- Bound the number of discovered source files and the directory entries visited outside Git working trees.

## 0.1.0a1

First alpha candidate for local CLI testing.

### Capabilities

- Discover supported files in Git working trees and ordinary directories. Git scopes include tracked and unignored untracked files. Discovery skips linked sources and common generated directories.
- Run Python lint and safe fixes with Ruff, and report Python function span and control-flow nesting. Lint and readability findings can be reported as text, versioned JSON, or GitHub Actions annotations.
- Format Python, Go, Java, JavaScript, TypeScript, Terraform, and C# with local tools. Preview a unified diff or request an explicit guarded write on Linux or macOS.
- Use built-in formatter settings with `--isolated` for Ruff and Biome. The default uses native project settings. Git discovery still applies.

### Limits

- Python 3.11 or later. The GitHub quality matrix runs on Linux, macOS, and Windows. Native formatter integration coverage depends on the tools installed on the runner.
- The CLI uses exit status 0 for clean checks or successful writes, 1 for findings or proposed changes, and 2 for operational errors.
- Each analyzed source is limited to 8 MiB. A format or fix run can retain up to 128 MiB of original and replacement source bytes across changed files.
- Each tool invocation has a 30-second deadline and output limits of 32 MiB on stdout and 1 MiB on stderr. Native tools run with the current user's permissions.
- Guarded writes replace files individually. Keep the working tree stable during a write, and keep a source-control checkpoint before applying changes.

See the [README](README.md) for usage and [development documentation](CONTRIBUTING.md) for verification commands.
