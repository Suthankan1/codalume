"""Build a deterministic analysis plan before running language adapters."""

import re
from dataclasses import dataclass
from pathlib import Path

from codalume.capabilities import CAPABILITIES
from codalume.discovery import Language, SourceTree, language_of
from codalume.managed_manifest import ManagedManifestError
from codalume.managed_resolution import (
    ToolResolution,
    has_managed_version_probe,
    resolve_managed_tool,
    trusted_path_tool,
)
from codalume.policy import CheckMode, PlannedCheck, PolicyError, load_policy, parse_cli_plan
from codalume.project_setup import ToolReadiness

_CHECK_TOOL = {
    capability.language: capability.executable
    for capability in CAPABILITIES
    if capability.operation == "check" and capability.executable is not None
}
_TOKEN = re.compile(r"[a-z][a-z0-9-]{0,31}")


@dataclass(frozen=True)
class AnalysisStep:
    check: PlannedCheck | None
    readiness: ToolReadiness
    executable: Path | None = None
    readability: bool = False


def _languages(selectors: list[str] | None) -> tuple[set[Language] | None, list[str]]:
    if selectors is None:
        return None, []
    supported: set[Language] = set()
    unsupported: list[str] = []
    for selector in dict.fromkeys(selectors):
        if _TOKEN.fullmatch(selector) is None:
            raise PolicyError("Select languages using lowercase letters, digits and hyphens.")
        try:
            supported.add(Language(selector))
        except ValueError:
            unsupported.append(selector)
    return supported, unsupported


def _resolve(tool: str, root: Path) -> ToolResolution:
    if has_managed_version_probe(tool):
        try:
            return resolve_managed_tool(tool, root)
        except ManagedManifestError as error:
            return ToolResolution(None, None, None, str(error))
    executable = trusted_path_tool(tool, root)
    if executable is None:
        return ToolResolution(
            None, None, None, f"Put a compatible {tool} in a trusted PATH directory."
        )
    return ToolResolution(executable, "path", None, "A trusted PATH executable is available.")


def plan_analysis(
    sources: SourceTree,
    *,
    use_policy: bool = False,
    selectors: list[str] | None = None,
    include_readability: bool = False,
) -> list[AnalysisStep]:
    """Select nonempty checks and resolve the tools required to run them."""
    if use_policy and selectors is not None:
        raise PolicyError("Choose either --policy or --language.")
    selected, unsupported = _languages(selectors)
    observed = {language_of(path) for path in sources.files}
    if use_policy:
        checks = [check for check in load_policy(sources) if check.language in observed]
    else:
        languages = [
            language.value
            for language in Language
            if language in observed and (selected is None or language in selected)
        ]
        checks = list(parse_cli_plan(languages)) if languages else []

    root = sources.repository or sources.root
    resolved: dict[str, ToolResolution] = {}
    steps = []
    for check in checks:
        tool = _CHECK_TOOL[check.language]
        if tool not in resolved:
            resolved[tool] = _resolve(tool, root)
        tool_resolution = resolved[tool]
        operation = "lint" if check.mode == CheckMode.isolated_lint else "check"
        scope = (f"{check.language.value}:{operation}",)
        ready = tool_resolution.executable is not None
        readiness = ToolReadiness(
            tool,
            scope,
            "ready" if ready else "missing",
            tool_resolution.reason,
            None if ready else "tool-missing",
        )
        steps.append(AnalysisStep(check, readiness, tool_resolution.executable))
        if include_readability and not use_policy and check.language == Language.python:
            steps.append(
                AnalysisStep(
                    None,
                    ToolReadiness(
                        "builtin", ("python:readability",), "ready", "Uses local Python AST."
                    ),
                    readability=True,
                )
            )
    steps.extend(
        AnalysisStep(
            None,
            ToolReadiness(
                "unavailable",
                (f"{language}:check",),
                "unsupported",
                "This language has no supported analysis adapter.",
                "unsupported-language",
            ),
        )
        for language in unsupported
    )
    return steps
