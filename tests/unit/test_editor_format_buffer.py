import os
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from codalume import cli
from codalume.source_io import MAX_SOURCE_BYTES

runner = CliRunner()


def test_editor_format_uses_unsaved_bytes_without_modifying_the_file(tmp_path, monkeypatch) -> None:
    suffix = ".exe" if os.name == "nt" else ""
    tool = Path(sys.executable).parent / f"ruff{suffix}"
    monkeypatch.setattr(cli, "require_analysis_tool", lambda *_: tool)
    source = tmp_path / "format é.py"
    source.write_bytes(b"value = 'saved'\n")
    result = runner.invoke(
        cli.app,
        ["format-buffer", str(tmp_path), f"--file={source.name}"],
        input='value= {"é":1}\n',
    )
    assert result.exit_code == 0 and result.stderr == ""
    assert result.stdout == 'value = {"é": 1}\n'
    assert source.read_bytes() == b"value = 'saved'\n"


@pytest.mark.parametrize("invalid", [b"\x00", b"\xff", b"x" * (MAX_SOURCE_BYTES + 1)])
def test_editor_format_rejects_unusable_buffers_without_starting_ruff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, invalid: bytes
) -> None:
    source = tmp_path / "source.py"
    source.write_bytes(b"pass\n")
    tool = Mock(side_effect=AssertionError("formatting should not start"))
    monkeypatch.setattr(cli, "require_analysis_tool", tool)
    result = runner.invoke(
        cli.app, ["format-buffer", str(tmp_path), "--file", source.name], input=invalid
    )
    assert result.exit_code == 2 and result.stdout == ""
    assert source.read_bytes() == b"pass\n"
    tool.assert_not_called()


def test_editor_format_rejects_excluded_paths(tmp_path, monkeypatch) -> None:
    source = tmp_path / "vendor" / "copy.py"
    source.parent.mkdir()
    source.write_bytes(b"pass\n")
    tool = Mock(side_effect=AssertionError("excluded source reached Ruff"))
    monkeypatch.setattr(cli, "require_analysis_tool", tool)
    result = runner.invoke(
        cli.app, ["format-buffer", str(tmp_path), "--file", "vendor/copy.py"], input="value=1\n"
    )
    assert result.exit_code == 2 and result.stdout == ""
    tool.assert_not_called()
