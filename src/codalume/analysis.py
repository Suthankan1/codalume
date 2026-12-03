"""Execute trusted scopes and assemble a bounded diagnostic and coverage result."""

from collections.abc import Iterator
from dataclasses import asdict, dataclass, replace
from typing import Literal, cast

from codalume.analysis_plan import AnalysisStep
from codalume.biome import BiomeError
from codalume.checks import run_check
from codalume.coordinates import CoordinateError
from codalume.diagnostics import Diagnostic, DiagnosticLimitError, sorted_diagnostics
from codalume.discovery import SourceTree
from codalume.external_formatter import ExternalFormatError
from codalume.policy import CheckMode
from codalume.project_setup import ToolReadiness, tool_result
from codalume.readability import ReadabilityError, analyze, load_limits
from codalume.ruff_adapter import RuffError
from codalume.source_io import SourceError

Outcome = Literal["completed", "partial", "blocked", "failed", "cancelled"]
_ADAPTER_ERRORS = (BiomeError, CoordinateError, ExternalFormatError, RuffError, SourceError)


@dataclass(frozen=True)
class AnalysisResult:
    outcome: Outcome
    coverage: list[ToolReadiness]
    diagnostics: list[Diagnostic]

    @property
    def exit_code(self) -> int:
        return int(bool(self.diagnostics)) if self.outcome == "completed" else 2

    def envelope(self) -> dict[str, object]:
        """Render the separate machine contract with v2 diagnostics when usable."""
        _, envelope = tool_result("status", self.coverage)
        envelope["operation"] = "analyze"
        envelope.pop("extensions")
        payload = cast(dict[str, object], envelope["result"])
        payload["outcome"] = self.outcome
        if self.outcome in {"completed", "partial"}:
            payload["diagnostics"] = {
                "schema_version": 2,
                "column_encoding": "utf-16",
                "diagnostics": [asdict(item) for item in self.diagnostics],
            }
        return envelope


def _check(sources: SourceTree, step: AnalysisStep) -> list[Diagnostic]:
    if step.readability:
        limits = load_limits(
            sources,
            max_function_lines=None,
            max_nesting=None,
            max_parameters=None,
        )
        return analyze(sources, limits, utf16=True)
    check = step.check
    if check is None or step.executable is None:
        raise SourceError("Analysis plan has no runnable check.")
    findings, _ = run_check(
        sources,
        check.language,
        isolated=check.mode != CheckMode.native,
        lint_rules=check.mode == CheckMode.isolated_lint,
        utf16=True,
        executable_path=step.executable,
    )
    return findings


def _skip_remaining(coverage: list[ToolReadiness], start: int, reason: str, message: str) -> None:
    for index in range(start, len(coverage)):
        item = coverage[index]
        if item.state == "ready":
            coverage[index] = replace(item, state="skipped", reason=reason, message=message)


def run_analysis(sources: SourceTree, steps: list[AnalysisStep]) -> AnalysisResult:
    """Analyze available scopes while retaining truthful status for unavailable ones."""
    coverage = [step.readiness for step in steps]
    current = 0
    cancelled = False

    def findings() -> Iterator[Diagnostic]:
        nonlocal current, cancelled
        for current, step in enumerate(steps):
            item = step.readiness
            if item.state != "ready":
                continue
            try:
                diagnostics = _check(sources, step)
            except KeyboardInterrupt:
                cancelled = True
                _skip_remaining(coverage, current, "cancelled", "Analysis cancelled.")
                return
            except ReadabilityError:
                message = "Python readability could not load settings or read sources."
            except DiagnosticLimitError:
                message = "This scope exceeded the diagnostic limit."
            except _ADAPTER_ERRORS:
                message = "This scope did not complete. Run its individual check for details."
            else:
                coverage[current] = replace(item, state="analyzed", message="Analysis completed.")
                yield from diagnostics
                continue
            coverage[current] = replace(item, state="failed", reason="tool-failed", message=message)

    try:
        diagnostics = sorted_diagnostics(findings())
    except KeyboardInterrupt:
        _skip_remaining(coverage, current, "cancelled", "Analysis cancelled.")
        return AnalysisResult("cancelled", coverage, [])
    except DiagnosticLimitError:
        coverage[current] = replace(
            coverage[current],
            state="failed",
            reason="tool-failed",
            message="The combined report exceeded the diagnostic limit.",
        )
        _skip_remaining(coverage, current + 1, "policy", "The combined report exceeded its limit.")
        return AnalysisResult("failed", coverage, [])
    if cancelled:
        return AnalysisResult("cancelled", coverage, [])
    if all(item.state == "analyzed" for item in coverage):
        return AnalysisResult("completed", coverage, diagnostics)
    if any(item.state == "analyzed" for item in coverage):
        return AnalysisResult("partial", coverage, diagnostics)
    outcome: Outcome = "failed" if any(item.state == "failed" for item in coverage) else "blocked"
    return AnalysisResult(outcome, coverage, [])
