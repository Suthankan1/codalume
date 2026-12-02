"""Shared diagnostic schema for text and JSON reports."""

from dataclasses import dataclass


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


def sorted_diagnostics(diagnostics: list[Diagnostic]) -> list[Diagnostic]:
    return sorted(diagnostics, key=lambda d: (d.path, d.line, d.column, d.code, d.message))


_DATA_ESCAPES = str.maketrans({"%": "%25", "\r": "%0D", "\n": "%0A"})
_PROPERTY_ESCAPES = _DATA_ESCAPES | str.maketrans({":": "%3A", ",": "%2C"})
_ANNOTATION_LEVELS = {"warning": "warning", "error": "error"}


def github_annotation(diagnostic: Diagnostic, file: str) -> str:
    """Serialize one GitHub Actions annotation without allowing command delimiters."""
    level = _ANNOTATION_LEVELS.get(diagnostic.severity, "notice")
    properties = (
        f"file={file.translate(_PROPERTY_ESCAPES)},line={diagnostic.line},"
        f"col={diagnostic.column},title={diagnostic.code.translate(_PROPERTY_ESCAPES)}"
    )
    message = diagnostic.message.translate(_DATA_ESCAPES)
    return f"::{level} {properties}::{message}"
