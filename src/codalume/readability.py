"""Report explainable Python function-size and control-flow depth findings."""

import ast
import tokenize
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from codalume.coordinates import (
    CoordinateError,
    decode_snapshot,
    python_source_line,
    utf16_diagnostics,
)
from codalume.diagnostics import Diagnostic, sorted_diagnostics
from codalume.discovery import SourceTree
from codalume.source_io import SourceError, read_source

FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
BLOCKS = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.With,
    ast.AsyncWith,
    ast.Try,
    ast.TryStar,
    ast.Match,
)


class ReadabilityError(Exception):
    """Readability settings or source could not be processed."""


@dataclass(frozen=True)
class Limits:
    max_function_lines: int = 50
    max_nesting: int = 3
    max_parameters: int | None = None


def _read_settings(sources: SourceTree) -> dict[str, object]:
    directory = sources.root
    while True:
        file = directory / "pyproject.toml"
        try:
            content = read_source(directory, Path(file.name))
        except SourceError as exc:
            if not isinstance(exc.__cause__, FileNotFoundError):
                raise ReadabilityError(
                    f"Could not read settings from {str(file)!r}: {exc}"
                ) from exc
        else:
            try:
                project = tomllib.loads(content.decode("utf-8"))
            except (UnicodeError, ValueError) as exc:
                raise ReadabilityError(f"Invalid TOML in {str(file)!r}: {exc}") from exc
            settings = project
            for segment in ("tool", "codalume", "readability"):
                if segment not in settings:
                    break
                settings = settings[segment]
                if not isinstance(settings, dict):
                    raise ReadabilityError(f"{segment!r} must be a TOML table in {str(file)!r}.")
            else:
                return settings
        if sources.repository is None or directory == sources.repository:
            return {}
        directory = directory.parent


def load_limits(
    sources: SourceTree,
    *,
    max_function_lines: int | None = None,
    max_nesting: int | None = None,
    max_parameters: int | None = None,
) -> Limits:
    settings = _read_settings(sources)
    unknown = set(settings) - {"max-function-lines", "max-nesting", "max-parameters"}
    if unknown:
        raise ReadabilityError(f"Unknown readability setting {sorted(unknown)[0]!r}.")
    defaults = Limits()
    lines = settings.get("max-function-lines", defaults.max_function_lines)
    nesting = settings.get("max-nesting", defaults.max_nesting)
    parameters = settings.get("max-parameters", defaults.max_parameters)
    if type(lines) is not int or lines < 1:
        raise ReadabilityError("max-function-lines must be an integer of at least 1.")
    if type(nesting) is not int or nesting < 0:
        raise ReadabilityError("max-nesting must be a nonnegative integer.")
    if parameters is not None and (type(parameters) is not int or parameters < 0):
        raise ReadabilityError("max-parameters must be a nonnegative integer.")
    return Limits(
        lines if max_function_lines is None else max_function_lines,
        nesting if max_nesting is None else max_nesting,
        parameters if max_parameters is None else max_parameters,
    )


def _deepest(function: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[ast.stmt, int]:
    deepest, maximum = function, 0
    pending = [(node, 0) for node in reversed(function.body)]
    while pending:
        node, depth = pending.pop()
        if isinstance(node, (*FUNCTIONS, ast.ClassDef)):
            continue
        if isinstance(node, BLOCKS):
            depth += 1
            if depth > maximum:
                deepest, maximum = node, depth
        children = list(ast.iter_child_nodes(node))
        elif_node = None
        if isinstance(node, ast.If) and len(node.orelse) == 1:
            sibling = node.orelse[0]
            if isinstance(sibling, ast.If) and node.col_offset == sibling.col_offset:
                elif_node = sibling
        pending.extend(
            (child, depth - 1 if child is elif_node else depth) for child in reversed(children)
        )
    return deepest, maximum


def _warning(file: Path, node: ast.stmt, code: str, message: str) -> Diagnostic:
    column = node.col_offset + 1
    return Diagnostic(
        file.as_posix(), node.lineno, column, node.lineno, column + 1, code, message, "warning"
    )


def _parameter_count(args: ast.arguments) -> int:
    return (
        len(args.posonlyargs)
        + len(args.args)
        + len(args.kwonlyargs)
        + int(args.vararg is not None)
        + int(args.kwarg is not None)
    )


def _python_text(file: Path, content: bytes) -> str:
    try:
        encoding, _ = tokenize.detect_encoding(BytesIO(content).readline)
    except SyntaxError as exc:
        raise CoordinateError(
            f"Could not decode diagnostic coordinates for {file.as_posix()!r}."
        ) from exc
    return decode_snapshot(content, file, encoding=encoding)


def _analyze(file: Path, content: bytes, limits: Limits, *, utf16: bool) -> Iterator[Diagnostic]:
    try:
        tree = ast.parse(content, filename=file.as_posix())
    except SyntaxError as exc:
        line, column = max(1, exc.lineno or 1), max(1, exc.offset or 1)
        end_line = max(line, exc.end_lineno or line)
        end_column = max(1, exc.end_offset or column)
        if end_line == line:
            end_column = max(column, end_column)
        diagnostic = Diagnostic(
            file.as_posix(),
            line,
            column,
            end_line,
            end_column,
            "PY000",
            f"Could not parse Python: {exc.msg}",
            "error",
        )
        if utf16:
            text = _python_text(file, content)
            original = python_source_line(text, line)
            if (
                not exc.text
                or exc.text.rstrip("\r\n") != original
                or not exc.offset
                or exc.offset < 1
                or not exc.end_offset
                or exc.end_offset < 1
                or line != end_line
            ):
                raise CoordinateError(
                    f"Could not normalize Python parser coordinates for {file.as_posix()!r}."
                ) from exc
            yield from utf16_diagnostics((diagnostic,), text, universal_newlines=True)
        else:
            yield diagnostic
        return
    except (RecursionError, ValueError) as exc:
        raise ReadabilityError(f"Could not parse {file.as_posix()!r}: {exc}") from exc

    findings = _function_findings(file, tree, limits)
    if utf16:
        yield from utf16_diagnostics(
            findings, _python_text(file, content), byte_columns=True, universal_newlines=True
        )
    else:
        yield from findings


def _function_findings(file: Path, tree: ast.AST, limits: Limits) -> Iterator[Diagnostic]:
    for node in ast.walk(tree):
        if not isinstance(node, FUNCTIONS):
            continue
        lines = (node.end_lineno or node.lineno) - node.lineno + 1
        if lines > limits.max_function_lines:
            yield _warning(
                file,
                node,
                "PY001",
                f"Function {node.name!r} spans {lines} lines "
                f"(limit {limits.max_function_lines}). "
                "Consider extracting a cohesive part if it can be named clearly.",
            )
        block, depth = _deepest(node)
        if depth > limits.max_nesting:
            yield _warning(
                file,
                block,
                "PY002",
                f"Function {node.name!r} reaches control-flow depth {depth} (limit "
                f"{limits.max_nesting}). "
                "Consider guard clauses or extracting a nested operation.",
            )
        if limits.max_parameters is not None:
            count = _parameter_count(node.args)
            if count > limits.max_parameters:
                yield _warning(
                    file,
                    node,
                    "PY003",
                    f"Function {node.name!r} declares {count} parameters "
                    f"(limit {limits.max_parameters}). Consider grouping closely related inputs.",
                )


def analyze(sources: SourceTree, limits: Limits, *, utf16: bool = False) -> list[Diagnostic]:
    return sorted_diagnostics(
        finding
        for file in sources.python_files
        for finding in _analyze(file, read_source(sources.root, file), limits, utf16=utf16)
    )
