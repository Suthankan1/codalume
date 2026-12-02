import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume.cli import app
from codalume.diagnostics import Diagnostic, github_annotation


def test_properties_and_messages_cannot_split_workflow_commands() -> None:
    diagnostic = Diagnostic(
        "unused.py", 4, 5, 4, 7, "BAD:CODE,100%", "Value is 100%\r\n::notice::extra", "warning"
    )
    output = github_annotation(diagnostic, "nested/file:100%,name\n.py")
    assert output == (
        "::warning file=nested/file%3A100%25%2Cname%0A.py,line=4,col=5,"
        "title=BAD%3ACODE%2C100%25::Value is 100%25%0D%0A::notice::extra"
    )


def test_lint_annotations_use_repository_relative_paths(tmp_path: Path) -> None:
    git = shutil.which("git")
    if git is None:
        pytest.skip("Git is required for working-tree annotation tests")
    subprocess.run([git, "init"], cwd=tmp_path, check=True, capture_output=True)
    (tmp_path / "ruff.toml").write_text('[lint]\nselect = ["F"]\n', encoding="utf-8")
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "program.py").write_bytes(b"import os\n")
    result = CliRunner().invoke(app, ["check", str(nested), "--format=github"])
    assert result.exit_code == 1
    assert result.stderr == ""
    assert result.stdout == (
        "::error file=nested/program.py,line=1,col=8,title=F401::`os` imported but unused\n"
    )


def test_readability_annotations_preserve_severity_and_exit_status(tmp_path: Path) -> None:
    (tmp_path / "program.py").write_bytes(b"def measure():\n    pass\n")
    args = ["readability", str(tmp_path), "--format=github"]
    clean = CliRunner().invoke(app, args)
    assert clean.exit_code == 0
    assert clean.stdout == ""
    findings = CliRunner().invoke(app, [*args, "--max-function-lines=1"])
    assert findings.exit_code == 1
    assert findings.stdout.startswith("::warning file=program.py,line=1,col=1,title=PY001::")
