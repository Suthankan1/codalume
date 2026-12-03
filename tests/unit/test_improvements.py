import os
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume import cli, improvements, source_edit

runner = CliRunner()
_ORIGINAL = b"import os\n\nvalue=1\n"
_UPDATED = b"value = 1\n"
_NEEDS_WRITE = pytest.mark.skipif(
    not source_edit.supports_write(), reason="guarded writes unavailable"
)


@pytest.fixture(autouse=True)
def pinned_ruff(monkeypatch: pytest.MonkeyPatch) -> None:
    suffix = ".exe" if os.name == "nt" else ""
    ruff = Path(sys.executable).parent / f"ruff{suffix}"
    if not ruff.is_file():
        pytest.skip("Pinned development Ruff is unavailable")
    monkeypatch.setattr(improvements, "require_analysis_tool", lambda *_: ruff)
    monkeypatch.setattr(cli, "require_analysis_tool", lambda *_: ruff)


def test_preview_combines_safe_fixes_then_format_without_writing(tmp_path: Path) -> None:
    source = tmp_path / "selected.py"
    source.write_bytes(_ORIGINAL)
    preview = runner.invoke(cli.app, ["improve", str(tmp_path), "--file", source.name])

    assert preview.exit_code == 1 and "Review token " in preview.stderr
    assert "-import os" in preview.stdout and "+value = 1" in preview.stdout
    assert source.read_bytes() == _ORIGINAL


@_NEEDS_WRITE
def test_format_only_approval_keeps_unselected_files_and_reports_remaining_lint(
    tmp_path: Path,
) -> None:
    chosen, other, excluded = (
        tmp_path / name for name in ("chosen.py", "other.py", "vendor/copy.py")
    )
    excluded.parent.mkdir()
    for file in (chosen, other, excluded):
        file.write_bytes(_ORIGINAL)
    args = ["improve", str(tmp_path), "--operation", "format", "--file", chosen.name]
    preview = runner.invoke(cli.app, args)
    token = preview.stderr.split()[-1]
    assert preview.exit_code == 1 and "-import os" not in preview.stdout

    result = runner.invoke(cli.app, [*args, "--apply", token])

    assert result.exit_code == 1 and result.stderr == ""
    assert "Updated 1 file." in result.stdout and "F401" in result.stdout
    assert other.name not in result.stdout
    assert chosen.read_bytes() == b"import os\n\nvalue = 1\n"
    assert other.read_bytes() == excluded.read_bytes() == _ORIGINAL


@_NEEDS_WRITE
def test_preview_rejects_replaced_source_and_a_different_operation(tmp_path: Path) -> None:
    source = tmp_path / "source.py"
    source.write_bytes(_ORIGINAL)
    args = ["improve", str(tmp_path)]
    token = runner.invoke(cli.app, args).stderr.split()[-1]

    wrong_operation = runner.invoke(cli.app, [*args, "--operation", "fix", "--apply", token])
    assert wrong_operation.exit_code == 2 and "preview changed" in wrong_operation.stderr
    replacement = tmp_path / "replacement"
    replacement.write_bytes(_ORIGINAL)
    replacement.replace(source)
    stale = runner.invoke(cli.app, [*args, "--apply", token])
    assert stale.exit_code == 2 and "preview changed" in stale.stderr
    assert source.read_bytes() == _ORIGINAL
    fresh = runner.invoke(cli.app, args).stderr.split()[-1]
    result = runner.invoke(cli.app, [*args, "--apply", fresh])
    assert result.exit_code == 0 and "No remaining lint findings." in result.stdout
    assert source.read_bytes() == _UPDATED


@_NEEDS_WRITE
@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (OSError("fixture write failure"), "after updating 1 file"),
        (KeyboardInterrupt(), "confirming 1 update"),
    ],
)
def test_apply_preserves_completed_files_on_failure_or_cancellation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: BaseException, message: str
) -> None:
    first, second = tmp_path / "a.py", tmp_path / "b.py"
    for file in (first, second):
        file.write_bytes(_ORIGINAL)
    args = ["improve", str(tmp_path)]
    token = runner.invoke(cli.app, args).stderr.split()[-1]
    original_replace = source_edit._replace

    def fail_second(root: Path, change: source_edit.SourceChange) -> None:
        if change.file.name == second.name:
            raise failure
        original_replace(root, change)

    monkeypatch.setattr(source_edit, "_replace", fail_second)
    result = runner.invoke(cli.app, [*args, "--apply", token])

    assert result.exit_code == 2 and message in result.stderr
    assert first.read_bytes() == _UPDATED and second.read_bytes() == _ORIGINAL
