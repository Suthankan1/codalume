import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume import external_formatter
from codalume.cli import app
from codalume.discovery import executable
from codalume.source_edit import supports_write

runner = CliRunner()
requires_terraform = pytest.mark.skipif(
    executable("terraform") is None, reason="Terraform is unavailable"
)


def test_scan_includes_terraform_sources_and_skips_downloaded_modules(tmp_path: Path) -> None:
    for name in ("main.tf", "variables.tfvars", "terraform.tfstate", "other.tf.json"):
        (tmp_path / name).touch()
    modules = tmp_path / ".terraform" / "modules"
    modules.mkdir(parents=True)
    (modules / "module.tf").touch()
    result = runner.invoke(app, ["scan", str(tmp_path)])
    assert result.exit_code == 0
    assert result.stdout == "terraform\tmain.tf\nterraform\tvariables.tfvars\n"


@requires_terraform
def test_terraform_preview_has_no_writes_or_environment_side_effects(tmp_path, monkeypatch) -> None:
    contents = b'variable "x"{\n default="value"\n}\n'
    source = tmp_path / "main.tf"
    source.write_bytes(contents)
    log = tmp_path / "terraform.log"
    monkeypatch.setenv("TF_LOG", "TRACE")
    monkeypatch.setenv("TF_LOG_PATH", str(log))
    monkeypatch.setenv("TF_CLI_ARGS_fmt", "-not-a-real-option")

    result = runner.invoke(app, ["format", str(tmp_path), "--language=terraform", "--diff"])
    assert result.exit_code == 1
    assert "+++ b/main.tf" in result.stdout
    assert '+  default = "value"' in result.stdout
    assert source.read_bytes() == contents
    assert not log.exists()
    assert not (tmp_path / ".terraform").exists()


@requires_terraform
@pytest.mark.skipif(not supports_write(), reason="write requires openat support")
def test_terraform_write_applies_only_to_discovered_hcl(tmp_path: Path) -> None:
    variables = tmp_path / "example.tfvars"
    variables.write_bytes(b'x="value"\n')
    state = tmp_path / "terraform.tfstate"
    state.write_bytes(b'{"version":4}\n')
    result = runner.invoke(app, ["format", str(tmp_path), "--language=terraform", "--write"])
    assert result.exit_code == 0
    assert result.stdout == "Updated 1 file.\n"
    assert variables.read_bytes() == b'x = "value"\n'
    assert state.read_bytes() == b'{"version":4}\n'


@requires_terraform
def test_terraform_syntax_error_identifies_file_without_printing_source(tmp_path: Path) -> None:
    (tmp_path / "broken.tf").write_bytes(b"x=\n")
    result = runner.invoke(app, ["format", str(tmp_path), "--language=terraform", "--diff"])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "terraform failed on 'broken.tf'" in result.stderr
    assert "Invalid expression" in result.stderr
    assert "x=" not in result.stderr


@requires_terraform
def test_terraform_check_uses_only_fmt_and_reports_hcl_locations(tmp_path, monkeypatch):
    source = tmp_path / "main.tf"
    variables = tmp_path / "vars file.tfvars"
    before = {
        source: b'variable "answer" {\n  default=42\n}\n',
        variables: b"answer=42\n",
    }
    for file, data in before.items():
        file.write_bytes(data)
    run_tool = external_formatter.run_tool
    invocations = []

    def record_command(command, **kwargs):
        invocations.append(command[1:])
        return run_tool(command, **kwargs)

    monkeypatch.setattr(external_formatter, "run_tool", record_command)
    args = ["check", str(tmp_path), "--language=terraform", "--format=json"]

    result = runner.invoke(app, args)

    assert result.exit_code == 1, result.stderr
    findings = json.loads(result.stdout)["diagnostics"]
    assert [(d["path"], d["line"], d["column"], d["code"]) for d in findings] == [
        ("main.tf", 2, 1, "TF001"),
        ("vars file.tfvars", 1, 1, "TF001"),
    ]
    assert {file: file.read_bytes() for file in before} == before
    assert invocations == [["fmt", "-no-color", "-write=false", "-"]] * 2
    assert set(tmp_path.iterdir()) == set(before)

    source.write_bytes(b'variable "answer" {\n  default = 42\n}\n')
    variables.write_bytes(b"answer = 42\n")
    clean = runner.invoke(app, args)
    assert clean.exit_code == 0, clean.stderr
    assert json.loads(clean.stdout) == {"schema_version": 1, "diagnostics": []}
    assert set(tmp_path.iterdir()) == set(before)


@requires_terraform
def test_terraform_check_failure_has_no_partial_json(tmp_path: Path) -> None:
    earlier = tmp_path / "a.tfvars"
    later = tmp_path / "z.tf"
    earlier.write_bytes(b"x=1\n")
    later.write_bytes(b"x=\n")

    result = runner.invoke(app, ["check", str(tmp_path), "--language=terraform", "--format=json"])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "terraform failed on 'z.tf'" in result.stderr
    assert earlier.read_bytes() == b"x=1\n"
    assert later.read_bytes() == b"x=\n"
