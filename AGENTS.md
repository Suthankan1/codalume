# Codalume — Repository Instructions for AI Coding Agents

These instructions apply to the entire repository unless a more specific `AGENTS.md` in a subdirectory adds narrower guidance. Human contributors may also use this document as a concise guide to the project's engineering conventions.

## 1. Project purpose and current status

Codalume is an open-source, local-first, language-independent code readability and consistency tool. It is intended to help developers working manually or with AI coding assistants, and engineering teams, understand and maintain code across repositories.

The product direction is a Python modular monolith with a CLI-first interface. The intended core integrates established language-specific formatters and linters, adds explainable repository-aware readability analysis, and provides safe, reviewable changes.

See [CHANGELOG.md](CHANGELOG.md) for the alpha candidate. The Typer CLI
supports help, version, read-only source discovery with `scan`, diagnostics
with `check` and `readability`, and previews or explicit writes with
`format` and `fix`. Python is the default language. `doctor` reports
executable availability on PATH and platform support for guarded writes.
`audit` uses an explicit mixed-language plan from repeated `--check` flags
or a scoped `.codalume.toml` selected with `--policy`.

`check` runs Python lint through Ruff and reports formatting findings for
Go, Java, JavaScript, TypeScript, Terraform, and C#. JavaScript and
TypeScript also support built-in Biome lint through explicit `--lint --isolated`.
Python readability reports function span, nesting, and optional parameter
counts. Go readability requires the optional local helper and explicit
thresholds for function span, control-flow nesting, or parameter count.
JavaScript and TypeScript readability use isolated Biome with an explicit
`--max-complexity` threshold. `fix` offers safe Ruff fixes.

The [zero-configuration roadmap](docs/roadmap.md) and [DX architecture
proposal](docs/zero-configuration-dx.md) describe the next planned milestone,
not current functionality. Preserve existing CLI behavior. Managed downloads
must be explicitly approved, pinned and verified; do not execute untrusted
workspace code or change global environments. Do not assume a roadmap issue
is unblocked merely because it is open.

Inspect the repository before relying on planned features, modules,
integrations, or configuration options. Keep documentation aligned with
implemented and tested behavior.

## 2. Core engineering principles

- Prefer small, focused, independently testable changes.
- Understand the existing code, tests, configuration, and documentation before editing.
- Preserve existing conventions unless the task explicitly changes them.
- Prefer the simplest design that solves the current problem; avoid speculative abstractions and premature infrastructure.
- Keep the initial product local-first. Do not add a cloud service, database, telemetry, source-code upload, or network dependency without an explicit product decision.
- Do not make an LLM or AI provider a dependency of the core product.
- Integrate established formatters and linters rather than reimplementing their language-specific behaviour.
- Keep deterministic formatting, safe lint fixes, and semantic refactoring as distinct operations.
- Treat readability metrics as explainable signals, not universal judgments about code quality.
- Keep the Python parameter-count rule opt-in through `max-parameters` in project settings or on the CLI.
- Do not claim that a feature is supported until it is implemented and tested.

## 3. Architecture and technology

The current architecture is a Python package with a CLI-first entry point. Keep it a modular monolith. Introduce internal boundaries when they solve a real need; do not create empty modules simply to match a proposed future structure.

Current engineering stack:

- Python 3.11 or newer.
- `uv` for environment and dependency management.
- Hatchling as the package build backend.
- Typer for the CLI.
- pytest for automated tests.
- Ruff for formatting and linting Codalume's own Python code.

Current module responsibilities include:

- CLI and command handling.
- Repository, file, and configuration discovery.
- Language detection and language-specific tool adapters.
- Analysis orchestration.
- Normalized diagnostics.
- Explainable readability analysis.
- Diff generation and safe-fix handling.
- Terminal and machine-readable reporting.

Keep language-specific tools behind narrow adapters. The core should not need to understand every formatter's unique output format or command-line options.

Python uses Ruff. The other formatter integrations are gofmt, Google Java
Format, Biome, terraform fmt, and CSharpier. The Ruff adapter uses native
configuration by default and passes source through stdin with caching
disabled. `--isolated` lets Python `check`, `format`, and `fix` use Ruff
defaults. Python `check` disables fixes and bounds its worker window.

External formatter checks report the first changed line from the same
proposal used by `format`. Isolated Biome lint and cognitive complexity
validate the pinned 2.6.9 reporter and use bounded snapshots outside the
project. The optional Go helper reads stdin and uses the standard Go parser.
`doctor` shares executable names and passive lookup with the adapters and
Git discovery. Audit reuses check dispatch and applies the shared report
limits to combined findings.

Keep JSON diagnostics stable within their schema version. Document each
readability rule's measurement and rationale. Use workflow-command
escaping for GitHub annotations.

## 4. Code quality and implementation practices

- Use clear names, small cohesive functions, and explicit types for public interfaces.
- Add type hints to public Python APIs.
- Handle expected errors explicitly and provide actionable messages; do not silently swallow failures.
- Avoid unnecessary dependencies. Explain why a new runtime or development dependency is needed.
- Keep functions and modules focused. Split code when doing so improves cohesion or testability, not merely to reduce line counts.
- Do not optimize prematurely; identify and measure a real bottleneck before adding complexity.
- Keep comments useful: explain intent, constraints, and non-obvious decisions rather than restating code.
- Update documentation when behaviour, configuration, supported tools, or user-facing commands change.

## 5. Testing and verification

- Add or update tests for every meaningful behaviour change.
- Prefer focused unit tests for isolated logic and integration tests for filesystem behaviour or external-tool adapters.
- Cover normal behaviour, invalid input, error paths, and safety-sensitive edge cases.
- Tests must not depend on a developer's private files, credentials, or an uncontrolled network service.
- Use temporary directories and controlled fixtures for filesystem tests.
- Run the project checks from the repository root using the commands configured in `pyproject.toml`:
  - `uv sync --locked --all-groups` — install the project and all development dependency groups.
  - `uv lock --check` — verify the committed lockfile is current.
  - `uv run --locked pytest` — run the test suite.
  - `uv run --locked ruff check .` — run lint checks.
  - `uv run --locked ruff format --check .` — verify formatting without modifying files.
  - `uv build` — build source and wheel distributions.
  - Follow [local alpha verification](docs/release.md) to install and exercise the built wheel independently of the development environment.
  - `uv run --locked codalume --version` and `uv run --locked codalume --help` — smoke-test the installed CLI.
- Run `uv lock` when updating dependencies. Commit the lockfile with the dependency changes so local development and CI share the same resolution.
- Run the narrowest relevant checks first, followed by broader checks when appropriate.
- Report which checks were run and any that could not be run.

## 6. Formatting, linting, and readability behaviour

- Respect repository-specific formatter and linter configuration where present.
- Do not silently impose a new formatting style on an existing repository.
- A read-only scan must not modify source files.
- A check or preview operation must not write changes.
- File modification must require an explicit write/apply operation from the user.
- Generate reviewable diffs before applying changes whenever practical.
- Only describe a lint fix as safe when the underlying rule/tool documents or establishes that property; do not assume every automatic fix preserves behaviour.
- Never mix semantic refactoring into a formatting-only operation.

## 7. Filesystem and subprocess safety

Codalume will inspect developer repositories, which may contain private source code and untrusted files. Treat filesystem and subprocess boundaries as security-sensitive.

- Resolve and validate paths against the intended project root.
- Bound source and readability settings reads. The source reader rejects files larger than 8 MiB and limits the bytes read if a file grows during the read.
- Bound file discovery in both Git and ordinary directories. Iterate ordinary directories without retaining unsupported entries.
- Keep edit proposal limits in the shared accumulator so every formatter enforces them before previews or writes begin.
- Apply shared report limits before emitting diagnostics so operational failures produce no partial machine-readable output.
- Handle symlinks and path traversal deliberately; do not allow a discovered path to escape the selected project root unintentionally.
- Respect ignore rules and exclude generated, vendored, and build output where configured.
- Do not overwrite, delete, or modify user files during discovery or analysis.
- Reject files with special permission bits before a guarded write.
- Invoke external tools with argument arrays and without shell interpolation. Do not construct shell commands from repository content or user-controlled values.
- Apply explicit working directories, timeouts, and controlled environment handling to subprocesses.
- Use the shared tool runner to enforce the deadline and capture limits. Tool input and output are staged in private temporary files outside the project by default.
- Capture and report useful tool errors without leaking secrets or dumping unrelated source code.
- Do not execute repository scripts, hooks, or configuration code merely because a repository was scanned.
- Keep Biome's isolated format mode outside the repository and supply only minimal built-in configuration and a filename with the source extension.

## 8. Privacy and AI-assisted changes

- Local processing is the default.
- Do not add telemetry or upload source code by default.
- Do not introduce external network calls into ordinary scanning, formatting, or linting.
- Any future AI capability must be optional, opt-in, and disabled by default.
- Send only the minimum necessary context to an AI provider, with explicit user consent.
- AI-generated semantic changes must be presented as suggestions or reviewable patches and must never be silently applied.
- Validate generated patches and run relevant checks where possible, while being clear that tests cannot prove full behavioural equivalence.

## 9. Dependencies and third-party tools

- Prefer mature, maintained tools with clear licences and platform support.
- Do not reimplement formatter or linter functionality that a suitable established tool already provides.
- Keep external tools optional where practical and report clearly when a required executable is missing.
- Do not silently install tools or modify the user's environment.
- Consider dependency licence, maintenance, security, installation size, and cross-platform behaviour before adoption.

## 10. Git and contribution workflow

- Keep each change focused and reviewable.
- Do not include unrelated formatting, generated files, or drive-by refactors.
- Use clear commit messages when a commit is requested.
- Do not commit, push, publish a release, or change repository settings unless the user explicitly asks.
- Never include credentials, tokens, private keys, personal data, or private source code in commits, logs, examples, or test fixtures.
- Follow [CONTRIBUTING.md](CONTRIBUTING.md), the [Code of Conduct](CODE_OF_CONDUCT.md), and [SECURITY.md](SECURITY.md).

## 11. Before finishing a task

1. Summarize the files and behaviours changed.
2. State the tests and quality checks actually run, including failures or omissions.
3. Mention relevant risks, limitations, or follow-up work.
4. Do not claim success for an operation that was not verified.
5. Keep the final explanation concise and suitable for a developer reviewing the change.

When instructions conflict, follow the most specific applicable repository instruction and the user's explicit request, while preserving security and data-safety requirements. If a conflict or important ambiguity cannot be resolved safely, ask before proceeding.
