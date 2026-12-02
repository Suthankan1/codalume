"""Dispatch validated language checks against an existing source scope."""

from codalume.biome import lint_biome
from codalume.diagnostics import Diagnostic
from codalume.discovery import Language, SourceTree
from codalume.external_formatter import check_external_format
from codalume.ruff_adapter import lint

_FORMAT_LANGUAGE_NAMES = {
    Language.javascript: "JavaScript",
    Language.typescript: "TypeScript",
    Language.csharp: "C#",
}


def run_check(
    sources: SourceTree,
    language: Language,
    *,
    isolated: bool,
    lint_rules: bool,
    utf16: bool = False,
) -> tuple[list[Diagnostic], str]:
    """Return findings and the empty-report message for a validated check."""
    if lint_rules:
        return lint_biome(sources, language, utf16=utf16), "No Biome lint findings."
    if language == Language.python:
        return lint(sources, isolated=isolated, utf16=utf16), "No lint findings."

    name = _FORMAT_LANGUAGE_NAMES.get(language, language.value.capitalize())
    return (
        check_external_format(sources, language, isolated=isolated),
        f"No {name} formatting findings.",
    )
