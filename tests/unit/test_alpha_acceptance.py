import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume.cli import app
from codalume.discovery import executable
from codalume.source_edit import supports_write

runner = CliRunner()

SOURCES = {
    "python": ("example.py", b"import os\n\nanswer=42\n"),
    "go": ("example.go", b"package demo\nfunc Run(){}\n"),
    "java": ("Example.java", b"class Example{}\n"),
    "javascript": ("example.js", b'const item={key:"value"}\n'),
    "typescript": ("example.ts", b"const count:number=2\n"),
    "terraform": ("example.tf", b'variable "x"{\n default="value"\n}\n'),
    "csharp": ("Example.cs", b"public class Example{public int X=1;}\n"),
}
SCOPE = "workspace 資料"
EXCLUDED = {
    f"{SCOPE}/ignored.py": b"import os\n",
    f"{SCOPE}/target/Generated.java": b"class Generated{}\n",
}


@pytest.fixture
def mixed_checkout(tmp_path: Path) -> dict[str, bytes]:
    git = executable("git")
    if git is None:
        pytest.skip("Git is required for the working-tree acceptance fixture")
    subprocess.run([git, "init", "--quiet"], cwd=tmp_path, check=True, capture_output=True)
    (tmp_path / ".gitignore").write_text("ignored.py\ntarget/\n", encoding="utf-8")
    files = {f"{SCOPE}/{name}": content for name, content in SOURCES.values()}
    files.update(EXCLUDED)
    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    subprocess.run(
        [git, "add", "-f", "--", f"{SCOPE}/target/Generated.java"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    return files


def test_scan_mixed_checkout(tmp_path: Path, mixed_checkout: dict[str, bytes]) -> None:
    result = runner.invoke(app, ["scan", str(tmp_path)])

    assert result.exit_code == 0, result.stderr
    assert set(result.stdout.splitlines()) == {
        f"{language}\t{SCOPE}/{name}" for language, (name, _) in SOURCES.items()
    }
    assert {name: (tmp_path / name).read_bytes() for name in mixed_checkout} == mixed_checkout


def test_audit_mixed_checkout_with_native_tools(
    tmp_path: Path, mixed_checkout: dict[str, bytes]
) -> None:
    missing = [
        tool
        for tool in ("gofmt", "google-java-format", "biome", "terraform", "csharpier")
        if executable(tool) is None
    ]
    if missing:
        pytest.skip(f"Mixed native audit requires {', '.join(missing)}")
    args = ["audit", str(tmp_path), *(f"--check={language}" for language in SOURCES)]

    result = runner.invoke(app, [*args, "--format=json-v2"])

    assert result.exit_code == 1, result.stderr
    report = json.loads(result.stdout)
    assert (report["schema_version"], report["column_encoding"]) == (2, "utf-16")
    assert sorted(row["path"] for row in report["diagnostics"]) == sorted(
        f"{SCOPE}/{name}" for name, _ in SOURCES.values()
    )
    assert {name: (tmp_path / name).read_bytes() for name in mixed_checkout} == mixed_checkout


@pytest.mark.skipif(not supports_write(), reason="write requires openat support")
def test_safe_fix_preview_and_apply_preserve_other_scopes(
    tmp_path: Path, mixed_checkout: dict[str, bytes]
) -> None:
    python_file = f"{SCOPE}/example.py"
    args = ["fix", str(tmp_path), "--isolated"]

    preview = runner.invoke(app, [*args, "--diff"])
    assert preview.exit_code == 1, preview.stderr
    assert preview.stdout.splitlines()[1] == (
        r'+++ "b/workspace \350\263\207\346\226\231/example.py"'
    )
    assert "-import os" in preview.stdout.splitlines()
    assert {name: (tmp_path / name).read_bytes() for name in mixed_checkout} == mixed_checkout

    applied = runner.invoke(app, [*args, "--write"])
    assert applied.exit_code == 0, applied.stderr
    assert (tmp_path / python_file).read_bytes() == b"\nanswer=42\n"
    expected = {**mixed_checkout, python_file: b"\nanswer=42\n"}
    assert runner.invoke(app, [*args, "--diff"]).exit_code == 0
    assert {name: (tmp_path / name).read_bytes() for name in mixed_checkout} == expected


@pytest.mark.skipif(executable("gofmt") is None, reason="gofmt is unavailable")
def test_malformed_source_discards_mixed_audit_output(
    tmp_path: Path, mixed_checkout: dict[str, bytes]
) -> None:
    broken = f"{SCOPE}/broken.go"
    mixed_checkout[broken] = b"package demo\nfunc Broken(\n"
    (tmp_path / broken).write_bytes(mixed_checkout[broken])

    result = runner.invoke(
        app, ["audit", str(tmp_path), "--check=python", "--check=go", "--format=json-v2"]
    )

    assert result.exit_code == 2
    assert result.stdout == ""
    assert broken in result.stderr
    assert {name: (tmp_path / name).read_bytes() for name in mixed_checkout} == mixed_checkout
