"""Normalize metrics from the optional Go readability helper."""

import json
import os
import subprocess
from collections.abc import Iterator
from pathlib import Path

from codalume.coordinates import decode_snapshot, utf16_diagnostics
from codalume.diagnostics import Diagnostic, sorted_diagnostics
from codalume.discovery import Language, SourceTree, executable
from codalume.readability import ReadabilityError
from codalume.source_io import read_source
from codalume.tool_process import ToolOutputError, run_tool

GO_READABILITY_EXECUTABLE = "codalume-go-readability"


def _position(item: dict[str, object]) -> tuple[int, int]:
    line, column = item["line"], item["column"]
    if type(line) is not int or type(column) is not int or min(line, column) < 1:
        raise ValueError("invalid position")
    return line, column


def _normalize(
    file: Path,
    output: bytes,
    max_parameters: int | None,
    max_function_lines: int | None,
    max_nesting: int | None,
    expected_version: int,
    physical_lines: int,
) -> Iterator[Diagnostic]:
    try:
        report = json.loads(output)
        version, functions, parse_error = (
            report["schema_version"],
            report["functions"],
            report["parse_error"],
        )
        if type(version) is not int or not isinstance(functions, list):
            raise ValueError("invalid report")
        if 1 <= version < expected_version:
            option = "--max-nesting" if expected_version == 3 else "--max-function-lines"
            raise ReadabilityError(
                f"Rebuild codalume-go-readability to use {option}. "
                "See the Go readability setup in the README."
            )
        if version != expected_version:
            raise ValueError("unsupported report")
        path = file.as_posix()
        if parse_error is not None:
            line, column = _position(parse_error)
            message = parse_error["message"]
            if functions or not isinstance(message, str) or not message:
                raise ValueError("invalid parse result")
            yield Diagnostic(
                path,
                line,
                column,
                line,
                column + 1,
                "GO000",
                f"Could not parse Go: {message}",
                "error",
            )
            return

        for function in functions:
            line, column = _position(function)
            name, count = function["name"], function["parameters"]
            if not isinstance(name, str) or not name or type(count) is not int or count < 0:
                raise ValueError("invalid parameter count")
            if max_parameters is not None and count > max_parameters:
                yield Diagnostic(
                    path,
                    line,
                    column,
                    line,
                    column + 1,
                    "GO002",
                    f"Function {name!r} declares {count} parameters (limit {max_parameters}).",
                    "warning",
                )
            if version >= 2:
                end_line = function["end_line"]
                if type(end_line) is not int or not line <= end_line <= physical_lines:
                    raise ValueError("invalid function end line")
                span = end_line - line + 1
                if max_function_lines is not None and span > max_function_lines:
                    yield Diagnostic(
                        path,
                        line,
                        column,
                        line,
                        column + 1,
                        "GO003",
                        f"Function {name!r} spans {span} lines (limit {max_function_lines}).",
                        "warning",
                    )
            if version >= 3:
                depth = function["nesting"]
                if type(depth) is not int or depth < 0:
                    raise ValueError("invalid control-flow nesting")
                if max_nesting is not None and depth > max_nesting:
                    yield Diagnostic(
                        path,
                        line,
                        column,
                        line,
                        column + 1,
                        "GO004",
                        f"Function {name!r} reaches control-flow depth {depth} "
                        f"(limit {max_nesting}).",
                        "warning",
                    )
    except (KeyError, RecursionError, TypeError, ValueError) as exc:
        raise ReadabilityError(
            f"Go helper returned invalid diagnostics for {file.as_posix()!r}."
        ) from exc


def analyze_go(
    sources: SourceTree,
    max_parameters: int | None,
    *,
    max_function_lines: int | None = None,
    max_nesting: int | None = None,
    utf16: bool = False,
    executable_path: Path | None = None,
) -> list[Diagnostic]:
    """Report declaration metrics using source snapshots and a trusted local helper."""
    files = sources.files_for(Language.go)
    if not files:
        return []
    if executable_path is not None and not executable_path.is_absolute():
        raise ReadabilityError("The selected Go helper must have an absolute path.")
    tool = (
        str(executable_path)
        if executable_path is not None
        else executable(GO_READABILITY_EXECUTABLE)
    )
    if tool is None:
        raise ReadabilityError(
            f"Put {GO_READABILITY_EXECUTABLE} on PATH. See the Go readability setup in the README."
        )
    command = [tool]
    expected_version = 1
    if max_nesting is not None:
        command.append("--nesting")
        expected_version = 3
    elif max_function_lines is not None:
        command.append("--function-span")
        expected_version = 2
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GO")}

    def findings() -> Iterator[Diagnostic]:
        for file in files:
            content = read_source(sources.root, file)
            try:
                result = run_tool(command, cwd=sources.root, env=env, content=content)
            except subprocess.TimeoutExpired as exc:
                raise ReadabilityError(f"Go helper timed out on {file.as_posix()!r}.") from exc
            except (ToolOutputError, OSError, ValueError) as exc:
                raise ReadabilityError(f"Go helper failed on {file.as_posix()!r}: {exc}") from exc
            if result.returncode:
                upgrade = (
                    " Use a helper built from current Codalume sources."
                    if expected_version > 1
                    else ""
                )
                raise ReadabilityError(
                    f"Go helper failed on {file.as_posix()!r} (exit {result.returncode}).{upgrade}"
                )
            physical_lines = content.count(b"\n") + 1 if expected_version >= 2 else 0
            diagnostics = _normalize(
                file,
                result.stdout,
                max_parameters,
                max_function_lines,
                max_nesting,
                expected_version,
                physical_lines,
            )
            if utf16:
                yield from utf16_diagnostics(
                    diagnostics, decode_snapshot(content, file), byte_columns=True, include_bom=True
                )
            else:
                yield from diagnostics

    return sorted_diagnostics(findings())
