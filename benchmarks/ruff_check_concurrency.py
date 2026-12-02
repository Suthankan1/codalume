"""Compare bounded stdin checks on disposable Git fixtures. Run with uv and Git."""

import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from pathlib import Path


def run_cli() -> None:
    from codalume import ruff_adapter as ruff
    from codalume.cli import app

    workers = int(sys.argv.pop(2))
    del sys.argv[1]

    def check_files(sources, *, isolated):
        tool = ruff.require_ruff()
        config = ("--isolated",) if isolated else ()
        files = iter(sources.python_files)

        def check(file):
            return ruff.run_ruff(
                tool,
                sources.root,
                file,
                ruff.read_source(sources.root, file),
                "check",
                "--no-fix",
                "--no-fix-only",
                "--output-format",
                "json",
                *config,
            )

        if workers == 1:
            for file in files:
                result = check(file)
                yield from ruff._normalize(file, result.stdout, result.returncode)
            return

        with ThreadPoolExecutor(max_workers=workers) as pool:
            pending = deque()
            for file in islice(files, workers):
                pending.append((file, pool.submit(check, file)))
            try:
                while pending:
                    file, result = pending.popleft()
                    completed = result.result()
                    yield from ruff._normalize(file, completed.stdout, completed.returncode)
                    del completed, result
                    next_file = next(files, None)
                    if next_file is not None:
                        pending.append((next_file, pool.submit(check, next_file)))
            finally:
                for _, result in pending:
                    result.cancel()

    ruff._lint = check_files
    app()


def git(root: Path, *args: str) -> bytes:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return subprocess.check_output(["git", *args], cwd=root, env=env)


def fixture(root: Path, files: int, findings: bool) -> None:
    root.mkdir()
    git(root, "init", "-q", "--template=")
    (root / "ruff.toml").write_text('lint.select = ["F", "I"]\n')
    for i in range(files):
        (root / f"module_{i:04}.py").write_text("import os\n" if findings else f"VALUE = {i}\n")
    git(root, "add", "-f", ".")


def cli(root: Path, width: int, *options: str) -> tuple[float, tuple[int, bytes, bytes]]:
    start = time.perf_counter()
    result = subprocess.run(
        [sys.executable, __file__, "--child", str(width), "check", "--format=json", *options],
        cwd=root,
        capture_output=True,
        check=False,
    )
    return time.perf_counter() - start, (result.returncode, result.stdout, result.stderr)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="codalume-ruff-concurrency-") as directory:
        work = Path(directory)
        for file_count, findings in [(100, False), (500, False), (100, True)]:
            root = work / f"tree-{file_count}-{findings}"
            fixture(root, file_count, findings)
            status = git(root, "status", "--porcelain=v1", "--ignored")
            for options in [(), ("--isolated",)]:
                print(file_count, "findings" if findings else "clean", options, flush=True)
                baseline = cli(root, 1, *options)[1]
                assert baseline[0] == int(findings), baseline
                assert len(json.loads(baseline[1])["diagnostics"]) == (
                    file_count if findings else 0
                )
                samples = {w: [] for w in (1, 2, 4, 8)}
                for widths in [(1, 2, 4, 8), (8, 4, 2, 1), (2, 8, 1, 4)]:
                    for width in widths:
                        duration, result = cli(root, width, *options)
                        assert result == baseline, result
                        samples[width].append(duration)
                print({w: round(statistics.median(ts), 3) for w, ts in samples.items()}, flush=True)
            git(root, "diff", "--exit-code")
            assert git(root, "status", "--porcelain=v1", "--ignored") == status


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        run_cli()
    else:
        main()
