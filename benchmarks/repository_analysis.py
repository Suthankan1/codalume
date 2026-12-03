"""Measure Codalume on two pinned public projects in disposable local checkouts."""

import argparse
import json
import platform
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

_DJANGO = "bc833e8883db4a333a6485d91637b78c85e2b13b"
_SCRIPT = Path(__file__).resolve()
_MACHINE = "--format=json-v1"


def worker(report: Path, archive: Path, ready: Path, args: list[str]) -> None:
    import resource

    from codalume import tool_process

    original = tool_process.run_tool
    calls: Counter[str] = Counter()
    elapsed: dict[str, float] = defaultdict(float)
    ruff_intervals: list[tuple[float, float]] = []
    lock = threading.Lock()

    def timed(command, **kwargs):
        name = Path(command[0]).name
        if name == "ruff" and command[1] == "check" and not ready.exists():
            ready.touch()
        start = time.perf_counter()
        try:
            return original(command, **kwargs)
        finally:
            end = time.perf_counter()
            with lock:
                calls[name] += 1
                elapsed[name] += end - start
                if name == "ruff":
                    ruff_intervals.append((start, end))

    tool_process.run_tool = timed
    from codalume import managed_artifacts

    class LocalTransfer:
        def __init__(self, source):
            self.source = source

        def getheader(self, field, default=None):
            return str(archive.stat().st_size) if field == "Content-Length" else default

        def read1(self, count):
            return self.source.read1(count)

    def copy_verified(artifact, destination):
        with archive.open("rb") as source:
            managed_artifacts._read_verified(
                LocalTransfer(source), artifact, destination, time.monotonic() + 30
            )

    managed_artifacts._download = copy_verified
    from codalume.cli import app

    try:
        app(args=args, prog_name="codalume")
    finally:
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        report.write_text(
            json.dumps(
                {
                    "peak_cli_bytes": rss if sys.platform == "darwin" else rss * 1024,
                    "tool_calls": calls,
                    "tool_seconds": elapsed,
                    "ruff_active_seconds": interval_duration(ruff_intervals),
                }
            ),
            encoding="utf-8",
        )


def interval_duration(intervals: list[tuple[float, float]]) -> float:
    """Count overlapping parallel tool spans once."""
    previous_end = 0.0
    total = 0.0
    for start, end in sorted(intervals):
        total += max(0, end - max(start, previous_end))
        previous_end = max(end, previous_end)
    return total


def command(report: Path, archive: Path, marker: Path, args: list[str]) -> list[str]:
    return [sys.executable, str(_SCRIPT), "--worker", str(report), str(archive), str(marker), *args]


def measure(
    root: Path, work: Path, env: dict[str, str], archive: Path, args: list[str]
) -> dict[str, object]:
    report = work / "stats.json"
    start = time.perf_counter()
    result = subprocess.run(
        command(report, archive, work / "started", args),
        cwd=root,
        env=env,
        capture_output=True,
        timeout=180,
    )
    seconds = time.perf_counter() - start
    if result.stderr or (result.returncode and not result.stdout):
        raise RuntimeError(f"{root.name} {args!r} failed: {result.stderr.decode(errors='replace')}")
    stats = json.loads(report.read_bytes())
    stats.update(seconds=seconds, status=result.returncode)
    if _MACHINE in args:
        payload = json.loads(result.stdout)["result"]
        stats["outcome"] = payload["outcome"]
        stats["coverage"] = [(row["id"], row["state"]) for row in payload["coverage"]]
        stats["findings"] = len(payload.get("diagnostics", {}).get("diagnostics", []))
    else:
        stats["files"] = len(result.stdout.splitlines())
    return stats


def cancel(root: Path, work: Path, env: dict[str, str], archive: Path) -> dict[str, object]:
    marker = work / "cancel-started"
    args = ["analyze", "--language=python", _MACHINE]
    with subprocess.Popen(
        command(work / "cancel-stats.json", archive, marker, args),
        cwd=root,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as process:
        try:
            deadline = time.monotonic() + 15
            while not marker.exists():
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("The cancellation workload did not start Ruff.")
                time.sleep(0.01)
            start = time.perf_counter()
            process.send_signal(signal.SIGINT)
            stdout, stderr = process.communicate(timeout=35)
            latency = time.perf_counter() - start
        finally:
            if process.poll() is None:
                process.kill()
        outcome = json.loads(stdout)["result"]["outcome"] if stdout else "interrupted"
        if process.returncode not in (2, -signal.SIGINT) or outcome not in {
            "cancelled",
            "interrupted",
        }:
            raise RuntimeError(
                f"Cancellation returned unexpected status {process.returncode}: {stderr!r}"
            )
        return {"seconds": latency, "status": process.returncode, "outcome": outcome}


def main() -> None:
    from scripts.smoke_repositories import CLICK, checkout, git, require_clean

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Approved Ruff archive for this platform")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--click-source", default="https://github.com/pallets/click.git")
    parser.add_argument("--django-source", default="https://github.com/django/django.git")
    args = parser.parse_args()
    if sys.platform not in {"darwin", "linux"} or args.runs < 3:
        parser.error("Use macOS or Linux and run at least three trials.")
    archive = args.archive.resolve(strict=True)
    git_binary = shutil.which("git")
    if git_binary is None:
        parser.error("Git is required.")
    print(platform.platform(), platform.machine(), "Python", platform.python_version())
    from codalume.managed_manifest import load_managed_manifest

    print("Pinned Ruff", load_managed_manifest()["ruff"].version)
    fixtures = (
        ("click", args.click_source, CLICK, "src/click/core.py"),
        ("django", args.django_source, _DJANGO, "django/http/request.py"),
    )
    with tempfile.TemporaryDirectory(prefix="codalume-real-benchmark-") as directory:
        work = Path(directory).resolve()
        safe_bin = work / "bin"
        safe_bin.mkdir()
        (safe_bin / "git").symlink_to(Path(git_binary).resolve())
        for name, url, revision, changed in fixtures:
            root = work / name
            checkout(root, url, revision)
            require_clean(root)
            if not git(root, "ls-files", "--stage", "--", changed).startswith("100644 "):
                raise RuntimeError(f"Unexpected Git mode for {changed}")
            samples: dict[str, list[dict[str, object]]] = defaultdict(list)
            for trial in range(args.runs):
                home = work / f"{name}-cache-{trial}"
                home.mkdir(mode=0o700)
                env = {
                    "HOME": str(home),
                    "XDG_CACHE_HOME": str(home),
                    "PATH": str(safe_bin),
                    "NO_COLOR": "1",
                    "PYTHONUTF8": "1",
                }
                prepare = ["setup", "--language=python", _MACHINE]
                analyze = ["analyze", "--language=python", _MACHINE]
                for label, invocation in (
                    ("cold setup", [*prepare, "--yes"]),
                    ("warm setup", [*prepare, "--offline"]),
                    ("discovery", ["scan"]),
                    ("analysis", analyze),
                ):
                    samples[label].append(measure(root, work, env, archive, invocation))
                require_clean(root)
                git(root, "update-index", "--chmod=+x", "--", changed)
                try:
                    samples["changed scope"].append(
                        measure(root, work, env, archive, [*analyze, "--changed"])
                    )
                finally:
                    git(root, "update-index", "--chmod=-x", "--", changed)
                if name == "django":
                    samples["cancellation"].append(cancel(root, work, env, archive))
                    (work / "cancel-started").unlink()
                require_clean(root)
            for label, trials in samples.items():
                values = [round(float(trial["seconds"]), 4) for trial in trials]
                print(
                    json.dumps(
                        {
                            "fixture": name,
                            "measurement": label,
                            "median_seconds": statistics.median(values),
                            "trials": trials,
                        }
                    )
                )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        worker(*(Path(value) for value in sys.argv[2:5]), sys.argv[5:])
    else:
        main()
