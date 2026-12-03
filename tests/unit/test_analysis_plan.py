import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from jsonschema import Draft202012Validator
from typer.testing import CliRunner

from codalume import analysis_plan
from codalume.analysis_plan import plan_analysis
from codalume.cli import app
from codalume.discovery import Language, SourceTree
from codalume.managed_resolution import ToolResolution
from codalume.policy import CheckMode, PolicyError


def test_default_plan_selects_all_nonempty_languages_and_reuses_tool_resolution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = ("a.ts", "a.py", "a.cs", "a.java", "a.tf", "a.go", "a.js")
    sources = SourceTree(tmp_path, None, tuple(map(Path, names)))
    executable = tmp_path.parent / "pinned-tool"
    resolve = Mock(return_value=ToolResolution(executable, "path", None, "Available."))
    monkeypatch.setattr(analysis_plan, "_resolve", resolve)
    steps = plan_analysis(sources)
    assert [step.check.language for step in steps if step.check is not None] == list(Language)
    assert [step.check.mode for step in steps if step.check is not None] == [
        CheckMode.isolated,
        CheckMode.native,
        CheckMode.native,
        CheckMode.isolated,
        CheckMode.isolated,
        CheckMode.native,
        CheckMode.native,
    ]
    assert all(step.executable == executable and step.readiness.state == "ready" for step in steps)
    assert [call.args[0] for call in resolve.call_args_list].count("biome") == 1


def test_policy_precedence_and_scope_filtering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (tmp_path / ".codalume.toml").write_text(
        'version = 1\n[[checks]]\nlanguage = "go"\n'
        '[[checks]]\nlanguage = "javascript"\nmode = "isolated-lint"\n',
        encoding="utf-8",
    )
    (workspace / ".codalume.toml").write_text("ignored nested policy", encoding="utf-8")
    sources = SourceTree(workspace, tmp_path, (Path("sample.py"), Path("sample.js")))
    monkeypatch.setattr(
        analysis_plan,
        "_resolve",
        lambda tool, root: ToolResolution(root.parent / tool, "path", None, "Available."),
    )
    (selected,) = plan_analysis(sources, use_policy=True)
    assert selected.readiness.scopes == ("javascript:lint",)
    assert selected.check.mode == CheckMode.isolated_lint
    assert [record.readiness.scopes for record in plan_analysis(sources)] == [
        ("python:check",),
        ("javascript:check",),
    ]
    with pytest.raises(PolicyError, match="either --policy or --language"):
        plan_analysis(sources, use_policy=True, selectors=["python"])


def test_plan_reports_missing_and_explicit_unsupported_languages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "sample.py").write_bytes(b"print(1)\n")
    monkeypatch.setattr(
        analysis_plan,
        "_resolve",
        lambda *_: ToolResolution(None, None, None, "Missing pinned tool."),
    )
    result = CliRunner().invoke(
        app,
        [
            "analyze",
            str(tmp_path),
            "--plan",
            "--format=json-v1",
            "--language=python",
            "--language=rust",
        ],
    )
    assert result.exit_code == 2 and result.stderr == ""
    envelope = json.loads(result.stdout)
    schema = Path(__file__).resolve().parents[2] / "docs/schemas/setup-analysis-v1.json"
    Draft202012Validator(json.loads(schema.read_text(encoding="utf-8"))).validate(envelope)
    assert envelope["result"]["outcome"] == "blocked"
    assert [(row["id"], row["state"]) for row in envelope["result"]["coverage"]] == [
        ("python:check", "missing"),
        ("python:readability", "ready"),
        ("rust:check", "unsupported"),
    ]
    assert envelope["extensions"]["plan"] == [
        {"scope": "python:check", "mode": "isolated", "tool": "ruff"},
        {"scope": "python:readability", "mode": "builtin", "tool": "builtin"},
    ]


def test_empty_project_plans_successfully_without_tool_resolution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    unexpected = Mock(side_effect=AssertionError("empty scope must not invoke tools"))
    monkeypatch.setattr(analysis_plan, "_resolve", unexpected)
    result = CliRunner().invoke(app, ["analyze", str(tmp_path), "--plan"])
    assert result.exit_code == 0 and result.stdout == "No supported source scopes found.\n"
    unexpected.assert_not_called()
