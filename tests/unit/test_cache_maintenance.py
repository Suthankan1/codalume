import hashlib
import os
from contextlib import contextmanager
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume import cache_maintenance, cli, managed_install
from codalume.managed_cache import ManagedCache, managed_target
from codalume.managed_manifest import ApprovedArtifact, ManagedTool

_PAYLOAD = b"verified tool"
_DIGEST = hashlib.sha256(_PAYLOAD).hexdigest()
_ARTIFACT = ApprovedArtifact(
    "fixture", "https://example.invalid", _DIGEST, len(_PAYLOAD), "raw", _DIGEST
)
runner = CliRunner()


@pytest.fixture
def cache_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ManagedCache:
    cache = ManagedCache(tmp_path.resolve() / "cache", managed_target())
    payload = tmp_path / "payload"
    payload.write_bytes(_PAYLOAD)
    records = {"ruff": ManagedTool("0.17.6", "MIT", "standalone", {cache.target: _ARTIFACT}, None)}

    @contextmanager
    def stage(tool, target, *, consent):
        assert (tool, target, consent) == ("ruff", cache.target, True)
        yield payload

    monkeypatch.setattr(cache_maintenance, "load_managed_manifest", lambda: records)
    monkeypatch.setattr(managed_install, "load_managed_manifest", lambda: records)
    monkeypatch.setattr(managed_install, "stage_managed_artifact", stage)
    monkeypatch.setattr(cli, "locate_managed_cache", lambda: cache)
    return cache


def test_inventory_and_update_preview_are_passive(cache_environment: ManagedCache) -> None:
    empty = runner.invoke(cli.app, ["cache", "list"])
    assert empty.exit_code == 0 and "No managed tool versions" in empty.stdout
    preview = runner.invoke(cli.app, ["cache", "update", "ruff"])
    assert preview.exit_code == 0 and "0.17.6" in preview.stdout
    assert f"{len(_PAYLOAD)}-byte" in preview.stdout
    assert not cache_environment.directory.exists()
    applied = runner.invoke(cli.app, ["cache", "update", "ruff", "--yes"])
    assert applied.exit_code == 0 and "verified" in applied.stdout
    listing = runner.invoke(cli.app, ["cache", "list"])
    assert listing.exit_code == 0
    assert f"ruff 0.17.6 active, 1 generation, {len(_PAYLOAD)} installed bytes" in listing.stdout
    assert managed_install.installed_managed_tool(cache_environment, "ruff") is not None


def test_prune_protects_active_lock_and_all_published_generations(
    cache_environment: ManagedCache,
) -> None:
    published = managed_install.install_managed_tool(cache_environment, "ruff", consent=True)
    entry = published.parent.parent
    retained = entry / ("gen-" + "0" * 32)
    retained.mkdir(mode=0o700)
    previous = retained / published.name
    previous.write_bytes(b"older")
    previous.chmod(0o700)
    pending = entry / ".pending"
    pending.mkdir(mode=0o700)
    partial = pending / published.name
    partial.write_bytes(b"staging")
    partial.chmod(0o700)
    pending_pointer = entry / ".active.pending"
    pending_pointer.write_bytes(b"pending")
    pending_pointer.chmod(0o600)
    lock = entry / ".lock"

    preview = runner.invoke(cli.app, ["cache", "prune"])
    assert preview.exit_code == 0 and "Would clear" in preview.stdout and partial.exists()
    with managed_install._entry_lock(lock):
        busy = runner.invoke(cli.app, ["cache", "prune", "--yes"])
        assert busy.exit_code == 2 and "Another process" in busy.stderr and partial.exists()
    applied = runner.invoke(cli.app, ["cache", "prune", "--yes"])
    assert applied.exit_code == 0 and "cleared" in applied.stdout
    assert not pending.exists() and not pending_pointer.exists() and lock.is_file()
    assert published.read_bytes() == _PAYLOAD and previous.read_bytes() == b"older"


def test_failed_update_preserves_previous_pinned_version(
    cache_environment: ManagedCache, monkeypatch: pytest.MonkeyPatch
) -> None:
    previous = managed_install.install_managed_tool(cache_environment, "ruff", consent=True)
    record = ManagedTool("0.17.7", "MIT", "standalone", {cache_environment.target: _ARTIFACT}, None)
    monkeypatch.setattr(managed_install, "load_managed_manifest", lambda: {"ruff": record})

    def fail(*_args, **_kwargs):
        raise OSError("fixture download failure")

    monkeypatch.setattr(managed_install, "stage_managed_artifact", fail)
    result = runner.invoke(cli.app, ["cache", "update", "ruff", "--yes"])

    assert result.exit_code == 2
    assert previous.read_bytes() == _PAYLOAD
    assert (previous.parent.parent / "active").read_bytes() == os.fsencode(previous.parent.name)
    assert managed_install.installed_managed_tool(cache_environment, "ruff") is None


def test_prune_rejects_linked_staging_and_preserves_outside_files(
    cache_environment: ManagedCache, tmp_path: Path
) -> None:
    published = managed_install.install_managed_tool(cache_environment, "ruff", consent=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / published.name
    sentinel.write_bytes(b"outside cache")
    try:
        (published.parent.parent / ".pending").symlink_to(outside, target_is_directory=True)
    except (NotImplementedError, OSError):
        pytest.skip("symbolic links are unavailable")

    result = runner.invoke(cli.app, ["cache", "prune", "--yes"])
    assert result.exit_code == 2
    assert sentinel.read_bytes() == b"outside cache"
    assert published.read_bytes() == _PAYLOAD
