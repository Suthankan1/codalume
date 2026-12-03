import json
import os
import shutil
from pathlib import Path
from unittest.mock import Mock

import pytest
from jsonschema import Draft202012Validator
from typer.testing import CliRunner

from codalume import analysis, analysis_plan, diagnostics
from codalume.analysis_plan import AnalysisStep
from codalume.cli import app
from codalume.diagnostics import Diagnostic
from codalume.discovery import Language, SourceTree, executable
from codalume.managed_resolution import ToolResolution
from codalume.policy import CheckMode, PlannedCheck
from codalume.project_setup import ToolReadiness
from codalume.ruff_adapter import RuffError

runner = CliRunner()


def _schema() -> Draft202012Validator:
    path = Path(__file__).resolve().parents[2] / "docs/schemas/setup-analysis-v1.json"
    return Draft202012Validator(json.loads(path.read_text(encoding="utf-8")))


def test_analysis_keeps_partial_findings_and_bounded_machine_messages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    (root / "long.py").write_bytes(b"import os\n")
    (root / "example.go").write_bytes(b"package demo\nfunc F(){}\n")
    missing = ToolResolution(None, None, None, "Set up the requested tool.")
    ready = ToolResolution(root.parent / "selected-ruff", "path", "0.17.6", "Available.")
    monkeypatch.setattr(
        analysis_plan, "_resolve", lambda tool, root: ready if tool == "ruff" else missing
    )
    finding = Diagnostic("long.py", 1, 8, 1, 10, "F401", "Unused import.", "error")
    monkeypatch.setattr(analysis, "run_check", lambda *a, **kw: ([finding], ""))

    result = runner.invoke(app, ["analyze", str(root), "--format=json-v1"])

    assert result.exit_code == 2 and result.stderr == ""
    payload = json.loads(result.stdout)
    _schema().validate(payload)
    assert payload["result"]["outcome"] == "partial"
    assert [(item["id"], item["state"]) for item in payload["result"]["coverage"]] == [
        ("python:check", "analyzed"),
        ("python:readability", "analyzed"),
        ("go:check", "missing"),
    ]
    assert [item["code"] for item in payload["result"]["diagnostics"]["diagnostics"]] == ["F401"]


def test_failed_and_cancelled_steps_report_no_private_error_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = SourceTree(tmp_path, None, ())
    steps = [
        AnalysisStep(
            PlannedCheck(language, CheckMode.native),
            ToolReadiness(tool, (f"{language}:check",), "ready", "Ready."),
            tmp_path.parent / tool,
        )
        for language, tool in ((Language.python, "ruff"), (Language.java, "google-java-format"))
    ]
    run = Mock(side_effect=[RuffError("absolute private detail"), KeyboardInterrupt])
    monkeypatch.setattr(analysis, "run_check", run)
    result = analysis.run_analysis(workspace, steps)
    envelope = result.envelope()
    _schema().validate(envelope)
    assert result.exit_code == 2 and result.outcome == "cancelled"
    assert [(item.state, item.reason) for item in result.coverage] == [
        ("failed", "tool-failed"),
        ("skipped", "cancelled"),
    ]
    assert "absolute private detail" not in json.dumps(envelope)


def test_empty_analysis_returns_completed_empty_report(tmp_path: Path) -> None:
    result = runner.invoke(app, ["analyze", str(tmp_path), "--format=json-v1"])
    assert result.exit_code == 0
    envelope = json.loads(result.stdout)
    _schema().validate(envelope)
    assert envelope["result"] == {
        "outcome": "completed",
        "coverage": [],
        "diagnostics": {"schema_version": 2, "column_encoding": "utf-16", "diagnostics": []},
    }


def test_combined_budget_failure_discards_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    steps = [
        AnalysisStep(
            PlannedCheck(language, CheckMode.native),
            ToolReadiness(tool, (f"{language}:check",), "ready", "Ready."),
            tmp_path.parent / tool,
        )
        for language, tool in ((Language.python, "ruff"), (Language.java, "google-java-format"))
    ]
    finding = Diagnostic("file.py", 1, 1, 1, 2, "F401", "Unused import.", "error")
    monkeypatch.setattr(analysis, "run_check", lambda *a, **kw: ([finding], ""))
    monkeypatch.setattr(diagnostics, "_MAX_DIAGNOSTICS", 1)
    report = analysis.run_analysis(SourceTree(tmp_path, None, ()), steps)
    result = report.envelope()
    _schema().validate(result)
    assert report.outcome == "failed" and report.exit_code == 2
    assert "diagnostics" not in result["result"]


_FIXTURES = {
    "sample.py": b"import os\n",
    "sample.go": b"package demo\nfunc Run(){}\n",
    "Sample.java": b"class Sample{}\n",
    "sample.js": b'const item={key:"value"}\n',
    "sample.ts": b"const count:number=2\n",
    "sample.tf": b'variable "x"{\n default="value"\n}\n',
    "Sample.cs": b"public class Sample{public int X=1;}\n",
}


def test_seven_language_analysis_matches_explicit_audit(tmp_path: Path) -> None:
    names = ("ruff", "gofmt", "google-java-format", "biome", "terraform", "csharpier")
    missing = [name for name in names if executable(name) is None]
    if missing:
        pytest.skip(f"Seven-language execution requires {', '.join(missing)}.")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    private_tools = tmp_path / "go-sdk" / "bin"
    private_tools.mkdir(mode=0o700, parents=True)
    # Go uses pkg/tool to recognize a relocated SDK before inspecting gofmt.
    (private_tools.parent / "pkg" / "tool").mkdir(parents=True)
    # Hosted SDK caches can have shared writable ancestors. Run the same pinned tools
    # from a private fixture directory so this tests a valid trusted installation.
    for name in ("gofmt", "go"):
        installed = executable(name)
        if installed is not None:
            copy = private_tools / Path(installed).name
            shutil.copyfile(installed, copy)
            copy.chmod(0o700)
    env = {"PATH": str(private_tools) + os.pathsep + os.environ.get("PATH", "")}
    for name, source in _FIXTURES.items():
        (workspace / name).write_bytes(source)
    audit = runner.invoke(
        app,
        [
            "audit",
            str(workspace),
            "--format=json-v2",
            *(f"--check={language}" for language in Language),
        ],
        env=env,
    )
    result = runner.invoke(app, ["analyze", str(workspace), "--format=json-v1"], env=env)
    envelope = json.loads(result.stdout)
    unavailable = [
        (item["id"], item["message"])
        for item in envelope["result"]["coverage"]
        if item["state"] != "analyzed"
    ]
    assert result.exit_code == audit.exit_code == 1, (unavailable, audit.stderr)
    _schema().validate(envelope)
    assert envelope["result"]["outcome"] == "completed"
    assert envelope["result"]["diagnostics"] == json.loads(audit.stdout)
    assert {name: (workspace / name).read_bytes() for name in _FIXTURES} == _FIXTURES
