"""Run Ruff on local source snapshots and normalize its diagnostics."""

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from codalume.discovery import SourceTree, executable
from codalume.source_io import read_source


class RuffError(Exception):
    """Ruff was unavailable or failed to perform the requested operation."""


@dataclass(frozen=True)
class Diagnostic:
    path: str
    line: int
    column: int
    end_line: int
    end_column: int
    code: str
    message: str
    severity: str


def require_ruff() -> str:
    tool = executable("ruff")
    if tool is None:
        raise RuffError("Ruff is required. Install Ruff and put its executable on PATH.")
    return tool


def run_ruff(
    tool: str, root: Path, file: Path, content: bytes, *arguments: str
) -> subprocess.CompletedProcess[bytes]:
    # Ruff has environment settings for an output file and a cache directory.
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("RUFF_")}
    try:
        result = subprocess.run(
            [
                tool,
                *arguments,
                "--color",
                "never",
                "--no-cache",
                "--force-exclude",
                "--stdin-filename",
                str(root / file),
                "-",
            ],
            input=content,
            cwd=root,
            env=env,
            capture_output=True,
            timeout=30,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuffError(f"Ruff timed out on {file.as_posix()!r}.") from exc
    except (OSError, ValueError) as exc:
        raise RuffError(f"Could not run Ruff: {exc}") from exc
    if result.returncode not in (0, 1):
        lines = result.stderr.decode("utf-8", errors="replace").strip().splitlines()
        detail = " ".join(line.strip() for line in lines[:2])[:400]
        raise RuffError(
            f"Ruff failed on {file.as_posix()!r} (exit {result.returncode}): {detail!r}"
        )
    return result


def _location(item: object) -> tuple[int, int]:
    if isinstance(item, dict):
        row, column = item.get("row"), item.get("column")
        if type(row) is int and row > 0 and type(column) is int and column > 0:
            return row, column
    raise ValueError("invalid location")


def _normalize(file: Path, output: bytes, status: int) -> list[Diagnostic]:
    try:
        items = json.loads(output)
        if not isinstance(items, list) or bool(items) != bool(status):
            raise ValueError("invalid diagnostics or exit code")
        diagnostics = []
        for item in items:
            line, column = _location(item["location"])
            end_line, end_column = _location(item["end_location"])
            code, message = item["code"], item["message"]
            severity = item.get("severity", "error")
            if not all(isinstance(value, str) for value in (code, message, severity)):
                raise ValueError("invalid diagnostic fields")
            diagnostics.append(
                Diagnostic(
                    file.as_posix(), line, column, end_line, end_column, code, message, severity
                )
            )
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise RuffError(f"Ruff returned invalid JSON diagnostics for {file.as_posix()!r}.") from exc
    return diagnostics


def lint(sources: SourceTree) -> list[Diagnostic]:
    tool = require_ruff()
    diagnostics = []
    for file in sources.python_files:
        content = read_source(sources.root, file)
        result = run_ruff(
            tool,
            sources.root,
            file,
            content,
            "check",
            "--no-fix",
            "--no-fix-only",
            "--output-format",
            "json",
        )
        diagnostics.extend(_normalize(file, result.stdout, result.returncode))
    return sorted(diagnostics, key=lambda d: (d.path, d.line, d.column, d.code, d.message))
