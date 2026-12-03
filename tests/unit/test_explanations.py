import json
import runpy
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume import cli
from codalume.analysis import AnalysisResult
from codalume.diagnostics import Diagnostic
from codalume.explanations import explain
from codalume.project_setup import ToolReadiness


def test_analysis_explanations_preserve_locations_and_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    findings = [
        Diagnostic("module.py", 2, 8, 2, 10, "F401", "Unused os import.", "error"),
        Diagnostic("other.py", 3, 1, 3, 2, "NEW999", "A tool message.", "error"),
    ]
    scope = ToolReadiness("ruff", ("python:check",), "analyzed", "Analysis completed.")
    monkeypatch.setattr(
        cli, "run_analysis", lambda *_: AnalysisResult("completed", [scope], findings)
    )
    runner = CliRunner()
    args = ["analyze", str(tmp_path)]
    detailed = runner.invoke(cli.app, [*args, "--explain"])
    normal = runner.invoke(cli.app, args)
    machine = runner.invoke(cli.app, [*args, "--format=json-v1"])
    detailed_machine = runner.invoke(cli.app, [*args, "--format=json-v1", "--explain"])

    assert detailed.exit_code == normal.exit_code == machine.exit_code == 1
    assert detailed_machine.exit_code == 1
    normal_payload = json.loads(machine.stdout)
    detailed_payload = json.loads(detailed_machine.stdout)
    normal_payload.pop("request_id")
    detailed_payload.pop("request_id")
    assert normal_payload == detailed_payload
    assert "Unused import. An unused name" not in normal.stdout
    assert detailed.stdout == (
        "ruff analyzed (python:check). Analysis completed.\n"
        "python error lint (2)\n"
        "  module.py:2:8 F401 Unused os import.\n"
        "    Unused import. An unused name can hide dependencies and add import-time work.\n"
        "    Check whether the import is needed for side effects or part of the public API. "
        "Ruff may offer a safe change. Review the patch with codalume fix --diff.\n"
        "  other.py:3:1 NEW999 A tool message.\n"
        "    Tool diagnostic. The tool supplied the finding shown above.\n"
        "    Look up the rule code in the tool's documentation and review the reported location. "
        "Safe fix availability is unknown.\n"
        "Analysis completed. 2 findings.\n"
    )


@pytest.mark.parametrize(
    ("path", "code", "formatting", "expected"),
    [
        ("pkg/__init__.py", "F401", False, "can change the public API"),
        ("example.py", "F821", False, "no automatic fix"),
        ("example.py", "PY002", False, "no automatic fix"),
        ("example.js", "lint/suspicious/noDoubleEquals", False, "automatic change unsafe"),
        ("example.go", "GO001", True, "formatter preview is available"),
    ],
)
def test_rule_explanations_report_fix_limits(
    path: str, code: str, formatting: bool, expected: str
) -> None:
    finding = Diagnostic(path, 1, 1, 1, 2, code, "Message.", "warning")
    assert expected in explain(finding, formatting=formatting).fix


def test_editor_explanation_catalog_matches_cli_rules() -> None:
    root = Path(__file__).resolve().parents[2]
    generator = runpy.run_path(str(root / "scripts/export_vscode_explanations.py"))
    catalog = root / "editors/vscode/src/explanations.generated.ts"
    assert catalog.read_text(encoding="utf-8") == generator["editor_catalog"]()
