import json
from pathlib import Path

from typer.testing import CliRunner

from codalume import diagnostics
from codalume.cli import app

EXAMPLE = Path(__file__).resolve().parents[2] / "docs/examples/diagnostics-v1.json"


def test_documented_json_report_and_empty_output_on_error(tmp_path, monkeypatch) -> None:
    nested = tmp_path / "λ samples"
    nested.mkdir()
    (nested / "space name.py").write_text(
        "def choose(value):\n    if value:\n        return 1\n    return 0\n",
        encoding="utf-8",
    )
    (tmp_path / "a invalid.py").write_text("value = )\n", encoding="utf-8")
    args = [
        "readability",
        str(tmp_path),
        "--format=json",
        "--max-function-lines=2",
        "--max-nesting=0",
        "--max-parameters=0",
    ]
    runner = CliRunner()

    result = runner.invoke(app, args)

    assert result.exit_code == 1, result.stderr
    assert result.stderr == ""
    report = json.loads(result.stdout)
    assert report == json.loads(EXAMPLE.read_text(encoding="utf-8"))
    for finding in report["diagnostics"]:
        assert all(
            type(finding[key]) is int and finding[key] > 0
            for key in ("line", "column", "end_line", "end_column")
        )

    monkeypatch.setattr(diagnostics, "_MAX_DIAGNOSTICS", 1)
    exceeded = runner.invoke(app, args)
    assert exceeded.exit_code == 2
    assert exceeded.stdout == ""
    assert "report exceeds the collection limit" in exceeded.stderr
