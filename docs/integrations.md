# CI and editor integration

Codalume can report Python findings to GitHub Actions or VS Code. GitHub
annotations also support Go formatting findings. Both examples run read-only
checks and leave formatting or fixes to an explicit CLI command.

## GitHub Actions

Run `check` or `readability` with `--format github` to attach findings to
files and lines. For a nested scan in a Git working tree, the annotation paths
are relative to the repository root. A clean run exits 0, findings exit 1,
and operational errors exit 2. GitHub displays annotations in the workflow
and may display them in the pull request.
Use `check --language go --format github` to annotate Go formatting findings on
a runner with `gofmt` on `PATH`.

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

[VS Code tasks and problem matchers](https://code.visualstudio.com/docs/debugtest/tasks)
