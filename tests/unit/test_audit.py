import json
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

from codalume import audit, diagnostics, external_formatter, ruff_adapter
from codalume.diagnostics import Diagnostic, DiagnosticLimitError
from codalume.discovery import Language, discover
from codalume.policy import CheckMode, PlannedCheck, PolicyError

_PLAN = (
    PlannedCheck(Language.python, CheckMode.isolated),
    PlannedCheck(Language.go, CheckMode.native),
    PlannedCheck(Language.javascript, CheckMode.isolated_lint),
)


@pytest.fixture
def mixed_files(tmp_path: Path) -> dict[Path, bytes]:
    files = {
        tmp_path / "z.py": b"print('hello')\n",
        tmp_path / "a.go": b"package example\n",
        tmp_path / "m.js": b"const value = 1;\n",
    }
    for path, content in files.items():
        path.write_bytes(content)
    return files


def _diagnostic(path: str) -> Diagnostic:
    return Diagnostic(path, 1, 1, 1, 2, "EX001", "Example", "warning")


@pytest.mark.parametrize("clean", [True, False])
def test_mixed_audit_uses_one_scope_and_sorts_final_report(
    tmp_path: Path, mixed_files: dict[Path, bytes], monkeypatch: pytest.MonkeyPatch, clean: bool
) -> None:
    sources = discover(tmp_path)
    assert sources.files == (Path("a.go"), Path("m.js"), Path("z.py"))
    unordered = [_diagnostic(path) for path in ("z.py", "a.go", "m.js")]
    dispatch = Mock(side_effect=[([] if clean else [finding], "unused") for finding in unordered])
    monkeypatch.setattr(audit, "run_check", dispatch)

    report = audit.audit_checks(sources, _PLAN)

    assert report == ([] if clean else sorted(unordered, key=lambda finding: finding.path))
    assert dispatch.call_args_list == [
        ((sources, Language.python), {"isolated": True, "lint_rules": False, "utf16": False}),
        ((sources, Language.go), {"isolated": False, "lint_rules": False, "utf16": False}),
        ((sources, Language.javascript), {"isolated": True, "lint_rules": True, "utf16": False}),
    ]
    assert {path: path.read_bytes() for path in mixed_files} == mixed_files


@pytest.mark.parametrize(
    ("name", "limit"), [("_MAX_DIAGNOSTICS", 1), ("_MAX_DIAGNOSTIC_TEXT_BYTES", 24)]
)
def test_audit_enforces_the_report_limit_across_adapters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, limit: int
) -> None:
    monkeypatch.setattr(diagnostics, name, limit)
    dispatch = Mock(
        side_effect=[([_diagnostic("z.py")], "unused"), ([_diagnostic("a.go")], "unused")]
    )
    monkeypatch.setattr(audit, "run_check", dispatch)

    with pytest.raises(DiagnosticLimitError, match="collection limit"):
        audit.audit_checks(discover(tmp_path), _PLAN)
    assert dispatch.call_count == 2


def test_audit_propagates_missing_tool_without_returning_findings(
    tmp_path: Path,
    mixed_files: dict[Path, bytes],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    diagnostic = {
        "filename": str(tmp_path / "z.py"),
        "code": "F401",
        "message": "Unused import",
        "location": {"row": 1, "column": 1},
        "end_location": {"row": 1, "column": 2},
    }
    fake_ruff = Mock(
        return_value=subprocess.CompletedProcess([], 1, json.dumps([diagnostic]).encode())
    )
    monkeypatch.setattr(ruff_adapter, "require_ruff", lambda: "ruff")
    monkeypatch.setattr(ruff_adapter, "run_ruff", fake_ruff)
    monkeypatch.setattr(external_formatter, "executable", lambda name: None)

    with pytest.raises(external_formatter.ExternalFormatError, match="gofmt is required"):
        audit.audit_checks(discover(tmp_path), _PLAN)
    fake_ruff.assert_called_once()
    assert capsys.readouterr() == ("", "")
    assert {path: path.read_bytes() for path in mixed_files} == mixed_files


def test_duplicate_operations_are_rejected_before_execution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dispatch = Mock()
    monkeypatch.setattr(audit, "run_check", dispatch)
    duplicate = (*_PLAN, PlannedCheck(Language.python, CheckMode.native))
    with pytest.raises(PolicyError, match="Repeated audit operation for python"):
        audit.audit_checks(discover(tmp_path), duplicate)
    dispatch.assert_not_called()
