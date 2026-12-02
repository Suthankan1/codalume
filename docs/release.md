# Local alpha verification

Build the candidate from a clean checkout of the commit to be tested. Record
the full commit SHA alongside the generated archive checksums.

```bash
git rev-parse HEAD
uv lock --check
uv sync --locked --all-groups
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
uv build
```

Install and run the wheel in an isolated tool environment. Use the fully
qualified wheel path when checking a different project.

```bash
wheel="$PWD/dist/codalume_cli-0.1.0a1-py3-none-any.whl"
uvx --no-config --from "$wheel" codalume --version
uvx --no-config --from "$wheel" --with ruff==0.17.6 codalume check src --format json
```

In a disposable checkout, check that `scan` lists only expected files. Check
that findings return status 1 and an operational error returns status 2.
Preview formatting and safe fixes, compare the working tree with the original,
then exercise an explicit write on Linux or macOS. Run the adapter checks
with the local executables listed in the [support table](../README.md#language-support).

Record the verified Python and tool versions, test totals, the exact GitHub CI
run, and both archive checksums. See the [changelog](../CHANGELOG.md) for the
candidate's scope.
