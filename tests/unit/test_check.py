import json
import subprocess
from contextlib import contextmanager
from pathlib import Path
from threading import Barrier, Event, Lock

import pytest
from typer.testing import CliRunner

from codalume import diagnostics, ruff_adapter, tool_process
from codalume.cli import app
from codalume.source_io import MAX_SOURCE_BYTES, SourceError, read_source

runner = CliRunner()


def put(root: Path, name: str, content: str) -> Path:
    file = root / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(content.encode("utf-8"))
    return file


def test_json_findings_are_relative_sorted_and_read_only(tmp_path, monkeypatch) -> None:
    put(tmp_path, "ruff.toml", 'fix = true\nfix-only = true\nexclude = ["skip.py"]\n')
    first = put(tmp_path, "a/first.py", "import os\n")
    last = put(tmp_path, "z.py", "import sys\n")
    put(tmp_path, "skip.py", "import pathlib\n")
    outside = tmp_path.parent / f"{tmp_path.name}-ruff-output"
    monkeypatch.setenv("RUFF_OUTPUT_FILE", str(outside))
    monkeypatch.setenv("RUFF_CACHE_DIR", str(tmp_path / "user-cache"))

    result = runner.invoke(app, ["check", str(tmp_path), "--format", "json"])
    assert result.exit_code == 1
    assert result.stderr == ""
    report = json.loads(result.stdout)
    assert report["schema_version"] == 1
    assert [item["path"] for item in report["diagnostics"]] == ["a/first.py", "z.py"]
    assert report["diagnostics"][0] == {
        "path": "a/first.py",
        "line": 1,
        "column": 8,
        "end_line": 1,
        "end_column": 10,
        "code": "F401",
        "message": "`os` imported but unused",
        "severity": "error",
    }
    assert first.read_bytes() == b"import os\n"
    assert last.read_bytes() == b"import sys\n"
    assert not outside.exists()
    assert not (tmp_path / "user-cache").exists()
    assert not (tmp_path / ".ruff_cache").exists()


def test_check_uses_nested_configuration(tmp_path: Path) -> None:
    put(tmp_path, "ruff.toml", '[lint]\nselect = ["F"]\n')
    put(tmp_path, "inner/ruff.toml", '[lint]\nignore = ["F401"]\n')
    put(tmp_path, "inner/file.py", "import os\n")
    result = runner.invoke(app, ["check", str(tmp_path), "--format=json"])
    assert result.exit_code == 0
    assert json.loads(result.stdout) == {"schema_version": 1, "diagnostics": []}


def test_ruff_inherited_settings_depend_on_configuration_mode(tmp_path: Path) -> None:
    put(tmp_path, "shared.toml", 'lint.ignore = ["F401"]\n')
    put(tmp_path, "project/ruff.toml", 'extend = "../shared.toml"\n')
    source = put(tmp_path, "project/program.py", "import os\n")
    args = ["check", str(source.parent), "--format=json"]
    native = runner.invoke(app, args)
    isolated = runner.invoke(app, [*args, "--isolated"])
    assert native.exit_code == 0
    assert json.loads(native.stdout)["diagnostics"] == []
    assert isolated.exit_code == 1
    assert [d["code"] for d in json.loads(isolated.stdout)["diagnostics"]] == ["F401"]


def test_check_reports_invalid_config_without_json_stdout(tmp_path: Path) -> None:
    put(tmp_path, "ruff.toml", "invalid = [")
    put(tmp_path, "file.py", "import os\n")
    result = runner.invoke(app, ["check", str(tmp_path), "--format=json"])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "Ruff failed" in result.stderr


def test_isolated_check_uses_ruff_defaults_with_invalid_project_config(tmp_path: Path) -> None:
    put(tmp_path, "ruff.toml", "invalid = [")
    source = put(tmp_path, "file.py", "import os\n")

    result = runner.invoke(app, ["check", str(tmp_path), "--isolated", "--format=json"])

    assert result.exit_code == 1
    assert result.stderr == ""
    assert [item["code"] for item in json.loads(result.stdout)["diagnostics"]] == ["F401"]
    assert source.read_bytes() == b"import os\n"


def test_check_reports_missing_ruff(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "sample.py").write_bytes(b"import os\n")
    monkeypatch.setattr(ruff_adapter, "executable", lambda _: None)
    result = runner.invoke(app, ["check", str(tmp_path)])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "Ruff is required" in result.stderr


@pytest.mark.parametrize("command", ["check", "readability"])
def test_reports_over_the_limit_fail_without_partial_json(tmp_path: Path, monkeypatch, command):
    monkeypatch.setattr(diagnostics, "_MAX_DIAGNOSTICS", 1)
    if command == "check":
        content = "import os\n"
        options = ["--isolated"]
    else:
        content = "def sample():\n    return 1\n"
        options = ["--max-function-lines=1"]
    put(tmp_path, "a.py", content)
    put(tmp_path, "b.py", content)

    result = runner.invoke(app, [command, str(tmp_path), "--format=json", *options])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "report exceeds the collection limit" in result.stderr


def test_report_text_budget_counts_encoded_bytes(monkeypatch) -> None:
    finding = diagnostics.Diagnostic("é.py", 1, 1, 1, 2, "F401", "é", "error")
    monkeypatch.setattr(diagnostics, "_MAX_DIAGNOSTIC_TEXT_BYTES", 16)

    assert diagnostics.sorted_diagnostics(iter([finding])) == [finding]
    monkeypatch.setattr(diagnostics, "_MAX_DIAGNOSTIC_TEXT_BYTES", 15)
    with pytest.raises(diagnostics.DiagnosticLimitError):
        diagnostics.sorted_diagnostics(iter([finding]))


def test_analysis_refuses_oversized_source_but_scan_lists_it(tmp_path: Path) -> None:
    file = tmp_path / "large.py"
    with file.open("wb") as stream:
        stream.truncate(MAX_SOURCE_BYTES + 1)

    scan = runner.invoke(app, ["scan", str(tmp_path)])
    assert scan.exit_code == 0
    assert scan.stdout == "python\tlarge.py\n"

    check = runner.invoke(app, ["check", str(tmp_path), "--format", "json"])
    assert check.exit_code == 2
    assert check.stdout == ""
    assert "large.py" in check.stderr
    assert "8 MiB limit" in check.stderr


def test_source_rejects_replaced_links_and_escape(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    outside = put(tmp_path, "outside/data.py", "private = True\n")
    try:
        (root / "linked.py").symlink_to(outside)
        (root / "parent").symlink_to(outside.parent, target_is_directory=True)
    except (NotImplementedError, OSError):
        pytest.skip("symbolic links are unavailable")
    for name in ("linked.py", "parent/data.py", "../outside/data.py"):
        with pytest.raises(SourceError):
            read_source(root.resolve(), Path(name))


@pytest.mark.parametrize("isolated", [False, True], ids=["native", "isolated"])
def test_per_file_settings_preserve_paths_and_order_across_formats(tmp_path, isolated):
    put(tmp_path, "ruff.toml", 'extend-exclude = ["skip.py"]\n')
    put(
        tmp_path,
        "nested/ruff.toml",
        'extend = "../ruff.toml"\n[lint.per-file-ignores]\n"ignored name.py" = ["F401"]\n',
    )
    names = ["z.py", "skip.py", "nested/ignored name.py", "a file.py"]
    for name in names:
        put(tmp_path, name, "\nimport os\n")
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    expected = sorted(names) if isolated else ["a file.py", "z.py"]
    args = ["check", str(tmp_path), *(["--isolated"] if isolated else [])]
    message = "`os` imported but unused"
    for output in ["text", "json", "github"]:
        result = runner.invoke(app, [*args, "--format", output])
        assert result.exit_code == 1, result.stderr
        assert result.stderr == ""
        if output == "json":
            items = json.loads(result.stdout)["diagnostics"]
            assert [
                (d["path"], d["line"], d["column"], d["code"], d["message"]) for d in items
            ] == [(p, 2, 8, "F401", message) for p in expected]
        elif output == "github":
            assert result.stdout.splitlines() == [
                f"::error file={p},line=2,col=8,title=F401::{message}" for p in expected
            ]
        else:
            assert result.stdout.splitlines() == [f"{p}:2:8 F401 {message}" for p in expected]
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before
    assert not list(tmp_path.rglob(".ruff_cache"))


def test_check_uses_snapshot_bytes_with_the_original_filename(tmp_path, monkeypatch):
    put(tmp_path, "source.py", "value = 1\n")
    monkeypatch.setattr(ruff_adapter, "read_source", lambda root, file: b"import os\n")
    result = runner.invoke(app, ["check", str(tmp_path), "--isolated"])
    assert result.exit_code == 1
    assert result.stdout == "source.py:1:8 F401 `os` imported but unused\n"


@pytest.mark.parametrize("output", ["text", "json", "github"])
def test_late_malformed_ruff_output_discards_earlier_findings(tmp_path, monkeypatch, output):
    put(tmp_path, "a.py", "import os\n")
    put(tmp_path, "z.py", "import sys\n")
    run_ruff = ruff_adapter.run_ruff

    def malformed_last(tool, root, file, content, *arguments):
        result = run_ruff(tool, root, file, content, *arguments)
        if file.name == "z.py":
            result.stdout = b"{"
        return result

    monkeypatch.setattr(ruff_adapter, "run_ruff", malformed_last)
    result = runner.invoke(app, ["check", str(tmp_path), "--isolated", "--format", output])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "invalid JSON diagnostics for 'z.py'" in result.stderr


@pytest.mark.parametrize("failure", ["ruff", "report-limit"])
def test_check_caps_in_flight_snapshots_and_cleans_up_on_error(tmp_path, monkeypatch, failure):
    file_names = [f"file-{index}.py" for index in range(7)]
    for name in file_names:
        put(tmp_path, name, "value = 1\n")
    scheduled = []
    finished = []
    lock = Lock()
    ready = Barrier(4, timeout=5)
    later_failure = Event()
    if failure == "report-limit":
        monkeypatch.setattr(diagnostics, "_MAX_DIAGNOSTICS", 0)
    valid_finding = json.dumps(
        [
            {
                "location": {"row": 1, "column": 1},
                "end_location": {"row": 1, "column": 2},
                "code": "F401",
                "message": "Synthetic finding",
            }
        ]
    ).encode()

    def controlled_ruff(tool, root, file, content, *arguments):
        with lock:
            scheduled.append(file.name)
        try:
            ready.wait()
            if file.name == file_names[1]:
                later_failure.set()
                raise ruff_adapter.RuffError("Later file failed")
            if file.name == file_names[0]:
                assert later_failure.wait(timeout=5)
                if failure == "ruff":
                    raise ruff_adapter.RuffError("First file failed")
                return subprocess.CompletedProcess([], 1, stdout=valid_finding, stderr=b"")
            return subprocess.CompletedProcess([], 0, stdout=b"[]", stderr=b"")
        finally:
            with lock:
                finished.append(file.name)

    monkeypatch.setattr(ruff_adapter, "run_ruff", controlled_ruff)
    result = runner.invoke(app, ["check", str(tmp_path), "--isolated", "--format=json"])

    assert result.exit_code == 2
    assert result.stdout == ""
    expected = "First file failed" if failure == "ruff" else "report exceeds the collection limit"
    assert expected in result.stderr
    assert "Later file failed" not in result.stderr
    assert sorted(scheduled) == file_names[:4]
    assert sorted(finished) == file_names[:4]


def test_parallel_ruff_releases_all_staging_files(tmp_path, monkeypatch):
    original = tool_process.tempfile.TemporaryFile
    lock = Lock()
    active = 0
    peak = 0
    handles = []
    for index in range(7):
        put(tmp_path, f"file-{index}.py", "value = 1\n")

    @contextmanager
    def observe_staging(*args, **kwargs):
        nonlocal active, peak
        with original(*args, **kwargs) as handle:
            with lock:
                handles.append(handle)
                active += 1
                peak = max(peak, active)
            try:
                yield handle
            finally:
                with lock:
                    active -= 1

    with monkeypatch.context() as patch:
        patch.setattr(tool_process.tempfile, "TemporaryFile", observe_staging)
        result = runner.invoke(app, ["check", str(tmp_path), "--isolated", "--format=json"])

    assert result.exit_code == 0, result.stderr
    assert json.loads(result.stdout)["diagnostics"] == []
    assert 0 < peak <= 12
    assert len(handles) == 21
    assert active == 0
    assert all(handle.closed for handle in handles)
