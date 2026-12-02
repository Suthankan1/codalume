"""Describe supported operations and look up their native tools without running them."""

from dataclasses import dataclass
from typing import Literal

from codalume.biome import BIOME_EXECUTABLE
from codalume.discovery import GIT_EXECUTABLE, Language, executable
from codalume.external_formatter import BIOME_LANGUAGES, COMMANDS
from codalume.go_readability import GO_READABILITY_EXECUTABLE
from codalume.ruff_adapter import RUFF_EXECUTABLE

Operation = Literal["scan", "check", "format", "fix", "check --lint --isolated", "readability"]


@dataclass(frozen=True)
class Capability:
    language: Language
    operation: Operation
    executable: str | None = None
    optional_helper: bool = False


def _capabilities_for(language: Language) -> tuple[Capability, ...]:
    scan = Capability(language, "scan")
    if language == Language.python:
        return (
            scan,
            Capability(language, "check", RUFF_EXECUTABLE),
            Capability(language, "format", RUFF_EXECUTABLE),
            Capability(language, "fix", RUFF_EXECUTABLE),
            Capability(language, "readability"),
        )
    formatter = COMMANDS[language][0]
    operations = (
        scan,
        Capability(language, "check", formatter),
        Capability(language, "format", formatter),
    )
    if language in BIOME_LANGUAGES:
        return (
            *operations,
            Capability(language, "check --lint --isolated", BIOME_EXECUTABLE),
            Capability(language, "readability", BIOME_EXECUTABLE),
        )
    if language == Language.go:
        return (
            *operations,
            Capability(language, "readability", GO_READABILITY_EXECUTABLE, optional_helper=True),
        )
    return operations


CAPABILITIES = tuple(
    capability for language in Language for capability in _capabilities_for(language)
)


def tool_availability() -> dict[str, bool]:
    """Report PATH presence once per executable without checking version compatibility."""
    names = dict.fromkeys(row.executable for row in CAPABILITIES if row.executable is not None)
    names[GIT_EXECUTABLE] = None
    return {name: executable(name) is not None for name in names}
