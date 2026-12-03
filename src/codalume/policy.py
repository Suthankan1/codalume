"""Load an explicitly requested repository audit plan."""

import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from codalume.discovery import Language, SourceTree, language_of
from codalume.external_formatter import BIOME_LANGUAGES
from codalume.source_io import SourceError, read_source

_POLICY_PATH = Path(".codalume.toml")
_MAX_POLICY_BYTES = 16 * 1024
_MAX_CHECKS = 9


class PolicyError(Exception):
    """The audit plan could not be loaded or validated."""


class CheckMode(StrEnum):
    native = "native"
    isolated = "isolated"
    isolated_lint = "isolated-lint"


@dataclass(frozen=True)
class PlannedCheck:
    language: Language
    mode: CheckMode


def _check(entry: object, index: int) -> PlannedCheck:
    if not isinstance(entry, dict) or not entry.keys() <= {"language", "mode"}:
        raise PolicyError(f"Check {index} must specify a language and may specify a mode.")
    try:
        language = Language(entry.get("language"))
    except ValueError as exc:
        raise PolicyError(f"Check {index} has an unsupported or missing language.") from exc

    allowed = {CheckMode.native}
    default = CheckMode.native
    if language == Language.python:
        default = CheckMode.isolated
        allowed.add(default)
    elif language in BIOME_LANGUAGES:
        default = CheckMode.isolated
        allowed = {default, CheckMode.isolated_lint}

    mode = entry.get("mode", default)
    if not isinstance(mode, str) or mode not in allowed:
        raise PolicyError(f"Check {index} has an unsupported mode for {language}.")
    return PlannedCheck(language, CheckMode(mode))


def validate_plan(plan: tuple[PlannedCheck, ...]) -> None:
    """Require a bounded plan with each language operation listed at most once."""
    if not 1 <= len(plan) <= _MAX_CHECKS:
        raise PolicyError(f"An audit plan requires between 1 and {_MAX_CHECKS} checks.")
    operations = set()
    for check in plan:
        key = (check.language, check.mode == CheckMode.isolated_lint)
        if key in operations:
            raise PolicyError(f"Repeated audit operation for {check.language}.")
        operations.add(key)


def parse_cli_plan(specs: Sequence[str]) -> tuple[PlannedCheck, ...]:
    """Resolve repeated LANGUAGE[:MODE] arguments with the policy mode rules."""
    if not 1 <= len(specs) <= _MAX_CHECKS:
        raise PolicyError(f"An audit plan requires between 1 and {_MAX_CHECKS} checks.")
    checks = []
    for index, spec in enumerate(specs, start=1):
        language, separator, mode = spec.partition(":")
        entry = {"language": language}
        if separator:
            entry["mode"] = mode
        checks.append(_check(entry, index))
    plan = tuple(checks)
    validate_plan(plan)
    return plan


def default_plan(
    sources: SourceTree, *, selected: set[Language] | None = None
) -> tuple[PlannedCheck, ...]:
    """Select default check modes for the supported files in the requested scope."""
    observed = {language_of(path) for path in sources.files}
    languages = [
        language.value
        for language in Language
        if language in observed and (selected is None or language in selected)
    ]
    return parse_cli_plan(languages) if languages else ()


def preview_policy(sources: SourceTree) -> str:
    """Render a new shared policy without modifying the workspace."""
    if sources.repository is not None and sources.root != sources.repository:
        raise PolicyError("Select the Git repository root to preview a shared policy.")
    try:
        (sources.root / _POLICY_PATH).lstat()
    except FileNotFoundError:
        pass
    except OSError as exc:
        raise PolicyError("Could not inspect the existing policy path.") from exc
    else:
        raise PolicyError("A .codalume.toml already exists. Load it with analyze --policy.")
    plan = default_plan(sources)
    if not plan:
        raise PolicyError("No supported source files found for a shared policy.")
    lines = ["version = 1"]
    for check in plan:
        lines.extend(("", "[[checks]]", f'language = "{check.language}"', f'mode = "{check.mode}"'))
    return "\n".join(lines) + "\n"


def load_policy(sources: SourceTree) -> tuple[PlannedCheck, ...]:
    """Load the single scoped policy using the same safeguards as source reads."""
    root = sources.repository or sources.root
    try:
        content = read_source(root, _POLICY_PATH, max_bytes=_MAX_POLICY_BYTES)
    except SourceError as exc:
        if isinstance(exc.__cause__, FileNotFoundError):
            raise PolicyError("Expected .codalume.toml at the policy root.") from exc
        raise PolicyError("Could not safely read .codalume.toml (16 KiB maximum).") from exc
    try:
        policy = tomllib.loads(content.decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise PolicyError("Invalid TOML in .codalume.toml.") from exc

    if policy.keys() - {"version", "checks"}:
        raise PolicyError(".codalume.toml supports only version and checks.")
    version, entries = policy.get("version"), policy.get("checks")
    if type(version) is not int or version != 1:
        raise PolicyError(".codalume.toml requires version = 1.")
    if not isinstance(entries, list) or not 1 <= len(entries) <= _MAX_CHECKS:
        raise PolicyError(f".codalume.toml requires between 1 and {_MAX_CHECKS} checks.")

    plan = tuple(_check(entry, index) for index, entry in enumerate(entries, start=1))
    validate_plan(plan)
    return plan
