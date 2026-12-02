import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume import external_formatter
from codalume.cli import app
from codalume.discovery import executable

runner = CliRunner()


@pytest.mark.skipif(executable("gofmt") is None, reason="gofmt is unavailable")
@pytest.mark.parametrize("output", ["text", "json", "github"])
def test_audit_reports_mixed_findings_and_clean_scopes(tmp_path: Path, output: str) -> None:
    files = {
        tmp_path / "app.py": b"import os\n",
        tmp_path / "app.go": b"package demo\nfunc Run(){}\n",
    }
    for path, source in files.items():
        path.write_bytes(source)
    args = ["audit", str(tmp_path), "--check", "python", "--check", "go", "--format", output]
    result = runner.invoke(app, args)

    assert result.exit_code == 1
    assert result.stderr == ""
    if output == "json":
        report = json.loads(result.stdout)
        assert report["schema_version"] == 1
        assert [(row["path"], row["code"]) for row in report["diagnostics"]] == [
            ("app.go", "GO001"),
            ("app.py", "F401"),
        ]
    elif output == "github":
        lines = result.stdout.splitlines()
        assert len(lines) == 2
        assert lines[0].startswith("::warning file=app.go,")
        assert lines[1].startswith("::error file=app.py,")
    else:
        lines = result.stdout.splitlines()
        assert len(lines) == 2
        assert lines[0].startswith("app.go:2:1 GO001 ")
        assert lines[1].startswith("app.py:1:8 F401 ")
    assert {path: path.read_bytes() for path in files} == files

    (tmp_path / "app.py").write_bytes(b"print('hello')\n")
    (tmp_path / "app.go").write_bytes(b"package demo\n\nfunc Run() {}\n")
    clean = runner.invoke(app, args)
    assert clean.exit_code == 0
    assert clean.stderr == ""
    if output == "json":
        assert json.loads(clean.stdout) == {"schema_version": 1, "diagnostics": []}
    else:
        assert clean.stdout == ("No findings.\n" if output == "text" else "")


def test_audit_missing_tool_discards_earlier_findings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "app.py").write_bytes(b"import os\n")
    (tmp_path / "app.go").write_bytes(b"package example\n")
    monkeypatch.setattr(external_formatter, "executable", lambda _: None)

    result = runner.invoke(
        app, ["audit", str(tmp_path), "--check=python", "--check=go", "--format=json"]
    )

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "gofmt is required" in result.stderr


def test_audit_policy_is_scoped_to_git_root_and_cli_plan_ignores_it(tmp_path: Path) -> None:
    git = executable("git")
    if git is None:
        pytest.skip("Git is required for working-tree scope tests")
    subprocess.run([git, "init"], cwd=tmp_path, check=True, capture_output=True)
    nested = tmp_path / "nested folder"
    nested.mkdir()
    policy = tmp_path / ".codalume.toml"
    policy.write_text('version = 1\n[[checks]]\nlanguage = "python"\n', encoding="utf-8")
    (nested / ".codalume.toml").write_text("malformed", encoding="utf-8")
    (tmp_path / "outside.py").write_bytes(b"import sys\n")
    (nested / "inside.py").write_bytes(b"import os\n")
    args = ["audit", str(nested), "--format=github"]

    result = runner.invoke(app, [*args, "--policy"])
    assert result.exit_code == 1
    assert result.stderr == ""
    assert result.stdout == (
        "::error file=nested folder/inside.py,line=1,col=8,title=F401::`os` imported but unused\n"
    )

    policy.write_text("malformed", encoding="utf-8")
    explicit = runner.invoke(app, [*args, "--check=python"])
    assert explicit.exit_code == 1
    assert explicit.stderr == ""
    assert explicit.stdout == result.stdout


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ([], "Choose one of --policy"),
        (["--policy", "--check=go"], "Choose one of --policy"),
        (["--check=python:"], "unsupported mode for python"),
        (["--check=javascript:native"], "unsupported mode for javascript"),
        (["--check=rust"], "unsupported or missing language"),
        (["--check=go", "--check=go:native"], "Repeated audit operation for go"),
        (["--check=go"] * 10, "between 1 and 9 checks"),
        (["--policy"], "Expected .codalume.toml"),
    ],
)
def test_invalid_audit_plans_have_no_partial_stdout(
    tmp_path: Path, options: list[str], message: str
) -> None:
    result = runner.invoke(app, ["audit", str(tmp_path), "--format=json", *options])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert message in result.stderr
