"""Offline explanations for common diagnostic codes."""

from dataclasses import dataclass
from pathlib import Path

from codalume.diagnostics import Diagnostic


@dataclass(frozen=True)
class Explanation:
    title: str
    reason: str
    action: str
    fix: str


FORMAT_FINDINGS = frozenset({"GO001", "JAVA001", "JS001", "TS001", "TF001", "CS001"})


_MANUAL = "Review manually. Codalume offers no automatic fix."
_RULES = {
    "F401": Explanation(
        "Unused import",
        "An unused name can hide dependencies and add import-time work.",
        "Check whether the import is needed for side effects or part of the public API.",
        "Ruff may offer a safe change. Review the patch with codalume fix --diff.",
    ),
    "F821": Explanation(
        "Undefined name",
        "Python can raise NameError when it evaluates this reference.",
        "Check the spelling, imports, and scope of the intended name.",
        _MANUAL,
    ),
    "PY001": Explanation(
        "Long function",
        "A long function can make it harder to follow responsibilities and state.",
        "Look for a cohesive operation that can be named and tested independently.",
        _MANUAL,
    ),
    "PY002": Explanation(
        "Deep control flow",
        "Nested branches make it harder to track which conditions apply.",
        "Consider a guard clause or a named helper. Verify the affected paths with tests.",
        _MANUAL,
    ),
    "PY003": Explanation(
        "Many parameters",
        "A large signature can make related inputs and call requirements harder to see.",
        "Look for inputs that belong together and review the callers before changing the API.",
        _MANUAL,
    ),
    "lint/suspicious/noDoubleEquals": Explanation(
        "Loose equality",
        "The comparison can coerce operand types and produce a surprising result.",
        "Check the expected operand types before switching to strict equality.",
        "Biome marks its automatic change unsafe because comparison behavior can change.",
    ),
}
_FORMAT = Explanation(
    "Formatter differences",
    "The selected formatter would change this file.",
    "Preview the patch with codalume format --diff and the matching --language.",
    "A formatter preview is available for review.",
)
_UNKNOWN = Explanation(
    "Tool diagnostic",
    "The tool supplied the finding shown above.",
    "Look up the rule code in the tool's documentation and review the reported location.",
    "Safe fix availability is unknown.",
)


def known_rules() -> tuple[str, ...]:
    """Return the codes that have dedicated offline explanations."""
    return tuple(_RULES)


def explain(finding: Diagnostic, *, formatting: bool) -> Explanation:
    """Use known rule semantics while keeping fix availability conservative."""
    if formatting:
        return _FORMAT
    if finding.code == "F401" and Path(finding.path).name == "__init__.py":
        rule = _RULES["F401"]
        return Explanation(
            rule.title,
            rule.reason,
            "Check whether this import re-exports a symbol from the package.",
            "Removing an import from __init__.py can change the public API. Review manually.",
        )
    return _RULES.get(finding.code, _UNKNOWN)
