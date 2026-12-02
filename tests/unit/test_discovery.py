import os
import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume import discovery
from codalume.cli import app
from codalume.discovery import DiscoveryError, discover


def write(root: Path, relative: str, content: str = "") -> Path:
    path = root / relative
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(content, encoding="utf-8")
    return path


def git(root: Path, *arguments: str) -> None:
    if shutil.which("git") is None:
        pytest.skip("Git is required for working-tree tests")
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    subprocess.run(
        ["git", "-c", "core.fsmonitor=false", *arguments],
        cwd=root,
        env=env,
        capture_output=True,
        check=True,
    )


def test_plain_directory_filters_files_and_sorts(tmp_path: Path) -> None:
    for filename in ("z.py", "a/stub.pyi", "a/readme.md", "vendor/module.py", "dist/copy.py"):
        write(tmp_path, filename)
    nested = tmp_path / "nested"
    nested.mkdir()
    git(nested, "init")
    write(nested, "nested.py")

    result = discover(tmp_path)
    assert result.root == tmp_path.resolve()
    assert result.repository is None
    assert result.python_files == (Path("a/stub.pyi"), Path("z.py"))


def test_git_respects_scope_nested_excludes_negation_and_tracked_files(tmp_path: Path) -> None:
    git(tmp_path, "init")
    write(tmp_path, ".gitignore", "*.py\n")
    write(tmp_path, "elsewhere/outside.py")
    write(tmp_path, "app/.gitignore", "!keep.py\n")
    write(tmp_path, "app/keep.py")
    write(tmp_path, "app/ignore.py")
    write(tmp_path, "app/tracked.py")
    deleted = write(tmp_path, "app/deleted.py")
    write(tmp_path, "app/ignored.pyi")
    write(tmp_path, "app/vendor/copy.pyi")
    write(tmp_path, "app/odd name.pyi")
    write(tmp_path, ".git/info/exclude", "ignored.pyi\n")
    git(tmp_path, "add", "-f", "app/tracked.py", "app/deleted.py", "elsewhere/outside.py")
    deleted.unlink()

    result = discover(tmp_path / "app")
    assert result.repository == tmp_path.resolve()
    assert result.python_files == (Path("keep.py"), Path("odd name.pyi"), Path("tracked.py"))


def test_git_does_not_follow_indexed_directory_replaced_by_link(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    git(root, "init")
    original = write(root, "nested/module.py")
    git(root, "add", "nested/module.py")
    outside = tmp_path / "outside"
    outside.mkdir()
    original.rename(outside / original.name)
    original.parent.rmdir()
    try:
        original.parent.symlink_to(outside, target_is_directory=True)
        (root / "single.py").symlink_to(outside / original.name)
    except (NotImplementedError, OSError):
        pytest.skip("symbolic links are unavailable")

    assert discover(root).python_files == ()
    with pytest.raises(DiscoveryError, match="Expected a directory"):
        discover(original.parent)


def test_git_environment_does_not_redirect_discovery(tmp_path: Path, monkeypatch) -> None:
    git(tmp_path, "init")
    write(tmp_path, "local.py")
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "wrong"))
    monkeypatch.setenv("GIT_WORK_TREE", str(tmp_path / "elsewhere"))
    assert discover(tmp_path).python_files == (Path("local.py"),)


@pytest.mark.parametrize("name", ["missing", "file.py"])
def test_scan_reports_invalid_path_on_stderr(tmp_path: Path, name: str) -> None:
    write(tmp_path, "file.py")
    result = CliRunner().invoke(app, ["scan", str(tmp_path / name)])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert name in result.stderr


def test_scan_defaults_to_current_directory_and_reports_language(tmp_path: Path, monkeypatch):
    write(tmp_path, "stub.pyi")
    write(tmp_path, "README.md")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(app, ["scan"])
    assert result.exit_code == 0
    assert result.stdout == "python\tstub.pyi\n"


@pytest.mark.parametrize("repository", [False, True])
def test_scan_exceeding_source_count_emits_no_partial_list(
    tmp_path: Path, monkeypatch, repository: bool
) -> None:
    if repository:
        git(tmp_path, "init")
    for filename in ("a.py", "b.go", "c.ts"):
        write(tmp_path, filename)
    monkeypatch.setattr(discovery, "_MAX_SOURCE_FILES", 2)

    result = CliRunner().invoke(app, ["scan", str(tmp_path)])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "Scan exceeds 2 source files. Select a smaller directory." in result.stderr


def test_plain_scan_counts_entries_without_retaining_unsupported_files(
    tmp_path: Path, monkeypatch
) -> None:
    write(tmp_path, "a.py")
    write(tmp_path, "readme.md")
    write(tmp_path, "notes.txt")
    monkeypatch.setattr(discovery, "_MAX_WALK_ENTRIES", 2)

    result = CliRunner().invoke(app, ["scan", str(tmp_path)])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "Scan exceeds 2 directory entries. Select a smaller directory." in result.stderr


@pytest.mark.skipif(os.name == "nt", reason="Windows paths cannot contain a newline")
def test_scan_quotes_control_characters_in_tracked_paths(tmp_path: Path) -> None:
    git(tmp_path, "init")
    filename = "line\nbreak.py"
    write(tmp_path, filename)
    git(tmp_path, "add", "-f", "--", filename)
    result = CliRunner().invoke(app, ["scan", str(tmp_path)])
    assert result.exit_code == 0
    assert result.stdout == 'python\t"line\\nbreak.py"\n'
