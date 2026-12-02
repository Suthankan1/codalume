from pathlib import Path

from pytest import mark, param
from typer.testing import CliRunner

from codalume.cli import app

runner = CliRunner()


@mark.parametrize(
    ("command", "options", "message"),
    [
        *(
            param(
                "check",
                [f"--language={language}", "--isolated", "--format=json"],
                "--isolated is only available",
                id=f"check-isolated-{language}",
            )
            for language in ("go", "java", "terraform", "csharp")
        ),
        param("check", ["--lint", "--isolated"], "Use --lint --isolated", id="lint-python"),
        param("check", ["--language=go", "--lint"], "Use --lint --isolated", id="lint-go"),
        param("check", ["--language=typescript", "--lint"], "Use --lint --isolated", id="lint-ts"),
        param(
            "format",
            ["--language=java", "--isolated"],
            "--isolated is only available",
            id="format-java",
        ),
        param(
            "format",
            ["--diff", "--write"],
            "Choose one of --diff and --write",
            id="format-conflict",
        ),
        param("fix", ["--diff", "--write"], "Choose one of --diff and --write", id="fix-conflict"),
        param(
            "readability",
            ["--language=go"],
            "requires an explicit --max-parameters",
            id="readability-go-missing-limit",
        ),
        param(
            "readability",
            ["--language=go", "--max-nesting=-1"],
            "Invalid value",
            id="readability-go-negative-nesting",
        ),
    ],
)
def test_invalid_options_are_rejected_before_discovery(
    tmp_path: Path, command: str, options: list[str], message: str
) -> None:
    result = runner.invoke(app, [command, str(tmp_path / "missing"), *options])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert message in result.stderr


@mark.parametrize(
    ("command", "options"),
    [
        param("check", [], id="check-default"),
        param("check", ["--language=go"], id="check-go"),
        param("check", ["--isolated"], id="check-isolated-python"),
        param("check", ["--language=javascript", "--isolated"], id="check-isolated-js"),
        param("check", ["--language=typescript", "--lint", "--isolated"], id="lint-ts"),
        param("format", ["--language=javascript", "--isolated", "--diff"], id="format-js"),
        param("fix", ["--isolated", "--diff"], id="fix-python"),
        param("readability", ["--language=go", "--max-parameters=1"], id="readability-go"),
        param("readability", ["--language=go", "--max-function-lines=1"], id="readability-go-span"),
        param("readability", ["--language=go", "--max-nesting=0"], id="readability-go-nesting"),
    ],
)
def test_supported_options_run_in_empty_scopes(
    tmp_path: Path, command: str, options: list[str]
) -> None:
    result = runner.invoke(app, [command, str(tmp_path), *options])
    assert result.exit_code == 0
    assert result.stderr == ""
