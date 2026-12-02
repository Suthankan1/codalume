import json
import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume.cli import app

runner = CliRunner()


def test_readability_reports_explainable_size_and_depth_without_ruff(tmp_path, monkeypatch) -> None:
    source = tmp_path / "example.py"
    before = (
        "async def foo(values):\n"
        "    for value in values:\n"
        "        if value:\n"
        "            print(value)\n"
    )
    source.write_text(before, encoding="utf-8")
    monkeypatch.setenv("PATH", "")
    result = runner.invoke(
        app,
        [
            "readability",
            str(tmp_path),
            "--format=json",
            "--max-function-lines=2",
            "--max-nesting=1",
        ],
    )
    assert result.exit_code == 1
    findings = json.loads(result.stdout)["diagnostics"]
    assert [(d["code"], d["path"], d["line"], d["column"]) for d in findings] == [
        ("PY001", "example.py", 1, 1),
        ("PY002", "example.py", 3, 9),
    ]
    assert all(d["severity"] == "warning" and "Consider" in d["message"] for d in findings)
    assert source.read_text(encoding="utf-8") == before


def test_elif_and_nested_functions_have_independent_depth(tmp_path: Path) -> None:
    (tmp_path / "functions.py").write_text(
        "def outer(flag):\n"
        "    if flag == 1:\n"
        "        return 1\n"
        "    elif flag == 2:\n"
        "        return 2\n"
        "    else:\n"
        "        def inner():\n"
        "            for value in range(2):\n"
        "                if value:\n"
        "                    return value\n"
        "        return inner()\n",
        encoding="utf-8",
    )
    result = runner.invoke(app, ["readability", str(tmp_path), "--format=json", "--max-nesting=1"])
    assert result.exit_code == 1
    findings = json.loads(result.stdout)["diagnostics"]
    assert [finding["code"] for finding in findings] == ["PY002"]
    assert findings[0]["line"] == 9
    assert "'inner'" in findings[0]["message"]


def test_nearest_project_settings_and_cli_override(tmp_path: Path) -> None:
    git = shutil.which("git")
    if git is None:
        pytest.skip("Git is required for working-tree config tests")
    subprocess.run([git, "init"], cwd=tmp_path, check=True, capture_output=True)
    (tmp_path / "pyproject.toml").write_text(
        "[tool.codalume.readability]\nmax-function-lines = 1\n", encoding="utf-8"
    )
    subdir = tmp_path / "src"
    subdir.mkdir()
    (subdir / "example.py").write_text("def f():\n    pass\n", encoding="utf-8")
    args = ["readability", str(subdir), "--format=json"]

    from_root = runner.invoke(app, args)
    assert from_root.exit_code == 1
    assert json.loads(from_root.stdout)["diagnostics"][0]["code"] == "PY001"
    overridden = runner.invoke(app, [*args, "--max-function-lines=2"])
    assert overridden.exit_code == 0
    (subdir / "pyproject.toml").write_text(
        "[tool.codalume.readability]\nmax-function-lines = 2\n", encoding="utf-8"
    )
    assert runner.invoke(app, args).exit_code == 0


def test_parameter_count_is_opt_in_and_counts_each_declared_kind(tmp_path: Path) -> None:
    source = tmp_path / "example.py"
    source.write_text(
        "async def example(first, /, second, *rest, keyword, **options):\n    pass\n",
        encoding="utf-8",
    )
    args = ["readability", str(tmp_path), "--format=json"]

    default = runner.invoke(app, args)
    assert default.exit_code == 0
    assert json.loads(default.stdout)["diagnostics"] == []

    configured = runner.invoke(app, [*args, "--max-parameters=4"])
    assert configured.exit_code == 1
    finding = json.loads(configured.stdout)["diagnostics"][0]
    assert (finding["code"], finding["path"], finding["line"]) == ("PY003", "example.py", 1)
    assert "declares 5 parameters (limit 4)" in finding["message"]


def test_parameter_count_uses_project_threshold_and_cli_override(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        "[tool.codalume.readability]\nmax-parameters = 0\n", encoding="utf-8"
    )
    (tmp_path / "example.py").write_text("def example(value):\n    pass\n", encoding="utf-8")
    args = ["readability", str(tmp_path), "--format=json"]

    configured = runner.invoke(app, args)
    assert configured.exit_code == 1
    assert json.loads(configured.stdout)["diagnostics"][0]["code"] == "PY003"
    assert runner.invoke(app, [*args, "--max-parameters=1"]).exit_code == 0


@pytest.mark.parametrize("value", ["true", "-1", '"2"'])
@pytest.mark.parametrize("setting", ["max-nesting", "max-parameters"])
def test_invalid_settings_fail_without_json_stdout(
    tmp_path: Path, setting: str, value: str
) -> None:
    (tmp_path / "pyproject.toml").write_text(
        f"[tool.codalume.readability]\n{setting} = {value}\n", encoding="utf-8"
    )
    result = runner.invoke(app, ["readability", str(tmp_path), "--format=json"])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert f"{setting} must be a nonnegative integer" in result.stderr


def test_parse_errors_are_normalized_even_with_valid_files(tmp_path: Path) -> None:
    (tmp_path / "broken.py").write_text("def broken(:\n", encoding="utf-8")
    (tmp_path / "valid.py").write_text("def valid():\n    pass\n", encoding="utf-8")
    result = runner.invoke(app, ["readability", str(tmp_path), "--format=json"])
    assert result.exit_code == 1
    diagnostic = json.loads(result.stdout)["diagnostics"][0]
    assert diagnostic["path"] == "broken.py"
    assert diagnostic["code"] == "PY000"
    assert diagnostic["severity"] == "error"
    assert diagnostic["line"] == 1
