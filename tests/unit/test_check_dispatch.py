from pathlib import Path
from unittest.mock import Mock

import pytest

from codalume import checks
from codalume.diagnostics import Diagnostic
from codalume.discovery import Language, SourceTree


@pytest.mark.parametrize(
    ("language", "isolated", "lint_rules", "adapter", "message"),
    [
        (Language.python, True, False, "lint", "No lint findings."),
        (Language.go, False, False, "check_external_format", "No Go formatting findings."),
        (
            Language.javascript,
            True,
            False,
            "check_external_format",
            "No JavaScript formatting findings.",
        ),
        (Language.typescript, True, True, "lint_biome", "No Biome lint findings."),
    ],
)
def test_dispatch_routes_validated_check_to_one_adapter(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    language: Language,
    isolated: bool,
    lint_rules: bool,
    adapter: str,
    message: str,
) -> None:
    scope = SourceTree(tmp_path, None, ())
    reported = [Diagnostic("example", 1, 1, 1, 2, "EX001", "Example", "warning")]
    adapters = {
        name: Mock(return_value=reported)
        for name in ("lint", "check_external_format", "lint_biome")
    }
    for name, implementation in adapters.items():
        monkeypatch.setattr(checks, name, implementation)

    assert checks.run_check(scope, language, isolated=isolated, lint_rules=lint_rules) == (
        reported,
        message,
    )
    args = (scope,) if adapter == "lint" else (scope, language)
    kwargs = {"utf16": False}
    if adapter != "lint_biome":
        kwargs["isolated"] = isolated
    if adapter == "check_external_format":
        kwargs.pop("utf16")
    adapters.pop(adapter).assert_called_once_with(*args, **kwargs)
    for implementation in adapters.values():
        implementation.assert_not_called()
