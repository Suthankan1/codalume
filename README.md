# Codalume

**Illuminate your code.**

Codalume is an open-source, local-first tool for improving code readability and consistency across repositories. It aims to help developers understand and maintain code written by people or AI coding assistants, while respecting each project's existing conventions.

> **Project status: Public alpha.** Codalume discovers and formats Python, Go, Java, JavaScript, TypeScript, Terraform, and C# sources. It also supports Python lint and safe fixes, isolated Biome lint, language-specific readability checks, and mixed-language audit reports. See the [changelog](CHANGELOG.md).

## Install the alpha

Use Python 3.11 or later and [uv](https://docs.astral.sh/uv/). Codalume's
first public alpha is available from [GitHub Releases][alpha-release].

```text
uv tool install https://github.com/Suthankan1/codalume/releases/download/v0.1.0-alpha.3/codalume_cli-0.1.0a3-py3-none-any.whl
uv tool install ruff==0.17.6
```

Add uv's tool directory to PATH if uv prompts you to do so. Ruff is used by
the Python examples below. Install other native tools as needed for your
languages. Download `SHA256SUMS` alongside the archives from the release
page to verify them. See the [build and verification guide](docs/release.md).

## Quick start

Development builds support [project-scoped setup and cache readiness](docs/project-setup.md).
They also offer [unified read-only analysis](docs/analysis-plan.md).
Run `codalume` in a terminal to use the [interactive menu](docs/interactive-cli.md).

From the directory you want to inspect:

```bash
codalume --version
codalume doctor
codalume scan .
codalume check .
codalume audit . --check python --check go --format json
codalume format . --diff
codalume fix . --diff
```

Use an explicit `format --write` or `fix --write` after reviewing the diff
and making a source-control checkpoint. Guarded writes are available on
Linux and macOS. The Go check requires `gofmt` when Go files are in scope.

[alpha-release]: https://github.com/Suthankan1/codalume/releases/tag/v0.1.0-alpha.3

## Why Codalume?

Code can run correctly and still be difficult to read, inconsistent with the rest of a repository, or expensive to maintain. This can happen with manually written code as well as code produced by AI coding assistants.

Existing formatters and linters solve important parts of this problem. Codalume's goal is to provide a unified, repository-aware experience around those tools and add explainable readability analysis—without trying to replace every language-specific tool.

## Project goals

- **Consistent code:** Integrate established formatters and linters instead of reimplementing them.
- **Repository-aware analysis:** Respect existing project configuration and conventions.
- **Useful readability feedback:** Identify structural patterns that may make code harder to understand, and explain why they matter.
- **Safe, reviewable changes:** Preview diffs and make write operations explicit.
- **Language-independent experience:** Provide one consistent workflow across supported languages.
- **Local-first privacy:** Analyze code locally by default, with no source upload or telemetry by default.
- **AI-optional:** Support AI-assisted suggestions in the future without requiring an LLM for core functionality.

## Current capabilities

- Report local tool availability and platform write support with `doctor`.
- Run one read-only report across an explicit mix of languages with `audit`.
- Discover supported source files in Git working trees and ordinary directories.
- Check formatting, preview diffs, and explicitly write formatting changes with the local formatter for each supported language.
- Report Python lint and offer safe Ruff fixes. Run built-in Biome lint for JavaScript and TypeScript in isolated mode.
- Explain Python and Go function span, nesting, and parameter counts. Go uses the optional local helper.
- Report opt-in JavaScript and TypeScript cognitive complexity with isolated Biome.
- Report findings as text, versioned JSON, or GitHub Actions annotations. Use `--format json-v2` for UTF-16 columns.

Semantic refactoring is deliberately separate from formatting and safe lint fixes. Any future AI-generated refactoring suggestions will be optional, opt-in, and subject to developer review. Codalume will not silently apply semantic changes.

## Language support

| Language | Local formatter | Diagnostics and fixes |
| --- | --- | --- |
| Python | Ruff 0.17.6 | Ruff lint and safe fixes, AST readability |
| Go | gofmt from the Go toolchain | Formatting diagnostics and optional span, nesting, and parameter counts |
| Java | Google Java Format 2.0.0 | Java formatting diagnostics |
| JavaScript | Biome 2.6.9 | Formatting diagnostics, isolated lint, and opt-in cognitive complexity |
| TypeScript | Biome 2.6.9 | Formatting diagnostics, isolated lint, and opt-in cognitive complexity |
| C# | CSharpier 1.4.2 | C# formatting diagnostics |
| Terraform | Terraform 1.16.3 | Terraform formatting diagnostics |

The versions above are verified for this alpha. Git is required when
scanning a Git working tree. GitHub runs core checks with Python 3.11 on
Linux, macOS, and Windows, plus a Linux compatibility job on Python 3.15.
Linux CI exercises the full formatter suite. Each OS quality job builds
and tests the optional Go helper.
The seven formatters were also exercised locally on Apple Silicon macOS.
Preview modes run wherever the corresponding tested tool is available.
`--write` is supported on Linux and macOS.

## Design principles

- Prefer deterministic language tools for formatting and linting.
- Keep the core small and extensible through adapters.
- Treat readability findings as explainable signals, not absolute judgments.
- Never modify files during a read-only scan.
- Require explicit user intent before writing changes.
- Handle paths and external processes defensively.
- Keep AI integrations optional and disabled by default.
- Avoid unnecessary services, databases, or cloud dependencies in the initial release.

## Development direction

Codalume is a Python modular monolith with a CLI-first interface. Its modules cover the following responsibilities.

- CLI and command handling
- Repository and configuration discovery
- Language and tool adapters
- Analysis orchestration
- Normalized diagnostics
- Readability analysis
- Diff and safe-fix handling
- Terminal and JSON reporting

The design evolves through small, tested increments.

**Next milestone: zero-configuration developer experience (planned).** The
existing CLI remains supported. The next work focuses on approved managed tool
setup, automatic project analysis, standalone distribution, and a VS Code
extension so developers do not have to learn multiple commands before their
first analysis. These capabilities are not available in the current alpha.
See the [roadmap and contribution entry points](docs/roadmap.md) and the
[proposed architecture](docs/zero-configuration-dx.md).

## AI coding agent guidance

Codalume is intended to be developed and used with different AI coding assistants without tying the project to one provider.

The repository keeps shared engineering guidance in [AGENTS.md](AGENTS.md). Agent-specific entry points are intentionally small and refer to that canonical guidance:

- **OpenAI Codex and Cursor:** use the root `AGENTS.md`.
- **Claude Code:** use [CLAUDE.md](CLAUDE.md), which imports the shared instructions.
- **Gemini CLI:** use [GEMINI.md](GEMINI.md), which imports the shared instructions.
- **GitHub Copilot:** use [.github/copilot-instructions.md](.github/copilot-instructions.md), which points to the shared instructions.

Keep shared project conventions in `AGENTS.md` rather than maintaining conflicting copies for each agent. Add tool-specific rules only when a real compatibility need arises. These files guide coding agents; tests, review, and CI remain necessary to verify their changes.

## Roadmap

- [x] Establish repository, packaging, documentation, and initial continuous integration foundations.
- [x] Implement the initial CLI and version/help commands.
- [x] Add repository and Python source-file discovery.
- [x] Integrate read-only Python lint checks through Ruff.
- [x] Integrate Python formatting through Ruff.
- [x] Add normalized lint diagnostics and JSON reporting.
- [x] Add diff previews and explicit writes for formatting and safe lint fixes.
- [x] Introduce explainable Python readability checks.
- [x] Add Go, Java, JavaScript, TypeScript, Terraform, and C# formatting.
- [x] Add GitHub Actions annotations and a VS Code task example.
- [x] Add formatting diagnostics for each supported formatter.
- [x] Add isolated Biome lint for JavaScript and TypeScript.
- [x] Add optional Go parameter-count readability.
- [ ] Explore optional, review-first AI suggestions.

Roadmap items may change as the project is implemented and evaluated.

## Development setup

### Requirements

- Python 3.11 or newer.
- [uv](https://docs.astral.sh/uv/) for Python environment and dependency management.

### Clone and install

```bash
git clone https://github.com/Suthankan1/codalume.git
cd codalume
uv sync --locked --all-groups
```

The committed `uv.lock` gives contributors and CI the same dependency resolution. Run `uv lock` and include the updated lockfile when changing dependency declarations.

### Run the CLI

```bash
uv run --locked codalume --version
uv run --locked codalume --help
uv run --locked codalume doctor
uv run --locked codalume scan .
uv run --locked codalume check src --format json
```

### Check your local setup

Run `codalume doctor` to see which language tools and Git are on `PATH`,
whether guarded writes are supported by your platform, and where to find
installation instructions. Git is required for discovery in Git working
trees. The optional Go helper is only needed for Go readability.

Doctor checks absolute `PATH` entries. It does not run tools, read repository
sources or configuration, install anything, or make network requests.
Finding an executable does not verify its version or compatibility.
Missing tools and unavailable writes are informational and return exit status
0 when the report is produced. A failure to inspect `PATH` returns status 2.

Use `codalume doctor --format json` in scripts and editor integrations.
The [v1 example](docs/examples/doctor-v1.json) shows the top-level schema
version, guarded-write capability, and one entry per executable. Each entry
reports its name, availability on `PATH`, and whether it is an optional
helper. `versions_verified` is false because doctor only checks availability.
JSON includes no executable paths. Exit status 2 leaves stdout empty.

### Scan source files

`codalume scan [PATH]` scans the current directory by default. The selected
directory sets the scan boundary, including when it is a subdirectory of a Git
working tree. It prints the language and relative path separated by a tab.
It recognizes Python (`.py`, `.pyi`), Go (`.go`), Java (`.java`), JavaScript
(`.js`, `.jsx`, `.cjs`, `.mjs`), TypeScript (`.ts`, `.tsx`, `.cts`, `.mts`), Terraform (`.tf`,
`.tfvars`), and C# (`.cs`, `.csx`). The output is sorted by path. Paths containing
control characters are JSON-quoted. An empty result is a successful scan. Invalid paths and
discovery errors exit with status 2.

In a Git working tree, Git must be on `PATH`. Codalume includes tracked and
unignored untracked files, including Git's nested ignore rules, repository
excludes, and global excludes. Ordinary directories use the same file-type
and generated-directory filters. Git ignore rules apply in working trees.
Discovery skips nested repositories, symlinks, and directories such as
`.venv`, `node_modules`, `vendor`, `build`, `dist`, Maven's `target`, and Terraform's
`.terraform`. Scans read local filesystem metadata and leave source files untouched.
Discovery accepts up to 100,000 eligible sources per command. An ordinary
directory scan also visits at most 1,000,000 directory entries. If a limit is
exceeded, the command returns status 2. Select a smaller directory to continue.

Commands that read source content reject individual files larger than 8 MiB
with exit status 2. The same limit applies to `pyproject.toml` when Codalume
loads its readability settings. `scan` still lists eligible files of any size.

When discovery finds no files in the selected language, analysis and edit
commands return a clean result without looking up that language's executable.
Directory discovery, argument validation, readability settings, and platform
requirements for `--write` still apply.

Use `--isolated` with Python, JavaScript, or TypeScript checks and formatting.
`check --lint` requires `--isolated` and JavaScript or TypeScript. Unsupported
option combinations return status 2 with a message on stderr and empty stdout.

### Check Python code

`codalume check [PATH] [--format text|json|github]` lints the Python files selected by
discovery. Put Ruff on `PATH`. Development and CI install Ruff 0.17.6 from
the lockfile. Ruff applies native configuration and exclusions, including
nested settings and per-file ignores. Codalume passes source through stdin,
disables fixes and the Ruff cache, and leaves project files untouched.
Python checks process up to four source snapshots in parallel and report
findings in source order. Each Ruff invocation uses the corresponding
original filename for settings. An operational failure prevents partial
diagnostic output.

Pass `--isolated` to use Ruff's built-in defaults and ignore project and user
Ruff configuration. Codalume's file discovery and Git exclusions still apply.

Development builds also support [explicit managed Ruff setup](docs/managed-ruff.md).

The command exits with status 0 for a clean check, 1 for lint findings, or 2
if it cannot complete. JSON output has `schema_version: 1` and a
`diagnostics` array. Each diagnostic has a scope-relative `path`, 1-based
`line`, `column`, `end_line`, and `end_column`, plus `code`, `message`,
and `severity`. On status 2 the command prints the error to stderr and
leaves stdout empty.

Lint and readability reports can collect up to 100,000 findings and 32 MiB
of UTF-8 diagnostic text across the path, code, message, and severity fields.
An over-limit report returns status 2 before emitting findings. Check a
smaller directory to split a large report.

External formatting checks consume each proposal as they make findings.
They use the same per-file output and aggregate proposal limits as
format previews.

### Format or fix Python code

```bash
codalume format [PATH]
codalume format [PATH] --diff
codalume format [PATH] --write
codalume fix [PATH] --diff
codalume fix [PATH] --write
```

Both commands use the same discovery scope and native Ruff configuration as
`check`. With no flags, they list files that would change. `--diff` prints a
unified diff. Both modes are read-only and return status 1 if changes are
available. `--write` applies changes and returns status 0 on success. All modes
return status 0 when there are no changes and status 2 if they cannot complete.
Use `check` for remaining lint findings.

Formatting and fix commands reject proposed output larger than 8 MiB for one
file or 128 MiB combined across the original and replacement bytes of changed
files. The command exits with status 2 before printing a partial preview or
writing source files. Use a smaller directory for a large set of changes.

`format` applies formatting. `fix` applies only Ruff lint fixes the tool
classifies as safe, and rejects effective settings that promote unsafe
fixes. Fix safety verification is tested against Ruff 0.17.6.
Python `format` and `fix` also accept `--isolated` to use Ruff defaults.

The write mode is supported on macOS and Linux. It preflights all changed
files and checks for stale content before replacing individual files atomically.
Writes reject symlinks, files with multiple hard links, files with special
permission bits, and files the current user does not own or cannot write.
Replacements retain owner, group, and ordinary permission bits. Filesystem
metadata such as ACLs and extended attributes may change. Keep the working
tree stable during a write. The final validation and rename are separate
filesystem operations. If a later replacement fails, the command exits 2 and
reports the failed path and the number of completed replacements. Earlier
replacements remain in place. Review the diff, resolve the failure, and
preview again before retrying.

### Format Go code

```bash
codalume format [PATH] --language go
codalume format [PATH] --language go --diff
codalume format [PATH] --language go --write
codalume check [PATH] --language go --format json
```

Put [`gofmt`](https://pkg.go.dev/cmd/gofmt) on `PATH`. Codalume sends
selected `.go` files through stdin and uses the same check, diff, and guarded
write behavior as Python formatting. `check --language go` reports `GO001`
at the first changed line of each file that standard `gofmt` would reformat.
Use `--format text`, `json`, or `github` with the same exit statuses as Python
checks. Formatter errors return status 2. Python is still the default for
`format` and `check`. Safe lint fixes are available for Python.

### Format Java code

Development builds also support [explicit native Java setup](docs/managed-java.md).

```bash
codalume format [PATH] --language java
codalume format [PATH] --language java --diff
codalume format [PATH] --language java --write
codalume check [PATH] --language java --format json
```

Put the [Google Java Format 2.0.0](https://github.com/google/google-java-format/releases/tag/v2.0.0)
executable on `PATH` as `google-java-format` (or `google-java-format.exe` on
Windows). Codalume passes Java source through stdin and uses Google style
with import changes, modifier reordering, syntax cleanups, and string and
Javadoc reflow disabled. The same check, diff, and guarded write behavior
applies. `check --language java` emits one `JAVA001` warning at the first
changed line of each file. It uses the same formatter output as the diff
preview and supports text, JSON, and GitHub annotations.

### Format JavaScript or TypeScript

Development builds also support [explicit managed Biome setup](docs/managed-biome.md).

```bash
codalume format [PATH] --language javascript --diff
codalume check [PATH] --language javascript --format json
codalume format [PATH] --language typescript --write
codalume check [PATH] --language typescript --format json
```

Put the [Biome 2.6.9](https://biomejs.dev/reference/cli/#biome-format) executable
on `PATH` as `biome` (or `biome.exe` on Windows). Codalume passes the
source snapshot and its existing filename to Biome. This lets Biome select
native formatter settings and exclusions while Codalume controls writes.
Select JavaScript or TypeScript with `--language`.
`check --language javascript` reports `JS001`, and
`check --language typescript` reports `TS001`. Both warn on the first
changed line of each file and support text, JSON, and GitHub output.
Use `--isolated` with either check or format to apply Biome defaults. Codalume runs Biome
from a temporary directory under a minimal configuration and supplies only
the source bytes and the language extension. Project settings and
Biome exclusions are skipped. Codalume's own discovery and Git exclusions
still apply.

### Lint JavaScript and TypeScript with Biome

```bash
codalume check [PATH] --language javascript --lint --isolated --format json
codalume check [PATH] --language typescript --lint --isolated --format json
```

This mode uses the built-in rules from Biome 2.6.9. Codalume lints a
bounded snapshot in a private temporary directory outside the project.
Diagnostics retain the original file path. The command accepts text,
JSON, and GitHub output and reports findings with status 1, including
warnings. Parser findings use `BIOME000`. Lint findings keep their Biome
rule names, such as `lint/style/useConst`.

Use `--isolated` with `--lint` to select the built-in rules. Normal
Codalume discovery and Git exclusions apply. See the
[Biome lint study](docs/biome-lint-feasibility.md) for the reporting
constraints tested with this version.

### Format Terraform configuration

Development builds can [verify a compatible local Terraform](docs/local-terraform-setup.md).

```bash
codalume format [PATH] --language terraform --diff
codalume format [PATH] --language terraform --write
codalume check [PATH] --language terraform --format json
```

Put [Terraform](https://developer.hashicorp.com/terraform/cli/commands/fmt) on
`PATH`. Codalume sends `.tf` and `.tfvars` snapshots to `terraform fmt`
through stdin. The formatter uses the installed Terraform version's style and
needs no initialization or provider installation. Codalume's normal discovery
excludes apply, including downloaded modules under `.terraform`.
`check --language terraform` reports `TF001` at the first changed line
using the same read-only formatter proposal and supports text, JSON, and
GitHub output.

### Format C# code

```bash
codalume format [PATH] --language csharp --diff
codalume format [PATH] --language csharp --write
codalume check [PATH] --language csharp --format json
```

Put [CSharpier 1.4.2](https://csharpier.com/docs/Installation) on `PATH`.
Codalume passes `.cs` and `.csx` snapshots through stdin with their filenames,
so CSharpier can read the project's settings and ignore rules. Discovery skips
.NET build directories `bin` and `obj` for C# files. CSharpier skips generated
sources and compares syntax trees before returning formatting changes.
`check --language csharp` reports `CS001` at the first changed line in
text, JSON, or GitHub output. The check runs CSharpier on each snapshot
with its cache and MSBuild check disabled.

### Review Python readability

```bash
codalume readability [PATH]
codalume readability [PATH] --max-function-lines 40 --max-nesting 2 --format json
codalume readability [PATH] --max-parameters 6 --format json
```

Readability uses the local Python interpreter's parser and needs no Ruff
installation. It reads the Python files selected by discovery and reports
potentially hard-to-read functions without modifying source.

| Code | Finding |
| --- | --- |
| `PY001` | A function spans more than 50 lines by default. The span starts at its definition and ends at its final statement, including intervening comments and blank lines. |
| `PY002` | Control flow nests more than three levels deep by default. Conditionals, loops, context managers, exception handling, and pattern matching count. An `elif` chain stays at one level. Nested functions are measured independently. |
| `PY003` | A function declares more parameters than the configured limit. Set `max-parameters` or `--max-parameters` to enable it. Each declared positional argument, keyword-only argument, `*args`, and `**kwargs` counts once, including an explicit method receiver. |
| `PY000` | The running Python interpreter could not parse the file. Use a Python version that supports the syntax being analyzed. |

Set project defaults in `pyproject.toml`.

```toml
[tool.codalume.readability]
max-function-lines = 40
max-nesting = 2
max-parameters = 6
```

For a Git working tree, Codalume takes the nearest such settings table
between the scan directory and the Git root. In an ordinary directory, it
looks in the selected directory. CLI flags override individual settings.
Readability uses the same JSON schema and exit statuses as `check`.

### Review Go parameter counts

Development builds can use the pinned Go readability helper independently
from `gofmt`. Setup requires explicit approval on a supported platform.

```sh
codalume setup . --tool codalume-go-readability --yes
codalume readability . --language go --managed --max-parameters 6
```

The [helper-only Alpha 3 prerelease](https://github.com/Suthankan1/codalume/releases/tag/go-helper-v0.1.0-alpha.3)
also provides verified archives for users of the original Alpha 3 CLI.
See the [Go helper installation guide](docs/go-helper-distribution.md).

Build the optional Go helper from the Codalume checkout with a local Go
toolchain. The helper build was verified with Go 1.26.0. Put the resulting
directory on `PATH`.

```sh
go_helper_dir="$(mktemp -d)"
env GOENV=off GO111MODULE=off GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off \
    GOWORK=off GOFLAGS= CGO_ENABLED=0 go build \
    -o "$go_helper_dir/codalume-go-readability" tools/codalume-go-readability/main.go
export PATH="$go_helper_dir:$PATH"
```

```bash
codalume readability [PATH] --language go --max-parameters 6 --format json
codalume readability [PATH] --language go --max-function-lines 40 --format json
codalume readability [PATH] --language go --max-nesting 3 --format json
```

On Windows, name the helper `codalume-go-readability.exe`. The helper
reads one discovered Go snapshot through stdin. It uses the standard
parser and physical source positions. A `GO002` warning counts named
parameters, unnamed parameters, and a variadic parameter as individual
inputs to a function or method. The count covers the parameter list,
excluding receivers, results, and generic type parameters. Go parse
findings use `GO000`.

A `GO003` warning reports a declaration's inclusive span in physical source
lines, from its `func` keyword to its last token. Blank lines and comments
within that range count. The rule covers functions and methods, including
declarations without a body. It does not report anonymous function literals
separately. It reports declarations strictly above the selected limit.

A `GO004` warning reports the maximum Go control-flow nesting above the
selected limit. Each `if`, `for` (including range loops), `switch` (including
type switches), and `select` adds one level. An `else if` remains at the same
depth as its preceding `if`. An `else`, case clause, or plain block adds no
level. Function literals form a boundary and do not contribute to the
enclosing declaration's depth. For example, a `for` in a `select` case has
depth 2. This metric tracks enclosing control flow at each point in a Go
declaration.

Go requires an explicit `--max-parameters`, `--max-function-lines`, or
`--max-nesting`. The thresholds can be combined. The Python readability
table applies to Python. Existing v1 helpers support parameter counts
and v2 helpers support parameter counts and spans. Rebuild the helper
from a current checkout to request nesting. Text, JSON, GitHub output,
and exit statuses follow the same reporting contract as other checks.

### Review JavaScript and TypeScript cognitive complexity

```sh
codalume readability [PATH] --language javascript --max-complexity 15
codalume readability [PATH] --language typescript --max-complexity 15 --format json
```

This opt-in check requires Biome 2.6.9 on PATH when matching files exist.
It uses one isolated rule, `lint/complexity/noExcessiveCognitiveComplexity`,
for JavaScript, JSX, TypeScript, and TSX. Choose a threshold from 1 to 254.
Biome reports a finding only when the function's score exceeds the chosen
threshold. For example, two nested conditionals score 3. The metric weights
control flow and its nesting according to Biome's cognitive-complexity
algorithm. [Biome rule reference](https://biomejs.dev/linter/rules/no-excessive-cognitive-complexity/javascript/)

The check uses guarded snapshots and a generated configuration outside the
repository. Findings and parse errors use the usual diagnostic formats and
exit statuses.

### Audit a mixed-language directory

```sh
codalume audit . --check python --check go --check javascript:isolated-lint
codalume audit packages/web --policy --format json
```

Repeat `--check LANGUAGE[:MODE]` for a one-off plan, or use `--policy` to
read one `.codalume.toml` at the Git root or selected ordinary directory.
Choose exactly one plan source. A nested Git audit uses the root policy
while checking files only inside the requested directory.

Python and JavaScript-family checks default to isolated Ruff lint or
isolated Biome formatting. Select `isolated-lint` to add Biome lint.
Other languages use their existing formatting checks. Install the
corresponding local tools if the plan includes matching source files.
See the [policy specification](docs/repository-policy.md) for modes and
examples.

Audit is read-only. It returns 0 for a clean report, 1 for findings, or 2
for an invalid plan or operational failure. Text, JSON v1, and GitHub
annotations use the same diagnostic contracts as `check`. A failure
leaves stdout empty even if an earlier check produced findings.

### Use Codalume in CI or an editor

`check` and `readability` support `--format github` for GitHub Actions
annotations. See the [CI and editor examples](docs/integrations.md) for a
workflow and a VS Code task that links diagnostics to source files.

### Run quality checks

```bash
uv lock --check
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
uv build
```

## Contributing

Contributions, questions, bug reports, and thoughtful feature proposals are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) before submitting a change. Browse the [roadmap](docs/roadmap.md) for scoped issues, dependencies, and suggested experience levels, then comment on the issue before implementing it.

All participants are expected to follow the [Code of Conduct](CODE_OF_CONDUCT.md). To report a suspected security vulnerability, follow [SECURITY.md](SECURITY.md) and do not disclose it in a public issue.

## Privacy

The intended default is local processing. The initial product is not planned to upload source code, collect telemetry, or require an AI provider. Any future networked or AI-assisted capability will be explicit and opt-in.

Run Codalume with trusted local executables on `PATH`. Native tool configuration
can refer to files outside the scan directory. For pull requests where you
want to ignore repository Ruff settings, use `check --isolated` in a fresh
checkout. `format --isolated` can also bypass project Biome settings for
JavaScript and TypeScript. Tool processes still run with the current user's
permissions.

Codalume resolves executables from absolute directories on `PATH`. Choose
directories you trust, including any wrappers they contain. Native Ruff
resolves settings for the real source filename and can inherit another file
through `extend`. Biome supports shared configurations and plugin declarations.
Review referenced configuration and dependencies when using native settings.
[Ruff configuration](https://docs.astral.sh/ruff/configuration/) ·
[Biome configuration](https://biomejs.dev/reference/configuration/)

In isolated mode Ruff still receives the real filename and runs in the selected
directory. Isolated Biome receives a synthetic filename with the same extension
and an explicit minimal configuration in a temporary directory outside the Git
working tree or selected ordinary directory. If the system temporary directory
is inside that tree, choose an external temporary directory before running
isolated Biome. Both modes use the normal Codalume discovery rules.

The adapters remove `RUFF_*` or `BIOME_*` environment overrides for their
respective tools. Other inherited environment variables may remain visible.
Filesystem access and network availability follow the permissions of the
native process. For jobs requiring offline execution, enforce network
restrictions in the runner environment.

Each native tool invocation has a 30-second deadline. Codalume checks output
size during execution and fails with status 2 if a tool emits more than 32 MiB
on stdout or 1 MiB on stderr. It buffers tool input and output in private local
temporary files and closes its handles when the invocation ends. Writes between
size checks can temporarily exceed these limits on disk.

On macOS and Linux, Codalume starts each tool in a new session. If an error
interrupts a running invocation, Codalume signals its process group and waits
for the direct child. When the group signal is denied, Codalume terminates
the direct child. Windows also uses direct-child termination. Across
platforms, native tools should finish their helpers and close their output
handles before exiting. Codalume does not supervise detached processes or
helpers left running after a normal tool exit.

## License

Codalume is licensed under the [Apache License 2.0](LICENSE).

---

**Codalume — Illuminate your code.**
