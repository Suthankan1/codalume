"""Build and compare a disposable standalone CLI and the Python wheel."""

import argparse
import difflib
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import sysconfig
import time
from pathlib import Path
from tempfile import TemporaryDirectory

_ROOT = Path(__file__).resolve().parents[1]
_INSTALLER = "pyinstaller==6.22.3"
_EXE = ".exe" if os.name == "nt" else ""
_SOURCE = 'def sample():\n    value = "é🚀"\n    return value\n'.encode()


def _run(*args: str | Path) -> None:
    subprocess.run(args, cwd=_ROOT, check=True, timeout=180)


def _build(work: Path, mode: str) -> tuple[Path, Path]:
    wheel_dir = work / "wheels"
    constraints = work / "constraints.txt"
    _run("uv", "build", "--wheel", "--out-dir", wheel_dir)
    (wheel,) = wheel_dir.glob("*.whl")
    _run(
        "uv",
        "export",
        "--locked",
        "--no-dev",
        "--no-emit-project",
        "--no-hashes",
        "--quiet",
        "--output-file",
        constraints,
    )

    wheel_env = work / "wheel-env"
    commands = wheel_env / ("Scripts" if os.name == "nt" else "bin")
    _run("uv", "venv", "--python", sys.executable, wheel_env)
    _run(
        "uv",
        "pip",
        "install",
        "--python",
        commands / f"python{_EXE}",
        "--constraint",
        constraints,
        wheel,
    )
    dist = work / "dist"
    _run(
        "uv",
        "tool",
        "run",
        "--python",
        sys.executable,
        "--constraints",
        constraints,
        "--with",
        wheel,
        "--from",
        _INSTALLER,
        "pyinstaller",
        f"--{mode}",
        "--noupx",
        "--recursive-copy-metadata",
        "codalume-cli",
        "--collect-data",
        "codalume",
        "--log-level",
        "WARN",
        "--name",
        "codalume",
        "--distpath",
        dist,
        "--workpath",
        work / "build",
        "--specpath",
        work,
        _ROOT / "scripts" / "standalone_entry.py",
    )
    executable_dir = dist / "codalume" if mode == "onedir" else dist
    shutil.copyfile(_ROOT / "LICENSE", executable_dir / "LICENSE-Codalume.txt")
    python_licenses = (
        Path(sysconfig.get_path("stdlib")) / "LICENSE.txt",
        Path(sys.base_prefix) / "LICENSE.txt",
        Path(sys.base_prefix) / "LICENSE",
    )
    for license_file in python_licenses:
        if license_file.is_file():
            shutil.copyfile(license_file, executable_dir / "LICENSE-CPython.txt")
            break
    else:
        raise RuntimeError("The build interpreter must include its CPython license.")
    return executable_dir / f"codalume{_EXE}", commands / f"codalume{_EXE}"


def _invoke(
    executable: Path, args: list[str], workspace: Path, environment: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [executable, *args],
        cwd=workspace,
        env=environment,
        capture_output=True,
        encoding="utf-8",
        timeout=30,
    )


def _compare(packaged: Path, wheel: Path, workspace: Path, environment: dict[str, str]) -> None:
    source = workspace / "example source.py"
    source.write_bytes(_SOURCE)
    report_args = ["readability", ".", "--format=json-v2"]
    cases = (
        (["--help"], 0),
        (["--version"], 0),
        ([*report_args, "--max-function-lines=3"], 0),
        ([*report_args, "--max-function-lines=1"], 1),
        ([*report_args, "--max-function-lines=0"], 2),
    )
    for args, expected_code in cases:
        packaged_result = _invoke(packaged, args, workspace, environment)
        wheel_result = _invoke(wheel, args, workspace, environment)
        if not (packaged_result.returncode == wheel_result.returncode == expected_code):
            raise RuntimeError(
                f"Exit status mismatch for {args}: "
                f"bundle {packaged_result.returncode}, wheel {wheel_result.returncode}. "
                f"{packaged_result.stderr} {wheel_result.stderr}"
            )
        for stream in ("stdout", "stderr"):
            wheel_output = getattr(wheel_result, stream)
            bundle_output = getattr(packaged_result, stream)
            if os.name == "nt":
                # The Windows launchers may display the executable suffix differently.
                wheel_output = wheel_output.replace("codalume.exe", "codalume")
                bundle_output = bundle_output.replace("codalume.exe", "codalume")
            if bundle_output != wheel_output:
                difference = "\n".join(
                    difflib.unified_diff(
                        wheel_output.splitlines(),
                        bundle_output.splitlines(),
                        fromfile=f"wheel {stream}",
                        tofile=f"bundle {stream}",
                        lineterm="",
                    )
                )
                raise RuntimeError(f"Output mismatch for {args}.\n{difference}")
        if expected_code == 1:
            report = json.loads(packaged_result.stdout)
            (finding,) = report["diagnostics"]
            if (report["schema_version"], report["column_encoding"], finding["code"]) != (
                2,
                "utf-16",
                "PY001",
            ):
                raise RuntimeError("Unexpected structured readability finding.")
        if expected_code == 2 and packaged_result.stdout:
            raise RuntimeError("A failed command emitted diagnostic stdout.")
    if list(workspace.iterdir()) != [source] or source.read_bytes() != _SOURCE:
        raise RuntimeError("A read-only command changed the fixture workspace.")


def _startup(executable: Path, workspace: Path, environment: dict[str, str]) -> float:
    samples = []
    for _ in range(5):
        start = time.perf_counter()
        result = _invoke(executable, ["--version"], workspace, environment)
        result.check_returncode()
        samples.append((time.perf_counter() - start) * 1_000)
    return statistics.median(samples)


def _cancel(executable: Path, workspace: Path, environment: dict[str, str]) -> float:
    # A long local read-only workload keeps this process live without an external formatter.
    for index in range(2_000):
        (workspace / f"source-{index}.py").write_bytes(_SOURCE)
    with subprocess.Popen(
        [executable, "readability", ".", "--max-function-lines=1"],
        cwd=workspace,
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as process:
        try:
            process.wait(timeout=0.05)
        except subprocess.TimeoutExpired:
            start = time.perf_counter()
            process.terminate()
            process.wait(timeout=3)
            return (time.perf_counter() - start) * 1_000
        finally:
            if process.poll() is None:
                process.kill()
        raise RuntimeError("The cancellation workload completed before termination.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("onedir", "onefile"), default="onedir")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="codalume-bundle-") as directory:
        work = Path(directory)
        packaged, wheel = _build(work, args.mode)
        workspace = work / "fixture"
        workspace.mkdir()
        empty_path = work / "empty-path"
        empty_path.mkdir()
        env = {key: value for key, value in os.environ.items() if not key.startswith("PYTHON")}
        env.update(
            PATH=str(empty_path), NO_COLOR="1", TERM="dumb", PYTHONUTF8="1", TYPER_USE_RICH="0"
        )
        _compare(packaged, wheel, workspace, env)
        print(f"{platform.system()} {platform.machine()} CPython {platform.python_version()}")
        print(f"{args.mode}: help, version, JSON v2, statuses 0/1/2 and read-only checks passed")
        bundle_size = sum(
            file.stat().st_size
            for file in (work / "dist").rglob("*")
            if file.is_file() and not file.is_symlink()
        )
        print(f"{args.mode}: {bundle_size} bytes, {_startup(packaged, workspace, env):.1f} ms")
        print(f"wheel startup: {_startup(wheel, workspace, env):.1f} ms (median of five runs)")
        if args.mode == "onedir":
            print(f"direct process termination: {_cancel(packaged, workspace, env):.1f} ms")


if __name__ == "__main__":
    main()
