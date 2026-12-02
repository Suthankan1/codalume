# Local alpha verification

Build from a clean checkout of the candidate commit. The alpha suffix
identifies the local candidate. In the verification record, include the
full commit SHA, the Actions run for that SHA, and both archive checksums.

```bash
git rev-parse HEAD
uv lock --check
uv sync --locked --all-groups
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
uv build
```

Install the wheel and source distribution in isolated tool environments.
Use absolute archive paths when checking another project.

```bash
wheel="$PWD/dist/codalume_cli-0.1.0a2-py3-none-any.whl"
sdist="$PWD/dist/codalume_cli-0.1.0a2.tar.gz"
shasum -a 256 "$wheel" "$sdist"
uvx --no-config --from "$wheel" codalume --version
uvx --no-config --from "$wheel" --with ruff==0.17.6 codalume check src --format json
uvx --no-config --from "$sdist" codalume --version
uvx --no-config --from "$sdist" --with ruff==0.17.6 codalume check src --format json
```

In a disposable checkout, check that `scan` lists only expected files. Check
that findings return status 1 and an operational error returns status 2.
Preview formatting and safe fixes, compare the working tree with the original,
then exercise an explicit write on Linux or macOS. Run the adapter checks
with the local executables listed in the [support table](../README.md#language-support).

Record the verified Python and tool versions and the test totals. See the
[changelog](../CHANGELOG.md) for the candidate's scope.

## Verified local candidate

The local `0.1.0a2` candidate was rebuilt from clean main revision
`6c1546faf199448db6a7f3a39cca746384fb8b66`. Its
[exact CI](https://github.com/Suthankan1/codalume/actions/runs/46967572437)
passed on Linux, macOS, Windows, and the Linux Python 3.15 compatibility job.

| Archive | SHA-256 |
| --- | --- |
| `codalume_cli-0.1.0a2-py3-none-any.whl` | `cdb15edfce79fef86d068d5100c610a8af3decb012da24e919f899822c06e617` |
| `codalume_cli-0.1.0a2.tar.gz` | `83f4498809b9c6e3da61424943f242cdae660ac9522e0d1b0d6996db864dbfa7` |

A second build reproduced both archives byte for byte. The locked suite
passed 251 tests without skips on each of CPython 3.11.18, 3.12.14, 3.13.5,
3.14.7, and 3.15.2 on arm64 macOS 27.2.1. Local tools included uv 0.12.15,
Ruff 0.17.6, Go and gofmt 1.26.0, Biome 2.6.9, Google Java Format 2.0.0,
Terraform 1.16.3, and CSharpier 1.4.2. The optional Go helper was built from
the candidate source with network acquisition disabled.

Each archive was installed in an independent offline uv tool environment.
Both passed an ordinary-directory audit and a mixed-language Git audit
with JSON diagnostics and GitHub annotations. The smoke check verified
doctor availability, discovery, all seven formatter previews and guarded
writes, safe Ruff fixes, Go parameter counts, span and nesting, and exit
statuses 0, 1, and 2. Source bytes and Git status were checked before the
explicit write tests. Lock freshness, Ruff, gofmt, actionlint, Go helper
tests, and CLI help and version also passed.

The archives are for local candidate verification.

## Pinned public repository smoke checks

With Git and the Go toolchain on PATH, run the opt-in smoke procedure from
the Codalume checkout.

```sh
uv sync --locked --all-groups
uv run --locked python scripts/smoke_repositories.py
```

The script fetches the exact revisions below into temporary Git working
trees and creates a separate two-file Python and Go fixture. Only fixture
acquisition needs network access. The commands exercise Codalume, Ruff, and
gofmt without building the external projects or running their scripts.
Every fixture must have an empty Git status before and after the checks,
including untracked and ignored files.

Verified on arm64 macOS 27.2.1 with Python 3.14.6, Codalume at `6ba588e`,
Ruff 0.17.6, and gofmt from Go 1.26.0.

| Fixture | Commands and observed exit statuses |
| --- | --- |
| [Click at 00fadb8](https://github.com/pallets/click/tree/00fadb8904387158ce6e9aa1573be770446895c1) | Scan listed 62 files (0). Isolated lint on `src` found issues (1). Isolated format preview on `src` was clean (0). |
| [Cobra at 8607918](https://github.com/spf13/cobra/tree/860791844ed3a2e544a9b9bbbcb14144a948ad20) | Scan listed 36 files (0). Go format preview was clean (0). |
| Mixed fixture | Scan listed both files (0). Python lint, Go check, and Go diff each reported a finding or proposal (1). Scanning a missing directory returned an operational error (2). |
