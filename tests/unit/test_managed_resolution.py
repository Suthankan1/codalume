import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from codalume import managed_resolution
from codalume.discovery import SourceTree
from codalume.managed_resolution import resolve_managed_tool
from codalume.ruff_adapter import lint

_RUFF = "ruff.exe" if os.name == "nt" else "ruff"


@pytest.fixture
def locations(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = tmp_path.resolve()
    workspace = root / "project"
    workspace.mkdir()
    paths = [workspace / "bin", root / "first", root / "second", root / "cache"]
    for directory in paths:
        directory.mkdir()
        local = directory / _RUFF
        local.write_bytes(b"test executable")
        local.chmod(0o700)
    shadow, first, second, managed = [directory / _RUFF for directory in paths]
    monkeypatch.setenv("PATH", os.pathsep.join(str(directory) for directory in paths[:3]))
    monkeypatch.setattr(managed_resolution, "installed_managed_tool", lambda *_: managed)
    cache = object()
    return SimpleNamespace(
        workspace=workspace, shadow=shadow, first=first, second=second, managed=managed, cache=cache
    )


def test_matches_exact_version_and_reports_skipped_candidate(locations, monkeypatch) -> None:
    calls = []

    def tool(command, *, cwd, env, timeout):
        path = Path(command[0])
        calls.append(path)
        assert command[1:] == ["--version"]
        assert not cwd.is_relative_to(locations.workspace)
        assert timeout == 3 and "PATH" not in env
        version = b"ruff 0.17.5" if path == locations.first else b"ruff 0.17.6"
        return subprocess.CompletedProcess(command, 0, version, b"")

    monkeypatch.setattr(managed_resolution, "run_tool", tool)
    result = resolve_managed_tool("ruff", locations.workspace, cache=locations.cache)
    assert (result.executable, result.provenance, result.version) == (
        locations.second,
        "path",
        "0.17.6",
    )
    assert "requires 0.17.6" in result.reason
    assert calls == [locations.first, locations.second]


def test_trusted_override_wins_and_rejected_override_is_terminal(locations, monkeypatch) -> None:
    calls = []

    def tool(command, **kwargs):
        calls.append(Path(command[0]))
        return subprocess.CompletedProcess(command, 0, b"ruff 0.17.6", b"")

    monkeypatch.setattr(managed_resolution, "run_tool", tool)
    result = resolve_managed_tool(
        "ruff", locations.workspace, override=locations.second, cache=locations.cache
    )
    assert result.executable == locations.second
    assert result.provenance == "override"
    rejected = resolve_managed_tool(
        "ruff", locations.workspace, override=locations.shadow, cache=locations.cache
    )
    assert rejected.executable is None
    assert "inside the workspace" in rejected.reason
    assert calls == [locations.second]


def test_pinned_policy_and_cache_fallback_are_distinct(locations, monkeypatch) -> None:
    calls = []

    def tool(command, **kwargs):
        path = Path(command[0])
        calls.append(path)
        version = b"ruff 0.17.6" if path == locations.managed else b"ruff 0.16.0"
        return subprocess.CompletedProcess(command, 0, version, b"")

    monkeypatch.setattr(managed_resolution, "run_tool", tool)
    automatic = resolve_managed_tool("ruff", locations.workspace, cache=locations.cache)
    assert automatic.executable == locations.managed
    assert automatic.provenance == "managed"
    assert "Found ruff 0.16.0" in automatic.reason
    assert calls == [locations.first, locations.second, locations.managed]

    calls.clear()
    pinned = resolve_managed_tool(
        "ruff", locations.workspace, cache=locations.cache, pinned_only=True
    )
    assert pinned.executable == locations.managed and pinned.provenance == "managed"
    assert calls == [locations.managed]
    monkeypatch.setattr(managed_resolution, "installed_managed_tool", lambda *_: None)
    missing = resolve_managed_tool(
        "ruff", locations.workspace, cache=locations.cache, pinned_only=True
    )
    assert missing.executable is None and "Run approved setup" in missing.reason
    assert calls == [locations.managed]


@pytest.mark.parametrize(
    ("stdout", "stderr", "status"),
    [(b"prefix ruff 0.17.6", b"", 0), (b"ruff 0.17.6", b"warning", 0), (b"ruff 0.17.6", b"", 1)],
)
def test_malformed_version_is_rejected(locations, monkeypatch, stdout, stderr, status) -> None:
    def tool(command, **kwargs):
        return subprocess.CompletedProcess(command, status, stdout, stderr)

    monkeypatch.setattr(managed_resolution, "run_tool", tool)
    result = resolve_managed_tool("ruff", locations.workspace, override=locations.first)
    assert result.executable is None
    assert "unexpected response" in result.reason


def test_version_timeout_is_actionable(locations, monkeypatch) -> None:
    def tool(command, **kwargs):
        raise subprocess.TimeoutExpired(command, timeout=3)

    monkeypatch.setattr(managed_resolution, "run_tool", tool)
    result = resolve_managed_tool("ruff", locations.workspace, override=locations.first)
    assert result.executable is None
    assert "version probe timed out" in result.reason


def test_symlink_from_outside_workspace_does_not_execute_workspace_file(
    locations, monkeypatch
) -> None:
    link = locations.first.parent / f"linked-{_RUFF}"
    try:
        link.symlink_to(locations.shadow)
    except OSError as error:
        if os.name == "nt" and error.winerror == 1314:
            pytest.skip("Windows account cannot create test symlinks")
        raise
    monkeypatch.setattr(managed_resolution, "run_tool", lambda *a, **kw: pytest.fail("tool ran"))
    result = resolve_managed_tool("ruff", locations.workspace, override=link)
    assert result.executable is None
    assert "inside the workspace" in result.reason


def test_biome_version_metadata_uses_its_native_report(locations, monkeypatch) -> None:
    monkeypatch.setattr(
        managed_resolution,
        "run_tool",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, b"Version: 2.6.9\n", b""),
    )
    result = resolve_managed_tool("biome", locations.workspace, override=locations.first)
    assert (result.provenance, result.version) == ("override", "2.6.9")


def test_absolute_ruff_path_preserves_legacy_lint(locations, monkeypatch) -> None:
    from codalume import ruff_adapter

    (locations.workspace / "sample.py").write_bytes(b"pass\n")
    sources = SourceTree(locations.workspace, None, (Path("sample.py"),))
    selected = []
    monkeypatch.setattr(ruff_adapter, "executable", lambda _: str(locations.first))

    def fake_run(command, **kwargs):
        selected.append(Path(command[0]))
        return subprocess.CompletedProcess(command, 0, b"[]", b"")

    monkeypatch.setattr(ruff_adapter, "run_tool", fake_run)
    assert lint(sources) == lint(sources, executable_path=locations.second) == []
    assert selected == [locations.first, locations.second]
