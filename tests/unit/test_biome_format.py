import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume import diagnostics, external_formatter
from codalume.cli import app
from codalume.discovery import executable
from codalume.source_edit import supports_write

runner = CliRunner()
requires_biome = pytest.mark.skipif(executable("biome") is None, reason="Biome is unavailable")


def test_scan_detects_javascript_and_typescript_extensions(tmp_path: Path) -> None:
    for name in ("a.cjs", "b.jsx", "c.mjs", "d.tsx", "e.cts", "f.mts", "g.json"):
        (tmp_path / name).touch()
    result = runner.invoke(app, ["scan", str(tmp_path)])
    assert result.exit_code == 0
    assert result.stdout.splitlines() == [
        "javascript\ta.cjs",
        "javascript\tb.jsx",
        "javascript\tc.mjs",
        "typescript\td.tsx",
        "typescript\te.cts",
        "typescript\tf.mts",
    ]


@requires_biome
def test_biome_honors_configuration_and_excludes_without_writing(
    tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / "biome.json").write_text(
        '{"files":{"includes":["**","!ignored.js"]},'
        '"javascript":{"formatter":{"quoteStyle":"single"}}}',
        encoding="utf-8",
    )
    source = tmp_path / "app.js"
    original = b'const item={key:"value"}\n'
    source.write_bytes(original)
    excluded = tmp_path / "ignored.js"
    excluded.write_bytes(original)
    typed = tmp_path / "typed.ts"
    typed.write_bytes(b'const name:string="value"\n')
    log = tmp_path / "environment.log"
    monkeypatch.setenv("BIOME_LOG_FILE", str(log))
    monkeypatch.setenv("BIOME_CONFIG_PATH", str(tmp_path / "missing.json"))

    result = runner.invoke(app, ["format", str(tmp_path), "--language=javascript", "--diff"])
    assert result.exit_code == 1
    assert "+++ b/app.js" in result.stdout
    assert "+const item = { key: 'value' };" in result.stdout
    assert "ignored.js" not in result.stdout
    assert "typed.ts" not in result.stdout
    assert source.read_bytes() == excluded.read_bytes() == original
    assert not log.exists()


@requires_biome
@pytest.mark.skipif(not supports_write(), reason="write requires openat support")
def test_typescript_write_applies_only_to_included_typescript(tmp_path: Path) -> None:
    (tmp_path / "biome.json").write_text(
        '{"files":{"includes":["**","!ignored.ts"]}}', encoding="utf-8"
    )
    original = b"const count:number=2\n"
    source = tmp_path / "app.ts"
    ignored = tmp_path / "ignored.ts"
    source.write_bytes(original)
    ignored.write_bytes(original)
    js = tmp_path / "keep.js"
    js.write_bytes(b"const count=2\n")

    result = runner.invoke(app, ["format", str(tmp_path), "--language=typescript", "--write"])
    assert result.exit_code == 0
    assert result.stdout == "Updated 1 file.\n"
    assert source.read_bytes() == b"const count: number = 2;\n"
    assert ignored.read_bytes() == original
    assert js.read_bytes() == b"const count=2\n"


@requires_biome
def test_biome_errors_report_the_selected_file(tmp_path: Path) -> None:
    (tmp_path / "broken.ts").write_bytes(b"const = ;\n")
    result = runner.invoke(app, ["format", str(tmp_path), "--language=typescript", "--diff"])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "biome failed on 'broken.ts'" in result.stderr


@requires_biome
@pytest.mark.parametrize(
    ("language", "name", "original", "expected"),
    [
        ("javascript", "app.js", b"const name='value'\n", '+const name = "value";'),
        ("typescript", "app.ts", b"const name:string='value'\n", '+const name: string = "value";'),
    ],
)
def test_isolated_biome_uses_defaults_with_invalid_project_config(
    tmp_path: Path, language: str, name: str, original: bytes, expected: str
) -> None:
    (tmp_path / "biome.json").write_text("{invalid", encoding="utf-8")
    nested = tmp_path / "nested"
    nested.mkdir()
    source = nested / name
    source.write_bytes(original)

    native = runner.invoke(app, ["format", str(tmp_path), f"--language={language}", "--diff"])
    isolated = runner.invoke(
        app, ["format", str(tmp_path), f"--language={language}", "--isolated", "--diff"]
    )

    assert native.exit_code == 2
    assert isolated.exit_code == 1
    assert f"+++ b/nested/{name}" in isolated.stdout
    assert expected in isolated.stdout
    assert source.read_bytes() == original


@pytest.mark.parametrize("nested_git", [False, True], ids=["ordinary", "nested-git"])
def test_isolated_biome_requires_scratch_space_outside_the_project(
    tmp_path, monkeypatch, nested_git
):
    scope = tmp_path
    if nested_git:
        git = shutil.which("git")
        if git is None:
            pytest.skip("Git is required for a nested working tree")
        subprocess.run([git, "init", "--quiet"], cwd=tmp_path, check=True)
        scope = tmp_path / "src"
        scope.mkdir()
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    (scope / "app.js").write_bytes(b"const x=1")
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(scratch))
    monkeypatch.setattr(external_formatter, "executable", lambda name: "unused")
    result = runner.invoke(app, ["format", str(scope), "--language=javascript", "--isolated"])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "temporary directory outside the project" in result.stderr
    assert not list(scratch.iterdir())


@requires_biome
def test_biome_inherited_style_depends_on_configuration_mode(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (tmp_path / "style.json").write_text(
        '{"javascript":{"formatter":{"quoteStyle":"single"}}}', encoding="utf-8"
    )
    (project / "biome.json").write_text('{"extends":["../style.json"]}', encoding="utf-8")
    source = project / "name.js"
    source.write_bytes(b'const name="test"')
    args = ["format", str(project), "--language=javascript", "--diff"]
    native = runner.invoke(app, args)
    isolated = runner.invoke(app, [*args, "--isolated"])
    assert native.exit_code == isolated.exit_code == 1
    assert "+const name = 'test';" in native.stdout
    assert '+const name = "test";' in isolated.stdout
    assert source.read_bytes() == b'const name="test"'


@requires_biome
def test_javascript_check_output_and_native_exclusion(tmp_path: Path) -> None:
    (tmp_path / "biome.json").write_text(
        '{"files":{"includes":["**","!ignored.js"]},'
        '"javascript":{"formatter":{"quoteStyle":"single"}}}',
        encoding="utf-8",
    )
    nested = tmp_path / "nested"
    nested.mkdir()
    source = nested / "app script.js"
    ignored = tmp_path / "ignored.js"
    before = b'// Fixture\nconst item={key:"value"}\n'
    source.write_bytes(before)
    ignored.write_bytes(before)
    (tmp_path / "typed.ts").write_bytes(b"const value:number=2\n")
    args = ["check", str(tmp_path), "--language=javascript"]
    message = (
        "File needs biome formatting. Preview it with codalume format --language javascript --diff."
    )

    text = runner.invoke(app, args)
    assert text.exit_code == 1, text.stderr
    assert text.stdout == f"nested/app script.js:2:1 JS001 {message}\n"
    report = runner.invoke(app, [*args, "--format=json"])
    assert report.exit_code == 1, report.stderr
    assert json.loads(report.stdout) == {
        "schema_version": 1,
        "diagnostics": [
            {
                "path": "nested/app script.js",
                "line": 2,
                "column": 1,
                "end_line": 2,
                "end_column": 1,
                "code": "JS001",
                "message": message,
                "severity": "warning",
            }
        ],
    }
    github = runner.invoke(app, [*args, "--format=github"])
    assert github.exit_code == 1, github.stderr
    assert (
        github.stdout
        == f"::warning file=nested/app script.js,line=2,col=1,title=JS001::{message}\n"
    )
    assert source.read_bytes() == ignored.read_bytes() == before

    formatted = b"// Fixture\nconst item = { key: 'value' };\n"
    source.write_bytes(formatted)
    native_clean = runner.invoke(app, args)
    assert native_clean.exit_code == 0, native_clean.stderr
    assert native_clean.stdout == "No JavaScript formatting findings.\n"
    isolated = runner.invoke(app, [*args, "--isolated", "--format=json"])
    assert isolated.exit_code == 1, isolated.stderr
    assert [d["path"] for d in json.loads(isolated.stdout)["diagnostics"]] == [
        "ignored.js",
        "nested/app script.js",
    ]
    assert source.read_bytes() == formatted
    assert ignored.read_bytes() == before


def test_javascript_check_requires_biome(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "sample.js").write_bytes(b"let value = 1;\n")
    monkeypatch.setattr(external_formatter, "executable", lambda _: None)
    result = runner.invoke(app, ["check", str(tmp_path), "--language=javascript", "--format=json"])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "biome is required" in result.stderr


@requires_biome
def test_javascript_check_tool_failure_has_no_partial_json(tmp_path: Path) -> None:
    first = tmp_path / "a.js"
    last = tmp_path / "z.js"
    first.write_bytes(b"const x=1\n")
    last.write_bytes(b"const = ;\n")
    result = runner.invoke(app, ["check", str(tmp_path), "--language=javascript", "--format=json"])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "biome failed on 'z.js'" in result.stderr
    assert first.read_bytes() == b"const x=1\n"
    assert last.read_bytes() == b"const = ;\n"


@requires_biome
def test_typescript_check_handles_ts_tsx_and_isolation(tmp_path: Path) -> None:
    (tmp_path / "biome.json").write_text(
        '{"files":{"includes":["**","!ignored.tsx"]},'
        '"javascript":{"formatter":{"quoteStyle":"single"}}}',
        encoding="utf-8",
    )
    source = tmp_path / "a sample.ts"
    component = tmp_path / "view.tsx"
    ignored = tmp_path / "ignored.tsx"
    js = tmp_path / "app.js"
    before = {
        source: b"// Fixture\nconst name:string='value'\n",
        component: b"// Fixture\nconst view=<span>Hello</span>\n",
        ignored: b"const view=<span>Hello</span>\n",
        js: b"const value=1\n",
    }
    for file, data in before.items():
        file.write_bytes(data)
    args = ["check", str(tmp_path), "--language=typescript"]

    result = runner.invoke(app, [*args, "--format=json"])
    assert result.exit_code == 1, result.stderr
    findings = json.loads(result.stdout)["diagnostics"]
    assert [(d["path"], d["code"], d["line"], d["column"]) for d in findings] == [
        ("a sample.ts", "TS001", 2, 1),
        ("view.tsx", "TS001", 2, 1),
    ]
    assert {file: file.read_bytes() for file in before} == before

    before[source] = b"// Fixture\nconst name: string = 'value';\n"
    before[component] = b"// Fixture\nconst view = <span>Hello</span>;\n"
    source.write_bytes(before[source])
    component.write_bytes(before[component])
    clean = runner.invoke(app, args)
    assert clean.exit_code == 0, clean.stderr
    assert clean.stdout == "No TypeScript formatting findings.\n"

    isolated = runner.invoke(app, [*args, "--isolated", "--format=json"])
    assert isolated.exit_code == 1, isolated.stderr
    assert [d["path"] for d in json.loads(isolated.stdout)["diagnostics"]] == [
        "a sample.ts",
        "ignored.tsx",
    ]
    assert {file: file.read_bytes() for file in before} == before


@requires_biome
def test_typescript_check_failure_has_no_partial_json(tmp_path: Path) -> None:
    earlier = tmp_path / "a.ts"
    later = tmp_path / "z.tsx"
    earlier.write_bytes(b"const count:number=2\n")
    later.write_bytes(b"const view=<;\n")

    result = runner.invoke(app, ["check", str(tmp_path), "--language=typescript", "--format=json"])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "biome failed on 'z.tsx'" in result.stderr
    assert earlier.read_bytes() == b"const count:number=2\n"
    assert later.read_bytes() == b"const view=<;\n"


@requires_biome
def test_isolated_format_check_releases_scratch_on_report_limit(tmp_path, monkeypatch):
    files = [tmp_path / name for name in ("a.js", "z.js")]
    for file in files:
        file.write_bytes(b"const value=1\n")
    original = external_formatter.run_tool
    calls = []

    def record_run(command, *, cwd, env, content):
        calls.append(cwd)
        return original(command, cwd=cwd, env=env, content=content)

    monkeypatch.setattr(external_formatter, "run_tool", record_run)
    monkeypatch.setattr(diagnostics, "_MAX_DIAGNOSTICS", 0)
    result = runner.invoke(
        app, ["check", str(tmp_path), "--language=javascript", "--isolated", "--format=json"]
    )

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "report exceeds the collection limit" in result.stderr
    [workspace] = calls
    assert not workspace.exists()
    assert all(file.read_bytes() == b"const value=1\n" for file in files)
