import json
from pathlib import Path

from pytest import MonkeyPatch, mark, param
from typer.testing import CliRunner

from codalume.cli import app

runner = CliRunner()


@mark.parametrize(
    ("command", "options", "suffix"),
    [
        *(
            param(command, [f"--language={language}"], suffix, id=f"{command}-{language}")
            for command in ("check", "format")
            for language, suffix in (
                ("python", ".py"),
                ("go", ".go"),
                ("java", ".java"),
                ("javascript", ".js"),
                ("typescript", ".ts"),
                ("terraform", ".tf"),
                ("csharp", ".cs"),
            )
        ),
        param("fix", [], ".py", id="fix-python"),
        param("check", ["--language=javascript", "--lint", "--isolated"], ".js", id="lint-js"),
        param("check", ["--language=typescript", "--lint", "--isolated"], ".ts", id="lint-ts"),
        param("readability", ["--language=go", "--max-parameters=1"], ".go", id="readability-go"),
    ],
)
def test_native_adapter_requires_tools_only_for_matching_sources(
    tmp_path: Path, monkeypatch: MonkeyPatch, command: str, options: list[str], suffix: str
) -> None:
    monkeypatch.setenv("PATH", "")
    report = command in {"check", "readability"}
    args = [command, str(tmp_path), *options, *(["--format=json"] if report else ["--diff"])]

    empty = runner.invoke(app, args)
    unrelated = ".go" if suffix == ".py" else ".py"
    (tmp_path / f"unrelated{unrelated}").write_bytes(b"invalid source\n")
    mixed = runner.invoke(app, args)
    for result in (empty, mixed):
        assert result.exit_code == 0
        assert result.stderr == ""
        if report:
            assert json.loads(result.stdout) == {"schema_version": 1, "diagnostics": []}
        else:
            assert result.stdout == ""

    (tmp_path / f"matching{suffix}").write_bytes(b"content\n")
    missing_tool = runner.invoke(app, args)
    assert missing_tool.exit_code == 2
    assert missing_tool.stdout == ""
    assert "PATH" in missing_tool.stderr


def test_python_readability_validates_settings_in_an_empty_scope(tmp_path: Path) -> None:
    args = ["readability", str(tmp_path), "--format=json"]
    clean = runner.invoke(app, args)
    assert clean.exit_code == 0
    assert json.loads(clean.stdout)["diagnostics"] == []

    (tmp_path / "pyproject.toml").write_bytes(b"[tool.codalume.readability\n")
    invalid = runner.invoke(app, args)
    assert invalid.exit_code == 2
    assert invalid.stdout == ""
    assert "Invalid TOML" in invalid.stderr
