"""Install each built distribution and exercise its read-only audit entry point."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from codalume import __version__

_ROOT = Path(__file__).resolve().parents[1]
_RUFF = "ruff==0.17.6"
_FIXTURE = {
    "nested folder/example.go": b"package demo\nfunc Run(){}\n",
    "nested folder/example.py": 'def run():\n\treturn ("é🚀", missing)\n'.encode(),
}
_EXPECTED = [
    ("nested folder/example.go", "GO001", 2, 1),
    ("nested folder/example.py", "F821", 2, 17),
]


def _one_archive(pattern: str) -> Path:
    paths = sorted((_ROOT / "dist").glob(pattern))
    if len(paths) != 1:
        raise RuntimeError(f"Expected one release archive matching {pattern}, found {len(paths)}.")
    return paths[0]


def _check_archive(archive: Path, root: Path, workspace: Path) -> None:
    environment = root / archive.name
    subprocess.run(["uv", "venv", "--python", sys.executable, str(environment)], check=True)
    bin_dir = environment / ("Scripts" if os.name == "nt" else "bin")
    suffix = ".exe" if os.name == "nt" else ""
    python = bin_dir / f"python{suffix}"
    command = [str(bin_dir / f"codalume{suffix}")]
    subprocess.run(
        ["uv", "pip", "install", "--python", str(python), str(archive), _RUFF],
        check=True,
    )

    env = {**os.environ, "PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", "")}
    version = subprocess.check_output(
        [*command, "--version"], cwd=workspace, env=env, encoding="utf-8", timeout=30
    ).strip()
    if version != f"codalume {__version__}":
        raise RuntimeError(f"{archive.name} reported an unexpected version: {version!r}.")

    result = subprocess.run(
        [*command, "audit", ".", "--check", "python", "--check", "go", "--format", "json-v2"],
        cwd=workspace,
        env=env,
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )
    if result.returncode != 1 or result.stderr:
        raise RuntimeError(f"{archive.name} audit returned {result.returncode}. {result.stderr}")
    report = json.loads(result.stdout)
    observed = [
        (row["path"], row["code"], row["line"], row["column"]) for row in report["diagnostics"]
    ]
    if (report["schema_version"], report["column_encoding"]) != (
        2,
        "utf-16",
    ) or observed != _EXPECTED:
        raise RuntimeError(f"{archive.name} reported unexpected findings: {observed!r}.")

    after = {
        file.relative_to(workspace).as_posix(): file.read_bytes()
        for file in workspace.rglob("*")
        if file.is_file()
    }
    if after != _FIXTURE:
        raise RuntimeError(f"{archive.name} changed the read-only workspace.")
    print(f"{archive.name} installed and reported both expected UTF-16 findings.")


def main() -> None:
    archives = (_one_archive("*.whl"), _one_archive("*.tar.gz"))
    with TemporaryDirectory(prefix="codalume-archive-smoke-") as directory:
        root = Path(directory)
        workspace = root / "workspace"
        for relative, content in _FIXTURE.items():
            path = workspace / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        for archive in archives:
            _check_archive(archive, root, workspace)


if __name__ == "__main__":
    main()
