# Ruff check concurrency study

Run the comparison from the repository root with Git on PATH and Ruff from
the lockfile.

```sh
uv sync --locked --all-groups
uv run --locked python benchmarks/ruff_check_concurrency.py
```

The script creates disposable Git trees with small Python files. Each timed
sample starts a fresh CLI process, discovers files, and captures a JSON
report. The serial path mirrors the baseline adapter. The prototype starts one
Ruff invocation per file through the same source reader and tool runner.
It schedules up to a fixed number of files and consumes results in
discovery order. Samples use the same fixtures and vary the order of worker
counts. The script compares exit status, stdout, and stderr with the serial
result and checks the fixture's Git state after each run.

## Measurements

Baseline `6ba588ef906a43ee977b3484fd92d146571c1ee3` on arm64 macOS
27.2.1, Python 3.14.6, and Ruff 0.17.6. Each value is the median of three
wall-time samples in seconds.

| Fixture | Configuration | Serial | 2 workers | 4 workers | 8 workers |
| --- | --- | ---: | ---: | ---: | ---: |
| 100 clean files | Native | 1.166 | 0.746 | 0.440 | 0.326 |
| 100 clean files | Isolated | 1.046 | 0.717 | 0.440 | 0.450 |
| 500 clean files | Native | 4.089 | 2.887 | 1.471 | 1.011 |
| 500 clean files | Isolated | 3.976 | 2.414 | 1.628 | 1.006 |
| 100 files with one finding each | Native | 1.190 | 0.651 | 0.393 | 0.298 |
| 100 files with one finding each | Isolated | 0.901 | 0.534 | 0.346 | 0.280 |

All measured stdout, stderr, and exit statuses matched the serial runs.
Four workers improved the 500-file runs by 2.8× (native) and 2.4×
(isolated). Eight workers were faster on larger fixtures in this run, with
a higher ceiling on simultaneous processes and retained bytes.

## Multi-file Ruff invocation

A disposable probe with Ruff 0.17.6 compared three ways of invoking
`ruff check`. The fixture contained a clean file named `a file.py`, an
excluded file, and two files under a nested configuration that inherited
the root configuration and ignored F401 for one file.

- Passing four file paths with `--force-exclude` diagnosed only the
  unignored nested file. Ruff opened those paths itself, outside
  Codalume's guarded read and 8 MiB limit.
- Passing snapshot bytes with an unused import and
  `--stdin-filename "a file.py" -` diagnosed the supplied bytes, despite the
  clean file on disk.
- Adding a second `-` still produced diagnostics for the same named
  snapshot. There was no way to attach another path to another stream.

Mirroring snapshots into a temporary tree and passing those paths would
change the filenames Ruff uses for configuration discovery. Preserving
native behavior would require reproducing the selected working tree, its
nested and inherited configuration, user-level defaults, and exclusions.
The probe found no CLI batch mode that preserves the full contract.
[Ruff configuration and CLI reference](https://docs.astral.sh/ruff/configuration/)

## Recommended design

Try bounded parallel stdin checks with a ceiling of four workers for
`check` only. The per-file runner, path validation, real filenames, and
config behavior can stay shared with the serial path. Each worker reads
at most one 8 MiB snapshot and launches at most one Ruff child at a time.
A four-item window therefore allows up to 32 MiB of input snapshots before
temporary input copies and interpreter overhead. The existing 32 MiB stdout
and 1 MiB stderr limits allow up to 132 MiB of captured bytes across four
slots. These figures describe explicit byte limits. Native process memory,
Python object overhead, and temporary files growing between poll intervals
need separate measurement.

Consume results in source order and keep the existing aggregate diagnostic
limits. Bound the number of submitted tasks, including completed tasks
waiting for earlier results. On a tool error or report-limit error, close
the iterator, cancel work that has not started, and wait for work already
running under the existing deadlines. This preserves the first error in
discovery order and empty stdout on operational failures. A slow early
file can hold up a later result. Keep that behavior predictable rather
than surfacing whichever error wins the race.

The benchmark uses small homogeneous files on one host. Before adopting a
worker count, verify resource and cleanup behavior with large inputs,
diagnostic-heavy fixtures, and a realistic repository. The prototype is
confined to this benchmark script.
