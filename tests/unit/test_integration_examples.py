import json
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume.cli import app
from codalume.discovery import executable


@pytest.mark.skipif(executable("gofmt") is None, reason="gofmt is unavailable")
def test_documented_audit_task_matches_both_languages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "nested folder"
    workspace.mkdir()
    files = {
        workspace / "example.go": b"package demo\nfunc Run(){}\n",
        workspace / "example.py": b"# Navigation fixture\n\nimport os\n",
    }
    for path, source in files.items():
        path.write_bytes(source)

    example = Path(__file__).resolve().parents[2] / "docs" / "examples" / "vscode-audit-tasks.json"
    [task] = json.loads(example.read_text(encoding="utf-8"))["tasks"]
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, task["args"])
    assert result.exit_code == 1
    assert result.stderr == ""
    pattern = task["problemMatcher"]["pattern"]
    findings = []
    for line in result.stdout.splitlines():
        match = re.fullmatch(pattern["regexp"], line)
        assert match is not None
        path = (tmp_path / match[pattern["file"]]).resolve()
        findings.append(
            (path, match[pattern["line"]], match[pattern["column"]], match[pattern["code"]])
        )
    assert findings == [
        (workspace.resolve() / "example.go", "2", "1", "GO001"),
        (workspace.resolve() / "example.py", "3", "8", "F401"),
    ]
    assert {path: path.read_bytes() for path in files} == files
