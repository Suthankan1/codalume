# Repository analysis benchmark

Run the opt-in benchmark from the Codalume repository using Git and the
approved Ruff archive for your local macOS or Linux architecture. Select the
archive named by the [bundled tool manifest](../src/codalume/managed_artifacts_v1.json).

```sh
uv run --locked python -m benchmarks.repository_analysis /path/to/ruff-archive --runs 3
```

The benchmark fetches disposable shallow checkouts of Click at
`00fadb8904387158ce6e9aa1573be770446895c1` and Django at
`bc833e8883db4a333a6485d91637b78c85e2b13b`. Pass `--click-source` and
`--django-source` to reuse local copies of those exact commits. The driver
still creates its own disposable worktrees. Click is BSD-3-Clause and Django
uses the BSD 3-clause license. [Click revision](https://github.com/pallets/click/tree/00fadb8904387158ce6e9aa1573be770446895c1) · [Django revision](https://github.com/django/django/tree/bc833e8883db4a333a6485d91637b78c85e2b13b)

Each trial begins with an empty managed cache. Cold setup measures a verified
archive read, extraction, publication, and the first version probe. The input
comes from a local archive so the measurement excludes network and server
latency. Warm setup verifies the same cached tool offline. Discovery counts
all supported source types. Analysis measures Python lint and readability.
Changed-file analysis stages a mode-only change on one tracked Python file,
then restores the index. The benchmark checks Git cleanliness, including
ignored paths, before and after these operations. The engine reads sources
locally and does not write or upload them.

The output records elapsed seconds, peak CLI RSS, exit status, analyzed
scopes, findings, and combined Git and Ruff subprocess times by executable.
The Ruff active column counts overlapping child invocations once. This still
includes launcher and process-runner overhead. The rest of the wall time
includes discovery, AST analysis, startup, report rendering, and any waiting
outside Ruff calls. CLI RSS excludes memory in child processes.

## Baseline

Three trials per measurement on macOS 27.2.1 arm64 with CPython 3.14.6,
Ruff 0.17.6, and Codalume revision `036a3699e41f93ee4c618f5bacbf111bb5a996bd`.
Values are medians. Timings are observations from this host with concurrent
development activity, with no CI threshold.

| Fixture | Measurement | Wall time (s) | Ruff active (s) | Peak CLI RSS (MiB) |
| --- | --- | ---: | ---: | ---: |
| Click | Cold setup | 0.783 | 0.371 | 44.2 |
| Click | Warm setup | 0.233 | 0 | 42.1 |
| Click | Discovery | 0.480 | 0 | 41.5 |
| Click | Full Python analysis | 1.136 | 0.397 | 55.5 |
| Click | One changed Python file | 0.483 | 0.058 | 50.6 |
| Django | Cold setup | 0.977 | 0.451 | 49.5 |
| Django | Warm setup | 0.760 | 0 | 48.5 |
| Django | Discovery | 0.462 | 0 | 46.3 |
| Django | Full Python analysis | 15.105 | 10.684 | 108.1 |
| Django | One changed Python file | 0.280 | 0.021 | 41.9 |
| Django | Cancel during first Ruff check | 0.026 | | |

Click discovery listed 62 files, and Django discovery listed 2,865. Full
and changed analysis completed both Python scopes and reported 188 and 25
findings on Click, and 8,636 and 17 on Django. Setup and discovery exited 0.
All analysis runs exited 1 for findings. The three Django cancellation
runs exited 2 with a `cancelled` result. Non-Python analysis and child-process
RSS were outside the measurement. Statuses, scope completion, and counts
matched across an initial run and the final run with explicit Git timing and
overlap accounting.
