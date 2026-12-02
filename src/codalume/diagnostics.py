"""Shared diagnostic schema for text and JSON reports."""

from collections.abc import Iterable
from dataclasses import dataclass

_MAX_DIAGNOSTICS = 100_000
_MAX_DIAGNOSTIC_TEXT_BYTES = 32 * 1024 * 1024


class DiagnosticLimitError(Exception):
    """A report exceeds the diagnostic collection budget."""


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


def sorted_diagnostics(diagnostics: Iterable[Diagnostic]) -> list[Diagnostic]:
    findings = []
    text_bytes = 0
    for finding in diagnostics:
        text_bytes += sum(
            len(value.encode("utf-8", errors="surrogatepass"))
            for value in (finding.path, finding.code, finding.message, finding.severity)
        )
        if len(findings) == _MAX_DIAGNOSTICS or text_bytes > _MAX_DIAGNOSTIC_TEXT_BYTES:
            raise DiagnosticLimitError(
                "The diagnostic report exceeds the collection limit. Select a smaller directory."
            )
        findings.append(finding)
    findings.sort(key=lambda d: (d.path, d.line, d.column, d.code, d.message))
    return findings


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
