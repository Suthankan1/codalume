import os
import stat
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume import cli, source_edit
from codalume.cli import app
from codalume.discovery import discover
from codalume.ruff_adapter import propose_changes
from codalume.source_edit import apply_changes, supports_write
from codalume.source_io import SourceError

runner = CliRunner()
requires_write = pytest.mark.skipif(not supports_write(), reason="write requires openat support")


def test_format_check_and_diff_use_config_and_leave_source_unchanged(tmp_path: Path) -> None:
    (tmp_path / "ruff.toml").write_text('[format]\nquote-style = "single"\n', encoding="utf-8")
    source = tmp_path / "file.py"
    source.write_bytes(b'x="test"')
    check = runner.invoke(app, ["format", str(tmp_path)])
    assert check.exit_code == 1
    assert check.stdout == "Would change file.py\n"
    diff = runner.invoke(app, ["format", str(tmp_path), "--diff"])
    assert diff.exit_code == 1
    assert "--- a/file.py\n+++ b/file.py\n" in diff.stdout
    assert '-x="test"\n\\ No newline at end of file\n' in diff.stdout
    assert "+x = 'test'\n" in diff.stdout
    assert source.read_bytes() == b'x="test"'


def test_format_reports_invalid_source_without_partial_preview(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_bytes(b"x=1\n")
    (tmp_path / "z.py").write_bytes(b"def x(:\n")
    result = runner.invoke(app, ["format", str(tmp_path), "--diff"])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "z.py" in result.stderr


def test_format_rejects_output_too_large_to_check_again(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "file.py"
    source.write_bytes(b"x=1\n")
    monkeypatch.setattr(source_edit, "MAX_SOURCE_BYTES", 5)

    result = runner.invoke(app, ["format", str(tmp_path), "--diff"])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "Proposed output for 'file.py' exceeds" in result.stderr
    assert source.read_bytes() == b"x=1\n"


@pytest.mark.parametrize("mode", ["--diff", pytest.param("--write", marks=requires_write)])
def test_format_exceeding_edit_budget_applies_nothing(
    tmp_path: Path, monkeypatch, mode: str
) -> None:
    for file in ("a.py", "z.py"):
        (tmp_path / file).write_bytes(b"x=1\n")
    # Each change retains 4 original and 6 formatted bytes.
    monkeypatch.setattr(source_edit, "_MAX_CHANGE_BYTES", 10)

    result = runner.invoke(app, ["format", str(tmp_path), mode])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "at 'z.py'. Select a smaller directory." in result.stderr
    assert (tmp_path / "a.py").read_bytes() == (tmp_path / "z.py").read_bytes() == b"x=1\n"
    assert not list(tmp_path.glob(".codalume-*.tmp"))


@requires_write
def test_format_write_only_changes_selected_files_and_preserves_mode(tmp_path: Path) -> None:
    (tmp_path / "ruff.toml").write_text('exclude = ["skip.py"]\n', encoding="utf-8")
    source = tmp_path / "file.py"
    source.write_bytes(b"x=1\r\n")
    source.chmod(0o750)
    skipped = tmp_path / "skip.py"
    skipped.write_bytes(b"y=2\n")
    result = runner.invoke(app, ["format", str(tmp_path), "--write"])
    assert result.exit_code == 0
    assert result.stdout == "Updated 1 file.\n"
    assert source.read_bytes() == b"x = 1\r\n"
    assert stat.S_IMODE(source.stat().st_mode) == 0o750
    assert skipped.read_bytes() == b"y=2\n"
    assert not list(tmp_path.glob(".codalume-*.tmp"))
    assert runner.invoke(app, ["format", str(tmp_path)]).exit_code == 0


@requires_write
def test_stale_edit_aborts_before_any_write(tmp_path: Path) -> None:
    first = tmp_path / "a.py"
    last = tmp_path / "z.py"
    first.write_bytes(b"x=1\n")
    last.write_bytes(b"x=2\n")
    sources = discover(tmp_path)
    changes = propose_changes(sources, lint_fixes=False)
    last.write_bytes(b"x=3\n")

    with pytest.raises(SourceError, match=r"z\.py.*updating 0 files.*Source changed"):
        apply_changes(sources.root, changes)
    assert first.read_bytes() == b"x=1\n"
    assert last.read_bytes() == b"x=3\n"


@requires_write
def test_write_rejects_special_permission_bits_before_replacing_any_file(tmp_path: Path) -> None:
    first = tmp_path / "a.py"
    last = tmp_path / "z.py"
    for file in (first, last):
        file.write_bytes(b"x=1\n")
    last.chmod(0o1755)

    result = runner.invoke(app, ["format", str(tmp_path), "--write"])

    assert result.exit_code == 2
    assert "after updating 0 files" in result.stderr
    assert "special permission bits" in result.stderr
    assert first.read_bytes() == last.read_bytes() == b"x=1\n"
    assert stat.S_IMODE(last.stat().st_mode) == 0o1755
    assert not list(tmp_path.glob(".codalume-*.tmp"))


@requires_write
def test_replacement_links_are_rejected(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    source = root / "file.py"
    source.write_bytes(b"x=1\n")
    outside = tmp_path / "outside.py"
    outside.write_bytes(b"y=3\n")
    sources = discover(root)
    changes = propose_changes(sources, lint_fixes=False)
    source.unlink()
    source.symlink_to(outside)

    with pytest.raises(SourceError, match="Source changed"):
        apply_changes(sources.root, changes)
    assert source.is_symlink()
    assert outside.read_bytes() == b"y=3\n"

    source.unlink()
    os.link(outside, source)
    with pytest.raises(SourceError, match="multiple hard links"):
        apply_changes(sources.root, propose_changes(sources, lint_fixes=False))
    assert outside.read_bytes() == b"y=3\n"


def test_fix_uses_only_safe_lint_edits_and_does_not_format(tmp_path: Path) -> None:
    (tmp_path / "ruff.toml").write_text("unsafe-fixes = true\n", encoding="utf-8")
    source = tmp_path / "file.py"
    before = b"import os\n\ndef func():\n    unused = 1\n    return  {'a': 'b'}\n"
    source.write_bytes(before)
    result = runner.invoke(app, ["fix", str(tmp_path), "--diff"])
    assert result.exit_code == 1
    assert "-import os" in result.stdout
    assert "-    unused" not in result.stdout
    assert "-    return" not in result.stdout
    assert source.read_bytes() == before


@requires_write
def test_fix_write_applies_only_safe_edits(tmp_path: Path) -> None:
    source = tmp_path / "file.py"
    source.write_bytes(b"import os\nx=1\n")
    result = runner.invoke(app, ["fix", str(tmp_path), "--write"])
    assert result.exit_code == 0
    assert source.read_bytes() == b"x=1\n"


def test_fix_refuses_native_configuration_that_promotes_unsafe_edits(tmp_path: Path) -> None:
    (tmp_path / "ruff.toml").write_text('[lint]\nextend-safe-fixes = ["F841"]\n', encoding="utf-8")
    source = tmp_path / "file.py"
    original = b"def func():\n    unused = 1\n"
    source.write_bytes(original)
    result = runner.invoke(app, ["fix", str(tmp_path), "--diff"])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "lint.extend-safe-fixes" in result.stderr
    assert source.read_bytes() == original


def test_isolated_fix_uses_default_fix_safety(tmp_path: Path) -> None:
    (tmp_path / "ruff.toml").write_text('[lint]\nextend-safe-fixes = ["F841"]\n', encoding="utf-8")
    source = tmp_path / "file.py"
    original = b"import os\n\ndef func():\n    unused = 1\n"
    source.write_bytes(original)

    result = runner.invoke(app, ["fix", str(tmp_path), "--isolated", "--diff"])

    assert result.exit_code == 1
    assert "-import os" in result.stdout
    assert "-    unused" not in result.stdout
    assert source.read_bytes() == original


def test_isolated_format_uses_ruff_default_style(tmp_path: Path) -> None:
    (tmp_path / "ruff.toml").write_text('[format]\nquote-style = "single"\n', encoding="utf-8")
    (tmp_path / "file.py").write_bytes(b"x='test'\n")

    result = runner.invoke(app, ["format", str(tmp_path), "--isolated", "--diff"])

    assert result.exit_code == 1
    assert '+x = "test"' in result.stdout


def test_isolated_format_reports_unsupported_language(tmp_path: Path) -> None:
    result = runner.invoke(app, ["format", str(tmp_path), "--isolated", "--language=go"])
    assert result.exit_code == 2
    assert "--isolated is only available for Python, JavaScript, and TypeScript" in result.stderr


def test_edit_modes_are_mutually_exclusive(tmp_path: Path) -> None:
    result = runner.invoke(app, ["format", str(tmp_path), "--diff", "--write"])
    assert result.exit_code == 2
    assert "Choose one" in result.stderr


def test_write_reports_platform_limit_before_any_source_change(tmp_path: Path, monkeypatch) -> None:
    file = tmp_path / "file.py"
    file.write_bytes(b"x=1\n")
    monkeypatch.setattr(cli, "supports_write", lambda: False)
    result = runner.invoke(app, ["format", str(tmp_path), "--write"])
    assert result.exit_code == 2
    assert "directory-descriptor support" in result.stderr
    assert file.read_bytes() == b"x=1\n"


@requires_write
def test_failed_second_replace_reports_partial_write_and_allows_retry(tmp_path, monkeypatch):
    files = [tmp_path / name for name in ("a.py", "b.py", "c.py")]
    for file in files:
        file.write_bytes(b"x=1\n")
    replace = os.replace

    def fail_second(src, dst, **kwargs):
        if dst == "b.py":
            raise OSError("simulated replacement failure")
        return replace(src, dst, **kwargs)

    args = ["format", str(tmp_path), "--isolated", "--write"]
    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail_second)
        result = runner.invoke(app, args)

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "'b.py' after updating 1 file:" in result.stderr
    assert "simulated replacement failure" in result.stderr
    assert [f.read_bytes() for f in files] == [b"x = 1\n", b"x=1\n", b"x=1\n"]
    assert not list(tmp_path.glob(".codalume-*.tmp"))
    retry = runner.invoke(app, args)
    assert retry.exit_code == 0, retry.stderr
    assert retry.stdout == "Updated 2 files.\n"
    assert all(f.read_bytes() == b"x = 1\n" for f in files)


@requires_write
def test_write_rechecks_a_file_edited_after_preflight(tmp_path, monkeypatch):
    source = tmp_path / "file.py"
    source.write_bytes(b"x=1\n")
    replace = source_edit._replace

    def edit_first(root, change):
        source.write_bytes(b"x=2\n")
        replace(root, change)

    monkeypatch.setattr(source_edit, "_replace", edit_first)
    result = runner.invoke(app, ["format", str(tmp_path), "--isolated", "--write"])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "after updating 0 files: Source changed" in result.stderr
    assert source.read_bytes() == b"x=2\n"
    assert not list(tmp_path.glob(".codalume-*.tmp"))
