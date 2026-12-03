# Repository audit policy design

Use the read-only `codalume audit` command to check a mixed-language scope.
The policy examples also serve as fixtures for the policy loader.

## Selecting a plan

Use repeated `--check LANGUAGE[:MODE]` options for a one-off audit. The command
can run from an ordinary directory or from any validated scope in a Git working
tree. For a shared plan, use `--policy` to opt in to a checked-in
`.codalume.toml`. Both inputs produce the same ordered list of checks.

```sh
codalume audit . --check python --check go --check javascript:isolated-lint
codalume audit packages/web --policy --format json
```

Exactly one source for the plan is required. A CLI plan reads no audit policy.
Supplying both inputs is an argument error, as is supplying neither. The
`--format` option controls reporting independently in either case. Audit
never infers a plan from discovered files or installed tools.

The policy path is `.codalume.toml` at the discovered Git root, or at the
selected directory for an ordinary tree. A nested Git scope inherits that
single file while still selecting sources only inside the requested directory.
There is no upward search in ordinary trees and no merge with nested policies.
Read only the scoped file using the existing guarded source reader with a
16 KiB policy limit. A missing file, symlink, malformed TOML, or validation
error fails the explicit policy request before running any native tools.

Run `codalume policy .` from the repository root to preview TOML using the
detected languages and their default check modes. For an ordinary directory,
the selected directory is the policy root. Review the preview and save it
to `.codalume.toml` in that root. The command prints to stdout, adds no file,
and reports an error if a policy already occupies the path. Edit existing
policies as normal project files and review those changes in your workflow.

Interactive analysis and the default `analyze` command infer checks for the
selected files. The default also adds built-in Python readability when it
finds Python. Shared CI or editor actions can select the checked-in plan with
`codalume analyze . --policy` or `codalume audit . --policy`. An explicit
policy supplies only the listed checks.

The dedicated file keeps audit selection independent of Python's existing
`[tool.codalume.readability]` thresholds and their lookup rules. A CLI-only
plan avoids configuration reads but makes shared editor and CI commands
harder to maintain. A dedicated TOML file works for repositories without
`pyproject.toml` and avoids modifying language-specific configuration.

## Schema and modes

The only top-level keys are integer `version = 1` and a nonempty
`[[checks]]` array. Each entry has a required string `language` and an
optional string `mode`. Reject unknown or duplicate keys, wrong types,
unsupported versions, modes outside the table, and repeated operations for
the same language. There are at most nine entries, one default check per
language plus one isolated Biome lint check per JavaScript-family language.
For example, `python` and `python:native` conflict, while
`javascript` and `javascript:isolated-lint` can run together.

| Language | Default mode | Additional modes |
| --- | --- | --- |
| Python | `isolated` Ruff lint | `native` Ruff lint |
| Go, Java, Terraform, C# (`csharp`) | `native` formatting check | None |
| JavaScript, TypeScript | `isolated` formatting check | `isolated-lint` |

The defaults use existing isolated modes where available. Selecting
`native` allows the existing adapter to read its documented tool settings.
Use native settings with trusted repositories and trusted tool installations.
Audit uses isolated Biome for both formatting and lint. This avoids resolving
repository-controlled shared configurations and plugins in a mixed-language
audit. Explicit single-language formatting commands keep their native mode.
An audit adds no scripts, includes, glob overrides, custom commands, plugin
loading, dependency downloads, or network operations. Native adapters retain
their existing trust and process boundaries.

The v1 examples include a [standard mixed plan](examples/policy-v1-mixed.toml)
and an [explicit native plan](examples/policy-v1-native.toml).

## Execution and reporting

Discover once, then route each check to the same adapter as single-language
`check`. An empty language scope is clean without its tool. A missing or
incompatible tool for a nonempty scope is an operational error. The plan runs
in declaration order. Sort the final diagnostics by the shared diagnostic
ordering and enforce the existing report limit across the full audit
(100,000 findings and 32 MiB of diagnostic text). Keep existing per-tool
subprocess, source-read, and edit-proposal limits.

Reuse the current text, JSON v1, and GitHub renderers. JSON stays at
`{"schema_version": 1, "diagnostics": [...]}` and reports paths relative to
the selected scope. GitHub annotations use the repository-relative paths
needed by Actions. Return 0 for a clean plan, 1 for findings, or 2 for an
operational error. On status 2, write only the error to stderr even if earlier
checks produced findings.

The initial audit scope covers existing `check` operations. Single-language
commands retain their current defaults and configuration semantics.
Readability thresholds, source edits, and semantic refactoring are outside
this contract.
