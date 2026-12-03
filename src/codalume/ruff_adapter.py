"""Run Ruff on local source snapshots and normalize its diagnostics."""

import json
import os
import subprocess
from collections import deque
from collections.abc import Generator, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from itertools import islice
from pathlib import Path

from codalume.coordinates import decode_snapshot, utf16_diagnostics
from codalume.diagnostics import Diagnostic, sorted_diagnostics
from codalume.discovery import SourceTree, executable
from codalume.source_edit import EditProposals, SourceChange
from codalume.source_io import MAX_SOURCE_BYTES, read_snapshot, read_source
from codalume.tool_process import ToolOutputError, run_tool

RUFF_EXECUTABLE = "ruff"
_CHECK_WORKERS = 4


class RuffError(Exception):
    """Ruff was unavailable or failed to perform the requested operation."""


def require_ruff() -> str:
    tool = executable(RUFF_EXECUTABLE)
    if tool is None:
        raise RuffError("Ruff is required. Install Ruff and put its executable on PATH.")
    return tool


def _ruff_path(executable_path: Path | None) -> str:
    if executable_path is None:
        return require_ruff()
    if not executable_path.is_absolute():
        raise RuffError("The selected Ruff executable must have an absolute path.")
    return str(executable_path)


def _run(
    tool: str, root: Path, file: Path, *arguments: str, content: bytes | None = None
) -> subprocess.CompletedProcess[bytes]:
    # Ruff has environment settings for an output file and a cache directory.
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("RUFF_")}
    try:
        result = run_tool(
            [tool, *arguments, "--color", "never", "--no-cache"],
            content=content,
            cwd=root,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuffError(f"Ruff timed out on {file.as_posix()!r}.") from exc
    except ToolOutputError as exc:
        raise RuffError(f"Ruff failed on {file.as_posix()!r}: {exc}") from exc
    except (OSError, ValueError) as exc:
        raise RuffError(f"Could not run Ruff: {exc}") from exc
    if result.returncode not in (0, 1):
        lines = result.stderr.decode("utf-8", errors="replace").strip().splitlines()
        detail = " ".join(line.strip() for line in lines[:2])[:400]
        raise RuffError(
            f"Ruff failed on {file.as_posix()!r} (exit {result.returncode}): {detail!r}"
        )
    return result


def run_ruff(
    tool: str, root: Path, file: Path, content: bytes, *arguments: str
) -> subprocess.CompletedProcess[bytes]:
    return _run(
        tool,
        root,
        file,
        *arguments,
        "--force-exclude",
        "--stdin-filename",
        str(root / file),
        "-",
        content=content,
    )


def _verify_fix_safety(tool: str, root: Path, file: Path) -> None:
    result = _run(
        tool, root, file, "check", "--show-settings", "--no-force-exclude", str(root / file)
    )
    if b"linter.safety_table.forced_safe = []" not in result.stdout.splitlines():
        raise RuffError(
            f"Could not verify default Ruff fix safety for {file.as_posix()!r}. "
            "Use Ruff 0.17.6 and remove any lint.extend-safe-fixes settings in scope."
        )


def propose_changes(
    sources: SourceTree,
    *,
    lint_fixes: bool,
    isolated: bool = False,
    executable_path: Path | None = None,
    format_after_fixes: bool = False,
) -> list[SourceChange]:
    files = sources.python_files
    if not files:
        return []
    tool = _ruff_path(executable_path)
    proposals = EditProposals()
    config = ("--isolated",) if isolated else ()
    for file in files:
        before = read_snapshot(sources.root, file)
        if lint_fixes:
            if not isolated:
                _verify_fix_safety(tool, sources.root, file)
            result = run_ruff(
                tool,
                sources.root,
                file,
                before.content,
                "check",
                "--fix",
                "--fix-only",
                "--no-unsafe-fixes",
                "--no-show-fixes",
                *config,
            )
        else:
            result = run_ruff(tool, sources.root, file, before.content, "format", *config)
        if result.returncode:
            raise RuffError(f"Ruff could not propose changes for {file.as_posix()!r}.")
        content = result.stdout
        if content != before.content and lint_fixes and not isolated:
            _verify_fix_safety(tool, sources.root, file)
        if lint_fixes and format_after_fixes:
            if len(content) > MAX_SOURCE_BYTES:
                raise RuffError(
                    f"Ruff fix output exceeds the source limit for {file.as_posix()!r}."
                )
            result = run_ruff(tool, sources.root, file, content, "format", *config)
            if result.returncode:
                raise RuffError(
                    f"Ruff could not format the proposed fixes for {file.as_posix()!r}."
                )
            content = result.stdout
        if content != before.content:
            proposals.add(file, before, content)
    return proposals.changes


def _location(item: object) -> tuple[int, int]:
    if isinstance(item, dict):
        row, column = item.get("row"), item.get("column")
        if type(row) is int and row > 0 and type(column) is int and column > 0:
            return row, column
    raise ValueError("invalid location")


def _normalize(file: Path, output: bytes, status: int) -> Iterator[Diagnostic]:
    try:
        items = json.loads(output)
        if not isinstance(items, list) or bool(items) != bool(status):
            raise ValueError("invalid diagnostics or exit code")
        for item in items:
            line, column = _location(item["location"])
            end_line, end_column = _location(item["end_location"])
            code, message = item["code"], item["message"]
            severity = item.get("severity", "error")
            if not all(isinstance(value, str) for value in (code, message, severity)):
                raise ValueError("invalid diagnostic fields")
            yield Diagnostic(
                file.as_posix(), line, column, end_line, end_column, code, message, severity
            )
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise RuffError(f"Ruff returned invalid JSON diagnostics for {file.as_posix()!r}.") from exc


def _lint(
    sources: SourceTree, *, isolated: bool, utf16: bool, executable_path: Path | None
) -> Generator[Diagnostic, None, None]:
    python_files = sources.python_files
    if not python_files:
        return
    tool = _ruff_path(executable_path)
    config = ("--isolated",) if isolated else ()

    def check(file: Path) -> Iterator[Diagnostic]:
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
            *config,
        )
        findings = _normalize(file, result.stdout, result.returncode)
        if utf16:
            return utf16_diagnostics(
                findings, decode_snapshot(content, file), universal_newlines=True
            )
        return findings

    if len(python_files) == 1:
        yield from check(python_files[0])
        return

    files = iter(python_files)
    with ThreadPoolExecutor(max_workers=_CHECK_WORKERS) as pool:
        pending = deque(pool.submit(check, file) for file in islice(files, _CHECK_WORKERS))
        try:
            while pending:
                future = pending.popleft()
                result = future.result()
                yield from result
                # Release this result's buffers before letting another child start.
                del future, result
                next_file = next(files, None)
                if next_file is not None:
                    pending.append(pool.submit(check, next_file))
        finally:
            for future in pending:
                future.cancel()


def lint(
    sources: SourceTree,
    *,
    isolated: bool = False,
    utf16: bool = False,
    executable_path: Path | None = None,
) -> list[Diagnostic]:
    with closing(
        _lint(sources, isolated=isolated, utf16=utf16, executable_path=executable_path)
    ) as findings:
        return sorted_diagnostics(findings)
