"""Convert bounded snapshot diagnostics to UTF-16 editor positions."""

import re
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import replace
from pathlib import Path

from codalume.diagnostics import Diagnostic, sorted_diagnostics

_NEWLINE = re.compile(r"\r?\n")
_UNIVERSAL_NEWLINE = re.compile(r"\r\n|\r|\n")


class CoordinateError(Exception):
    """A diagnostic range could not be mapped to its analyzed source."""


def decode_snapshot(content: bytes, path: Path, *, encoding: str = "utf-8") -> str:
    try:
        return content.decode(encoding)
    except (LookupError, UnicodeError) as exc:
        raise CoordinateError(
            f"Could not decode diagnostic coordinates for {path.as_posix()!r}."
        ) from exc


def python_source_line(text: str, line: int) -> str | None:
    for number, (start, end) in enumerate(_line_ranges(text, universal_newlines=True), 1):
        if number == line:
            return text[start:end]
    return None


def _line_ranges(text: str, *, universal_newlines: bool) -> Iterator[tuple[int, int]]:
    start = 0
    for match in (_UNIVERSAL_NEWLINE if universal_newlines else _NEWLINE).finditer(text):
        yield start, match.start()
        start = match.end()
    yield start, len(text)


def _convert_line(
    text: str, offsets: set[int], *, byte_columns: bool, include_bom: bool
) -> dict[int, int]:
    source_column = editor_column = 1
    converted = {}
    characters = iter(text)
    for offset in sorted(offsets):
        while source_column < offset:
            character = next(characters, None)
            if character is None:
                raise ValueError("column exceeds line length")
            if not (include_bom and source_column == 1 and character == "\ufeff"):
                editor_column += 2 if ord(character) > 0xFFFF else 1
            source_column += len(character.encode("utf-8")) if byte_columns else 1
        if source_column != offset:
            raise ValueError("column splits a Unicode character")
        converted[offset] = editor_column
    return converted


def utf16_diagnostics(
    findings: Iterable[Diagnostic],
    text: str,
    *,
    byte_columns: bool = False,
    include_bom: bool = False,
    universal_newlines: bool = False,
) -> Iterator[Diagnostic]:
    """Map only reported positions, using at most the existing report budget per snapshot."""
    diagnostics = sorted_diagnostics(findings)
    positions: dict[int, set[int]] = defaultdict(set)
    for item in diagnostics:
        if (item.end_line, item.end_column) < (item.line, item.column):
            raise CoordinateError(f"Invalid diagnostic range for {item.path!r}.")
        positions[item.line].add(item.column)
        positions[item.end_line].add(item.end_column)
    if not positions:
        return

    path = diagnostics[0].path
    if not include_bom:
        text = text.removeprefix("\ufeff")
    columns = {}
    try:
        for line, (start, end) in enumerate(
            _line_ranges(text, universal_newlines=universal_newlines), 1
        ):
            if line in positions:
                columns[line] = _convert_line(
                    text[start:end],
                    positions.pop(line),
                    byte_columns=byte_columns,
                    include_bom=include_bom and line == 1,
                )
                if not positions:
                    break
        if positions:
            raise ValueError("line exceeds source length")
    except (UnicodeError, ValueError) as exc:
        raise CoordinateError(f"Could not normalize diagnostic coordinates for {path!r}.") from exc

    for item in diagnostics:
        yield replace(
            item,
            column=columns[item.line][item.column],
            end_column=columns[item.end_line][item.end_column],
        )
