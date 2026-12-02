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
