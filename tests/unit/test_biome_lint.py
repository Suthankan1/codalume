import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume import biome, diagnostics, tool_process
from codalume.cli import app
from codalume.discovery import executable

runner = CliRunner()
requires_biome = pytest.mark.skipif(executable("biome") is None, reason="Biome is unavailable")


def lint_args(root: Path, language: str = "javascript") -> list[str]:
    return ["check", str(root), f"--language={language}", "--lint", "--isolated"]


@pytest.mark.parametrize("language", ["javascript", "typescript"])
def test_biome_lint_requires_explicit_isolation(tmp_path: Path, language: str) -> None:
    result = runner.invoke(app, ["check", str(tmp_path), f"--language={language}", "--lint"])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "Use --lint --isolated" in result.stderr


@pytest.mark.parametrize("version", [None, b"Version: 2.6.10\n"])
def test_biome_lint_reports_missing_or_unsupported_tool(tmp_path, monkeypatch, version):
    (tmp_path / "sample.js").write_bytes(b"let value = 1;\n")
    monkeypatch.setattr(biome, "executable", lambda _: None if version is None else "biome")
    monkeypatch.setattr(
        biome,
        "run_tool",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 0, version),
    )

    result = runner.invoke(app, [*lint_args(tmp_path), "--format=json"])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "2.6.9" in result.stderr


@requires_biome
def test_biome_lint_normalizes_snapshot_warnings_and_cleans_scratch(tmp_path, monkeypatch):
    nested = tmp_path / "source files"
    nested.mkdir()
    source = nested / "app.js"
    content = b"export const value = 1;\n"
    source.write_bytes(content)
    config = tmp_path / "biome.json"
    config.write_bytes(b"{invalid")
    monkeypatch.setenv("BIOME_CONFIG_PATH", str(config))
    monkeypatch.setattr(biome, "read_source", lambda root, file: b"let local = 1;\n")
    original = biome.run_tool
    workspaces = set()

    def inspect_workspace(command, *, cwd, env):
        assert not cwd.is_relative_to(tmp_path.resolve())
        assert "BIOME_CONFIG_PATH" not in env
        assert "--write" not in command
        workspaces.add(cwd)
        return original(command, cwd=cwd, env=env)

    monkeypatch.setattr(biome, "run_tool", inspect_workspace)

    result = runner.invoke(app, [*lint_args(tmp_path), "--format=json"])

    assert result.exit_code == 1, result.stderr
    assert result.stderr == ""
    report = json.loads(result.stdout)
    assert report["schema_version"] == 1
    assert [
        (d["path"], d["code"], d["line"], d["column"], d["severity"]) for d in report["diagnostics"]
    ] == [
        ("source files/app.js", "lint/style/useConst", 1, 1, "warning"),
        ("source files/app.js", "lint/correctness/noUnusedVariables", 1, 5, "warning"),
    ]
    assert workspaces and not any(workspace.exists() for workspace in workspaces)
    assert source.read_bytes() == content
    assert config.read_bytes() == b"{invalid"
    assert set(tmp_path.rglob("*")) == {nested, source, config}


@requires_biome
def test_biome_lint_distinguishes_clean_code_from_parse_findings(tmp_path: Path) -> None:
    source = tmp_path / "app.js"
    source.write_bytes(b"export const value = 1;\n")
    args = [*lint_args(tmp_path), "--format=json"]

    clean = runner.invoke(app, args)
    assert clean.exit_code == 0, clean.stderr
    assert json.loads(clean.stdout) == {"schema_version": 1, "diagnostics": []}

    source.write_bytes(b"export const value = ;\n")
    invalid = runner.invoke(app, args)
    assert invalid.exit_code == 1, invalid.stderr
    [finding] = json.loads(invalid.stdout)["diagnostics"]
    assert finding["path"] == "app.js"
    assert finding["code"] == "BIOME000"
    assert finding["severity"] == "error"
    assert source.read_bytes() == b"export const value = ;\n"


@requires_biome
@pytest.mark.parametrize("failure", ["json", "wrong-path", "summary"])
def test_biome_lint_discards_report_after_late_malformed_output(tmp_path, monkeypatch, failure):
    for name in ("a.js", "z.js"):
        (tmp_path / name).write_bytes(b"let local = 1;\n")
    original = biome.run_tool
    calls = 0

    def alter_last_report(command, *, cwd, env):
        nonlocal calls
        result = original(command, cwd=cwd, env=env)
        if command[1] == "lint":
            calls += 1
        if calls == 2:
            if failure == "json":
                result.stdout = b"{"
            else:
                report = json.loads(result.stdout)
                if failure == "wrong-path":
                    report["diagnostics"][0]["location"]["path"] = "elsewhere.js"
                else:
                    report["summary"]["diagnosticsNotPrinted"] = 1
                result.stdout = json.dumps(report).encode()
        return result

    monkeypatch.setattr(biome, "run_tool", alter_last_report)

    result = runner.invoke(app, [*lint_args(tmp_path), "--format=json"])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "invalid lint diagnostics for 'z.js'" in result.stderr


@requires_biome
@pytest.mark.parametrize("budget", ["tool", "report", "source"])
def test_biome_lint_enforces_budgets_without_partial_output(tmp_path, monkeypatch, budget):
    source = tmp_path / "app.js"
    source.write_bytes(b"let local = 1;\n")
    if budget == "tool":
        monkeypatch.setattr(tool_process, "_STDOUT_LIMIT", 80)
        expected = "stdout exceeded"
    elif budget == "report":
        monkeypatch.setattr(diagnostics, "_MAX_DIAGNOSTICS", 1)
        expected = "report exceeds the collection limit"
    else:
        with source.open("wb") as handler:
            handler.truncate(biome.MAX_SOURCE_BYTES + 1)
        expected = "8 MiB limit"

    result = runner.invoke(app, [*lint_args(tmp_path), "--format=json"])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert expected in result.stderr


@requires_biome
def test_biome_lint_maps_typescript_and_tsx_snapshots(tmp_path: Path) -> None:
    files = {
        "a sample.ts": b"export const same = (value: number) => value == 1;\n",
        "view.tsx": b"export const view = (value: number) => <span>{value == 1}</span>;\n",
        "ignored.js": b"let local = 1;\n",
        "biome.json": b'{"linter":{"rules":{"suspicious":{"noDoubleEquals":"off"}}}}\n',
    }
    for name, content in files.items():
        (tmp_path / name).write_bytes(content)

    result = runner.invoke(app, [*lint_args(tmp_path, "typescript"), "--format=json"])

    assert result.exit_code == 1, result.stderr
    assert result.stderr == ""
    report = json.loads(result.stdout)
    assert report["schema_version"] == 1
    findings = report["diagnostics"]
    assert [(d["path"], d["code"], d["line"], d["column"], d["severity"]) for d in findings] == [
        (name, "lint/suspicious/noDoubleEquals", 1, files[name].index(b"==") + 1, "error")
        for name in ("a sample.ts", "view.tsx")
    ]
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == files


@requires_biome
def test_tsx_lint_returns_parse_findings_and_rejects_oversized_sources(tmp_path: Path) -> None:
    source = tmp_path / "view.tsx"
    broken = b"export const view = <;\n"
    source.write_bytes(broken)
    args = [*lint_args(tmp_path, "typescript"), "--format=json"]

    result = runner.invoke(app, args)
    assert result.exit_code == 1, result.stderr
    findings = json.loads(result.stdout)["diagnostics"]
    assert any(d["path"] == "view.tsx" and d["code"] == "BIOME000" for d in findings)
    assert source.read_bytes() == broken

    large = tmp_path / "z.tsx"
    with large.open("wb") as handler:
        handler.truncate(biome.MAX_SOURCE_BYTES + 1)
    failed = runner.invoke(app, args)
    assert failed.exit_code == 2
    assert failed.stdout == ""
    assert "8 MiB limit" in failed.stderr
    assert source.read_bytes() == broken
    assert large.stat().st_size == biome.MAX_SOURCE_BYTES + 1
