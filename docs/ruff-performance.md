# Ruff check performance

From the repository root, run the opt-in benchmark with Git on PATH.

```sh
uv sync --locked --all-groups
uv run --locked python benchmarks/ruff_startup.py
```

The benchmark creates disposable Git repositories containing 100 and 500
tracked Python modules. Each module contains one integer assignment. The
root Ruff configuration enables the F and I rules. Use `--files 100 500 1000`
to include a larger repository or `--runs 5` to take more samples.

Each wall-time sample starts a fresh Python interpreter, invokes the installed
Codalume CLI entry point in the fixture, and captures its output. Times include
Python startup, discovery, and reporting. Fixture creation and profiling are
outside the timing window. The script checks that each command exits cleanly
and that scan lists the expected file count.

For each command, one additional run counts direct subprocess launches by
executable and prints cumulative cProfile times for discovery, source reads,
the shared tool runner, and subprocess waits. These times can overlap. The
benchmark runs manually and has no CI timing threshold.

## Serial baseline

Measured at Codalume `6ba588ef906a43ee977b3484fd92d146571c1ee3` on
arm64 macOS 27.2.1, Python 3.14.6, and Ruff 0.17.6. Each duration is the
median of three runs in seconds. Every profiled command launched Git twice.

| Files | Scan | Check isolated | Check native | Ruff launches per check |
| ---: | ---: | ---: | ---: | ---: |
| 100 | 0.112 | 0.875 | 1.059 | 100 |
| 500 | 0.114 | 4.152 | 4.726 | 500 |

On the 500-file native profile, the shared tool runner accounted for 4.180 s
of 4.535 s, including 3.282 s in subprocess waits. Discovery took 0.032 s
and the 500 source reads took 0.081 s. The isolated profile spent 3.693 s
of 4.008 s in the runner. Waiting includes Ruff's work and operating-system
scheduling. The profile does not separately measure executable startup.
These small, clean modules characterize per-file overhead. Projects with
larger files or many diagnostics can have a different cost distribution.

## Verification after enabling four workers

The serial revision was `64f7f1d365eb792dfc63cb94efd75caa092d9c19`.
The parallel revision was `d3f02662204f1d71da7f82686cfde515656f25aa`,
whose source tree matched its merge into main at `3ab317a`. Both used the
same arm64 macOS 27.2.1 host, Python 3.14.6, and Ruff 0.17.6. Each value
is the median of three trials. The trials alternate revisions, start a
fresh CLI process, and compare status and the exact JSON and stderr bytes.
To rerun the synthetic startup benchmark, check out each revision in a
separate worktree and run the commands at the top of this page.

| Fixture | Mode | Serial (s) | Parallel (s) |
| --- | --- | ---: | ---: |
| 100 clean modules | Native | 0.999 | 0.369 |
| 100 clean modules | Isolated | 1.201 | 0.380 |
| 500 clean modules | Native | 5.235 | 1.359 |
| 500 clean modules | Isolated | 6.041 | 2.124 |
| Click `src` at `00fadb8904387158ce6e9aa1573be770446895c1` | Isolated | 0.319 | 0.191 |

The JSON reports and exit statuses matched. Every fixture retained its
Git state, including ignored files. The synthetic files match the
startup benchmark. Click uses the pinned public revision in the
[release smoke procedure](release.md#pinned-public-repository-smoke-checks).

Separate instrumented runs counted Ruff subprocess lifetimes from launch
through context exit and staging handles from open through context exit.
The 500-file runs launched 500 Ruff children in both versions. The
observed peak rose from one simultaneous child to four, and from three
open staging handles to twelve. In the native sample, peak CLI RSS
rose from 34.1 MiB to 36.5 MiB. That measurement excludes Ruff's RSS.
Click launched 17 children in both versions. Sampling open staging sizes
at process and file lifecycle transitions found a peak of about 138 KiB
serial and 160 KiB parallel. This sampling can miss intermediate growth.
Both versions released all observed children and staging handles.

Ruff process startup remains a cost per source. A slow early file can
hold up collection of later results because findings and errors use
source order. The regression suite verifies the four-worker window and
staging cleanup without asserting wall time or RSS.
