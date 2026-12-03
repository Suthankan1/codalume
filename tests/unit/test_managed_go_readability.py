import hashlib
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume import (
    go_readability,
    managed_artifacts,
    managed_install,
    managed_resolution,
    managed_setup,
)
from codalume.cli import app
from codalume.managed_cache import ManagedCache, managed_target
from codalume.managed_manifest import ApprovedArtifact, ManagedTool

_HELPER = "codalume-go-readability"


def test_approved_helper_setup_and_offline_readability_avoid_gofmt_and_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    workspace = root / "workspace"
    workspace.mkdir()
    (workspace / "fixture.go").write_bytes(b"package demo\nfunc Measure(a, b int) {\n}\n")
    cache = ManagedCache(root / "cache", managed_target())
    name = f"{_HELPER}.exe" if cache.target.startswith("windows") else _HELPER
    helper = b"test standalone helper"
    archive = root / "helper.zip"
    with zipfile.ZipFile(archive, "w") as package:
        package.writestr(name, helper)
        for member in ("metadata.json", "LICENSE-Codalume.txt", "LICENSE-Go.txt"):
            package.writestr(member, b"fixture")
    record = ApprovedArtifact(
        archive.name,
        "https://example.invalid/fixture.zip",
        hashlib.sha256(archive.read_bytes()).hexdigest(),
        archive.stat().st_size,
        "go-helper-zip",
        hashlib.sha256(helper).hexdigest(),
    )
    tools = {
        _HELPER: ManagedTool("0.1.0a3", "Apache-2.0", "standalone", {cache.target: record}, None)
    }
    for module in (managed_artifacts, managed_install, managed_resolution, managed_setup):
        monkeypatch.setattr(module, "load_managed_manifest", lambda: tools)
    monkeypatch.setattr(managed_setup, "locate_managed_cache", lambda: cache)
    monkeypatch.setenv("PATH", "")
    calls = []

    def transfer(artifact, destination):
        calls.append(artifact)
        shutil.copyfile(archive, destination)

    monkeypatch.setattr(managed_artifacts, "_download", transfer)
    runner = CliRunner()
    setup = ["setup", str(workspace), "--tool", _HELPER]
    refused = runner.invoke(app, setup)
    assert refused.exit_code == 2 and not calls and not cache.directory.exists()
    result = runner.invoke(app, [*setup, "--yes"])
    assert result.exit_code == 0 and calls == [record]
    binary = managed_install.installed_managed_tool(cache, _HELPER)
    assert binary is not None and binary.read_bytes() == helper
    assert runner.invoke(app, [*setup, "--offline"]).exit_code == 0

    def report(command, *, cwd, env, content):
        assert command == [str(binary), "--nesting"] and cwd == workspace
        assert content.startswith(b"package demo")
        response = {
            "schema_version": 3,
            "parse_error": None,
            "functions": [
                {
                    "name": "Measure",
                    "parameters": 2,
                    "line": 2,
                    "column": 1,
                    "end_line": 3,
                    "nesting": 2,
                }
            ],
        }
        return subprocess.CompletedProcess(command, 0, json.dumps(response).encode(), b"")

    monkeypatch.setattr(go_readability, "run_tool", report)
    args = [
        "readability",
        str(workspace),
        "--language=go",
        "--managed",
        "--format=json-v2",
        "--max-parameters=1",
        "--max-function-lines=1",
        "--max-nesting=1",
    ]
    checked = runner.invoke(app, args)
    assert checked.exit_code == 1 and checked.stderr == ""
    findings = json.loads(checked.stdout)["diagnostics"]
    assert {item["code"] for item in findings} == {"GO002", "GO003", "GO004"}
    binary.write_bytes(b"corrupt")
    corrupt = runner.invoke(app, args)
    assert corrupt.exit_code == 2 and not corrupt.stdout and "SHA-256" in corrupt.stderr
    assert calls == [record]
