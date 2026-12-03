# Contributing to Codalume

Thank you for your interest in contributing to Codalume!

Codalume is an open-source, local-first project for code readability and
consistency. The alpha CLI discovers and checks formatting in supported
languages, runs Python lint and readability, and offers isolated Biome lint
for JavaScript and TypeScript. Go structural readability checks require the optional helper. JavaScript and
TypeScript also offer opt-in cognitive complexity checks. The CLI previews formatting and safe Python fixes and can apply
them through explicit write mode. The [language support table](README.md#language-support)
shows the available checks for each language.

This guide explains how to propose changes and collaborate while the project is still taking shape.

## Ways to contribute

You can help by:

- Reporting reproducible bugs in implemented functionality.
- Proposing focused features or improvements.
- Improving documentation and examples.
- Reviewing open issues and pull requests.
- Contributing tests, language adapters, or analysis rules as those areas are implemented.

Questions and design discussions are welcome. Please search existing issues before opening a new one.

## Finding and claiming work

Start with the [zero-configuration roadmap](docs/roadmap.md) or the
[open issues](https://github.com/Suthankan1/codalume/issues). Each roadmap
issue describes scope, acceptance criteria, dependencies, tests, and suggested
experience. A dependency is not complete merely because an issue exists.

1. Check whether an issue is open, has an active claimant or PR, and has any
   unresolved prerequisites. Read related issues and existing implementation.
2. Comment with a concise proposed approach, expected files, test plan, and
   any questions. Wait for maintainer agreement for roadmap implementation or
   security-sensitive work; this avoids parallel duplicate PRs.
3. Use a fork if you do not have write access. Create a topic branch from the
   latest upstream `main` and keep unrelated changes out of the branch.
4. Open a draft PR early if design feedback is useful. Link the issue; use a
   closing keyword only when its acceptance criteria are fully addressed.
5. Report exact checks, tool versions and platforms tested, skips and limitations.
   Do not imply that passing on one platform establishes support elsewhere.

Small documentation corrections do not require a claim. If you can no longer
work on a claimed issue, leave an update so another contributor can take it.
Maintainers decide whether an issue is ready, and review is not a guarantee of
merge. New contributors can start with documentation, tests, or small agreed
changes; security-sensitive tasks require maintainer review.

## Local development setup

### Requirements

- Python 3.11 or newer.
- [uv](https://docs.astral.sh/uv/) for environment and dependency management.

### Clone and install

```bash
git clone https://github.com/Suthankan1/codalume.git
cd codalume
uv sync --locked --all-groups
```

If contributing from a fork, clone your fork instead and add the upstream
repository as a remote. Before starting a new change, fetch upstream and
branch from its current `main`:

```bash
git remote add upstream https://github.com/Suthankan1/codalume.git
git fetch upstream
git switch -c docs/short-description upstream/main
```

Run `uv lock` when changing dependency declarations and commit the updated lockfile with the change.

The package version lives in `src/codalume/__init__.py`. Locked sync uses
that file to refresh editable metadata after a version change.

### Available checks

Run these commands from the repository root:

```bash
uv lock --check
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
uv build
```

Smoke-test the current CLI:

```bash
uv run --locked codalume --version
uv run --locked codalume --help
uv run --locked codalume scan .
uv run --locked codalume check src --format json
uv run --locked codalume check . --language go --format json
uv run --locked codalume format src
uv run --locked codalume readability src --max-function-lines 200 --max-nesting 20 --max-parameters 20
```

Put Git, `gofmt`, `google-java-format`, `biome`, `terraform`, and `csharpier` on `PATH` for the corresponding tool tests. Linux CI uses the official Google Java Format 2.0.0, Biome 2.6.9, Terraform 1.16.3, and CSharpier 1.4.2 packages. CI runs the suite on Linux, macOS, and Windows with Python 3.11. A separate Linux job runs the locked suite on Python 3.15 with the tools available on the runner. Write-mode tests require the directory-descriptor support used on Linux and macOS. See [CI and editor examples](docs/integrations.md) for using Codalume in another project.

For a local compatibility check with a selected Python interpreter, use an
isolated environment and repeat with each version you want to verify.

```bash
uv run --isolated --locked --python 3.15 pytest
```

Historical local test counts are not a current quality gate. Report the actual
results and skips for the commit under review. Missing native tools are not a
passing integration test; report skipped coverage explicitly. See the
[alpha.3 manual acceptance record](docs/alpha3-manual-acceptance.md) for the
scope of the separate published-wheel smoke test.

To measure Ruff startup and discovery on disposable repositories, run the
[opt-in Ruff benchmark](docs/ruff-performance.md).

CI also runs the built wheel in a clean tool environment. For candidate build
and packaging checks, see [local alpha verification](docs/release.md).

## Before making a substantial change

For a new feature, architectural change, or non-trivial refactor:

1. Open an issue describing the problem and the proposed approach.
2. Discuss scope and compatibility with the maintainers.
3. Wait for agreement before investing in a large implementation.

Small documentation corrections and clearly scoped fixes can be submitted directly as pull requests.

## Pull request guidelines

Please keep contributions focused and reviewable.

- Make one logical change per pull request.
- Explain the problem and why the change is useful.
- Link related issues where applicable.
- Update documentation when behaviour, configuration, or supported functionality changes.
- Add or update tests for code changes.
- Run the relevant checks locally and include their results in the pull request description.
- Avoid unrelated formatting or refactoring changes.
- Do not commit credentials, tokens, private source code, generated build output, or local environment files.
- Keep private project notes and vault paths out of public commits, issues, and pull requests. Put contributor-facing decisions and reproducible evidence in the repository using examples that are safe to share publicly.

## Design principles

Contributions should support the project's intended direction:

- Prefer established language-specific formatters and linters over reimplementing them.
- Respect repository configuration and existing conventions.
- Keep Ruff and Biome configuration isolation opt-in and test it alongside native configuration.
- When changing Ruff execution, run the Ruff check and GitHub output tests
  (`uv run --locked pytest tests/unit/test_check.py tests/unit/test_github_output.py`). These tests cover snapshot input,
  native path settings, output order and locations, and empty stdout on operational errors.
- Keep read-only analysis separate from operations that modify files.
- Make proposed changes inspectable and require explicit intent before writing.
- Keep deterministic formatting and safe lint fixes separate from semantic refactoring.
- Keep source and readability settings reads within their documented size limit.
- Preserve scan ordering and status 2 when a discovery limit is exceeded.
- Keep the before-and-after edit budget consistent across formatter adapters.
- Keep diagnostic collection bounded and apply the same report limits to all output formats.
- Verify that guarded-write preflight rejects unsupported file metadata before any replacement.
- Run native tools through the shared runner so deadline and output checks apply consistently.
- Update the native capability inventory in `src/codalume/capabilities.py` when an operation
  changes its tool requirements. Inventory checks only resolve executables on PATH. Adapters
  still own invocation, isolation, and version checks.
- Keep AI integrations optional; never make an LLM a requirement for core functionality.
- Avoid unnecessary network access, telemetry, and source-code uploads.

### Managed tools and editor work (planned)

Read [the proposed DX architecture](docs/zero-configuration-dx.md) before
implementing a roadmap task. Keep existing `check`, `format`, `fix`, `audit`,
`readability`, `scan`, and `doctor` contracts intact. Downloads require explicit
user intent and pinned, reviewed artifacts; no arbitrary repository-controlled
URLs, scripts, or global environment changes. Do not claim a skipped language
is clean. Add controlled failure-path tests and document offline and platform
limitations. Editor work must respect workspace trust, stale-buffer protection,
keyboard accessibility, and explicit write approval.

## AI-assisted contributions

AI-assisted development is welcome. Contributors remain responsible for every submitted change, including understanding it, checking its licensing and provenance, reviewing generated code, and running appropriate tests. Do not submit large, unreviewed AI-generated changes.

## Commit and review expectations

Use clear commit messages that describe the change. Be prepared to explain important design decisions and respond constructively to review feedback.

Maintainers may request changes, decline contributions that do not fit the project's scope, or close stale or out-of-scope pull requests.

## License

By intentionally submitting a contribution for inclusion in Codalume, you agree that it will be licensed under the repository's [Apache License 2.0](LICENSE), subject to that license's terms. You are responsible for ensuring that you have the right to submit the contribution.

The project does not currently require a separate Contributor License Agreement.

## Questions

For project questions, use GitHub Discussions if enabled, or open an issue when the topic is actionable and not security-sensitive. Never report a suspected security vulnerability in a public issue; follow [SECURITY.md](SECURITY.md) instead.

Thank you for helping make Codalume useful and maintainable!
