"""Execute a read-only audit plan against one discovered scope."""

from collections.abc import Iterator

from codalume.checks import run_check
from codalume.diagnostics import Diagnostic, sorted_diagnostics
from codalume.discovery import SourceTree
from codalume.policy import CheckMode, PlannedCheck, validate_plan


def audit_checks(
    sources: SourceTree, plan: tuple[PlannedCheck, ...], *, utf16: bool = False
) -> list[Diagnostic]:
    """Collect one bounded, deterministic report or propagate the operation error."""
    validate_plan(plan)

    def findings() -> Iterator[Diagnostic]:
        for check in plan:
            diagnostics, _ = run_check(
                sources,
                check.language,
                isolated=check.mode != CheckMode.native,
                lint_rules=check.mode == CheckMode.isolated_lint,
                utf16=utf16,
            )
            yield from diagnostics

    return sorted_diagnostics(findings())
