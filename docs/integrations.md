# CI and editor integration

Codalume can report Python findings to GitHub Actions or VS Code. GitHub
annotations also support Go, Java, JavaScript, TypeScript, Terraform, and C#
formatting findings. Both examples run read-only checks and leave formatting
or fixes to an explicit CLI command.

## GitHub Actions

Run `check` or `readability` with `--format github` to attach findings to
files and lines. For a nested scan in a Git working tree, the annotation paths
are relative to the repository root. A clean run exits 0, findings exit 1,
and operational errors exit 2. GitHub displays annotations in the workflow
and may display them in the pull request.
Use `readability --language go --max-parameters 6 --format github`
with the [optional Go helper](../README.md#review-go-parameter-counts)
on `PATH` to annotate Go parameter-count findings.
Use `check --language go --format github` to annotate Go formatting findings on
a runner with `gofmt` on `PATH`. Use `check --language java --format github`
with `google-java-format` on `PATH` for Java formatting findings.
Use `check --language javascript --format github` or
`check --language typescript --format github` with `biome` on `PATH`.
With Biome 2.6.9, add `--lint --isolated` to the JavaScript or TypeScript
check for built-in lint findings.
Use `check --language terraform --format github` with `terraform` on `PATH`
or `check --language csharp --format github` with `csharpier` on `PATH`.

Add this workflow to the repository you want to check. Replace
`REPLACE_WITH_A_FULL_COMMIT_SHA` with the full SHA of the Codalume revision you
want to use. The example installs from that revision through uv and pins Ruff
in the same isolated environment.

```yaml
name: Codalume
on:
  pull_request:
permissions:
  contents: read
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          persist-credentials: false
      - uses: astral-sh/setup-uv@d0cc045d04ccac9d8b7881df0226f9e82c39688e # v6
        with:
          version: "0.12.15"
          python-version: "3.11"
      - name: Check Python code
        env:
          CODALUME_REF: REPLACE_WITH_A_FULL_COMMIT_SHA
        run: >-
          uvx --no-config
          --from "codalume-cli @ git+https://github.com/Suthankan1/codalume.git@${CODALUME_REF}"
          --with ruff==0.17.6
          codalume check . --isolated --format github
```

This job downloads the pinned tools during setup. The check analyzes the
checkout on the runner using Ruff's defaults, and the workflow log receives
the diagnostics. Omit `--isolated` when you want Ruff to honor the checkout's
configuration. When pinning a Codalume commit from before `--isolated` was
introduced, update the pin to use this example.
[GitHub Actions workflow commands](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands)

### One report for Python and Go

With `gofmt` already on the runner's `PATH`, use this step in the workflow
above. Pin `CODALUME_REF` to a full commit SHA that includes `audit`.

```yaml
- name: Audit Python and Go
  env:
    CODALUME_REF: REPLACE_WITH_A_FULL_COMMIT_SHA
  run: >-
    uvx --no-config
    --from "codalume-cli @ git+https://github.com/Suthankan1/codalume.git@${CODALUME_REF}"
    --with ruff==0.17.6
    codalume audit . --check python --check go --format github
```

The step produces one stream of annotations with repository-relative paths.
The plan runs isolated Ruff lint and Go formatting checks. Use its status
as a gate. Status 1 reports findings and fails the step by default. Status 2
signals an operational error and emits no partial annotations.

### Explicit managed setup and offline checks

To use `setup`, `policy`, and `analyze`, install a development build from an
exact reviewed Codalume commit that provides those commands. Retain the wheel
and its digest from the same build. For the original public Alpha 3 package,
use the [verified GitHub wheel](release.md) with its existing check and audit
commands. Keep every tool version in the CI environment pinned.

Run setup only in a trusted CI job whose policy permits the listed downloads.
The following steps use the CLI from the verified development wheel.

```sh
readiness=0
codalume status . --format json-v1 || readiness=$?
test "$readiness" -eq 0 || test "$readiness" -eq 2 || exit "$readiness"
codalume setup . --language python --yes --format json-v1
codalume setup . --language python --offline --format json-v1
codalume analyze . --policy --format json-v1
```

Initial `status` can return 2 when a required tool is missing. Use it to
review the scope and download sizes, and handle that status explicitly in a
setup step. Run permitted downloads with `--yes` and no terminal input.
Use `--offline` after preparation, or on a separate runner that already has
the current target's verified managed cache. Cache keys should include the
runner platform, architecture, and the exact manifest or build digest.

Use `codalume policy .` to preview a new `.codalume.toml` for review. Commit
the reviewed policy in the project and run `audit . --policy --format github`
with its pinned executables available for annotation output. Audit exits 0
for clean code, 1 for findings, and 2 for an operational failure. Treat
both nonzero statuses as a strict gate when coverage is required.

Unified analysis uses `--format json-v1` for coverage. A partial result has
status 2 and can contain findings from completed scopes. Inspect `outcome`
and `coverage` before treating an empty report as clean. When partial
coverage is allowed, retain and report the missing scopes explicitly.

The [tested workflow](../.github/workflows/ci-onboarding-example.yml) checks
these behaviors against a disposable fixture. Its permissions are limited
to reading repository contents. It verifies a real managed Ruff download,
offline reuse, annotations, and exit statuses without repository secrets.

## VS Code

Put `codalume` and `ruff` on the editor's `PATH`. Add this task to
`.vscode/tasks.json` and run **Tasks: Run Task → Codalume: Check Python**.
Findings link to source locations in the Problems panel.

```json
{
  "version": "2.0.0",
  "tasks": [
    {
      "label": "Codalume: Check Python",
      "type": "process",
      "command": "codalume",
      "args": ["check", ".", "--format", "text"],
      "options": { "cwd": "${workspaceFolder}" },
      "problemMatcher": {
        "owner": "codalume",
        "fileLocation": ["relative", "${workspaceFolder}"],
        "pattern": {
          "regexp": "^(.+?):(\\d+):(\\d+) ([A-Za-z0-9-]+) (.+)$",
          "file": 1,
          "line": 2,
          "column": 3,
          "code": 4,
          "message": 5
        }
      }
    }
  ]
}
```

To check navigation in a disposable workspace, save the task above and create
`src/nested folder/example.py` with these three lines.

```python
# Navigation fixture

import os
```

Run the task with Ruff defaults or a project configuration that enables
`F401`. The task exits 1 and the Problems panel lists the unused import.
Select the finding and press Enter. VS Code should open `example.py` at
line 3, column 8, on `os`.

Verified with desktop VS Code 1.149.0 on arm64 macOS, Codalume at
`6ba588e`, and Ruff 0.17.6. Running the task in a fresh editor profile
produced `F401`. Opening that entry in the Problems table navigated to the
expected file and position.

[VS Code tasks and problem matchers](https://code.visualstudio.com/docs/debugtest/tasks)

### Audit a mixed-language workspace

Put `codalume`, `ruff`, and `gofmt` on the editor's `PATH`. Copy the
[audit task example](examples/vscode-audit-tasks.json) to `.vscode/tasks.json`,
or copy its task entry into the existing task list. Run **Tasks: Run Task →
Codalume: Audit Python and Go**. This uses the built-in task runner and
problem matcher.

The task runs from the workspace root, so the matcher resolves both language
findings to workspace-relative files. Findings exit 1 and appear in Problems.
A clean run exits 0. Operational errors exit 2 and appear in the task
terminal, with no partial findings in Problems.

The example command and matcher were verified with Python and Go findings in
a disposable Git workspace, including paths with spaces. Live navigation
for this mixed-language task remains unverified. In the desktop test, the
editor's process environment could not resolve `codalume` on `PATH`.

## JSON diagnostics

Use `check --format json`, `readability --format json`, or
`audit --format json` to receive a
versioned report on stdout. The [version 1 JSON example](examples/diagnostics-v1.json)
shows a parse error and readability warnings. An automated test compares
the decoded CLI report with this file.

Paths are relative to the selected scan directory and use forward slashes.
Spaces and Unicode are part of the decoded path string. Lines and columns
are positive, 1-based integers. Findings are ordered by path, start line,
start column, code, and message. The example includes two rules at the same
location to show their order.

Columns preserve tool-specific units. See the
[coordinate contract](diagnostic-coordinates.md) for Unicode examples and
the implications for editor navigation.

Exit status 0 returns a report with an empty `diagnostics` array. Status 1
returns a report containing findings. Status 2 reports an operational error
on stderr and leaves stdout empty.
