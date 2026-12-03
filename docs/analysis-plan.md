# Planning analysis in development builds

```sh
codalume analyze .
codalume analyze . --explain
codalume analyze . --changed
codalume analyze . --file src/example.py
codalume analyze . --format json-v1
codalume analyze --plan .
codalume analyze --plan . --language python --language typescript
codalume analyze --plan . --policy --format json-v1
```

The default plan selects one native tool check for each supported language with files
in the selected workspace, using the same default modes as the explicit
[audit policy](repository-policy.md). Python lint and JavaScript-family
formatting start in isolated mode. Go, Java, Terraform and C# select the
existing formatting checks. The default plan also includes Python
readability using the built-in AST analyzer. A scoped policy selected with `--policy` takes
precedence and can request an additional isolated JavaScript-family lint
check. Explicit language selections apply to the default plan.

`--changed` selects staged, unstaged, and untracked sources in a Git
working tree. A rename selects its destination if it is supported. Deleted,
ignored untracked, and excluded files are skipped. Git filters that run
external commands are disabled during detection, so paths using those
filters can be reported conservatively. Outside Git, use `--file` or
explicitly analyze the whole directory.

`--file` selects one supported file inside the workspace. Relative file
paths start at the workspace directory. Both options preserve
workspace-relative diagnostic locations and apply to `--plan` as well.

A plan checks for usable trusted tool paths without downloading. It reports
missing tools and explicitly requested unsupported languages. It succeeds
with an empty report when the workspace has no selected source files.
The preview uses the [versioned status envelope](setup-analysis-protocol.md).
The `extensions.plan` array lists the operation IDs, modes and tools.

Without `--plan`, Codalume runs available scopes read-only. Text output
groups findings by language, severity, and category and reports coverage
alongside the findings. JSON output carries the terminal analysis envelope
and the existing UTF-16 diagnostic document for completed or partial work.

Use `--explain` in text mode for reasons, suggested actions, and fix
guidance for common findings. Unknown rules keep their original code,
location, and message, with guidance to consult the tool's documentation.
Explanations use local metadata and do not affect JSON output or exit status.

Complete analysis returns 0 for clean code and 1 for findings. Partial,
blocked, failed, and cancelled runs return 2. Partial runs retain findings
from completed scopes. Cancelled runs report coverage and omit diagnostics
from the interrupted run. The explicit `audit` command retains its own
existing behavior and reporting contract.
