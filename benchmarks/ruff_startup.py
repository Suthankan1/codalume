"""Measure the installed CLI on disposable Python repositories."""

import argparse
import atexit
import json
import os
import platform
import pstats
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

ENTRY = "from codalume.cli import app\napp()\n"


def profile_cli() -> None:
    from codalume.cli import app

    children: Counter[str] = Counter()

    def count(event: str, args: tuple) -> None:
        if event == "subprocess.Popen":
            children[Path(args[0]).stem] += 1

    sys.addaudithook(count)
    atexit.register(lambda: print(json.dumps(children), file=sys.stderr))
    del sys.argv[1]
    app()


def measure(files: int, runs: int, work: Path) -> None:
    root = work / f"repo-{files}"
    root.mkdir()
    git_env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    git_env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    subprocess.run(["git", "init", "--quiet", "--template="], cwd=root, env=git_env, check=True)
    (root / "ruff.toml").write_text('lint.select = ["F", "I"]\n', encoding="utf-8")
    for index in range(files):
        (root / f"module_{index:04}.py").write_text(f"VALUE = {index}\n", encoding="utf-8")
    # Tracking the fixture makes discovery independent of the user's global Git ignores.
    subprocess.run(["git", "add", "--force", "."], cwd=root, env=git_env, check=True)
    profile = work / "sample.prof"
    for command in (["scan"], ["check", "--isolated"], ["check"]):
        samples = []
        for _ in range(runs):
            start = time.perf_counter()
            result = subprocess.run(
                [sys.executable, "-c", ENTRY, *command], cwd=root, capture_output=True, check=True
            )
            samples.append(time.perf_counter() - start)
            if command == ["scan"] and len(result.stdout.splitlines()) != files:
                raise RuntimeError("Scan returned an unexpected file count")
        profiled = subprocess.run(
            [sys.executable, "-m", "cProfile", "-o", profile, __file__, "--profile-cli", *command],
            cwd=root,
            capture_output=True,
            check=True,
        )
        children = json.loads(profiled.stderr)
        print(f"\n{files} files | {' '.join(command)} | children {children}")
        print(f"wall seconds {samples} | median {statistics.median(samples):.3f}")
        pstats.Stats(str(profile)).strip_dirs().sort_stats("cumulative").print_stats(
            r"(run_tool|read_source|subprocess.py:.*\(wait\)|discovery.py:.*\(discover\))"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--files", type=int, nargs="+", default=[100, 500])
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    if args.runs < 3 or min(args.files) < 1 or len(set(args.files)) != len(args.files):
        parser.error("Use at least three runs and distinct positive file counts.")
    print(platform.platform(), platform.machine(), "Python", platform.python_version())
    print(subprocess.check_output(["ruff", "--version"], text=True).strip())
    with tempfile.TemporaryDirectory(prefix="codalume-benchmark-") as directory:
        for files in args.files:
            measure(files, args.runs, Path(directory))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--profile-cli"]:
        profile_cli()
    else:
        main()
