import hashlib
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from codalume import managed_install
from codalume.managed_cache import (
    ManagedCache,
    ManagedCacheError,
    locate_managed_cache,
    managed_target,
)
from codalume.managed_install import (
    InstalledArtifactError,
    _entry_lock,
    install_managed_tool,
    installed_managed_tool,
)
from codalume.managed_manifest import ApprovedArtifact, ManagedTool

_PAYLOAD = b"verified native tool fixture"
_DIGEST = hashlib.sha256(_PAYLOAD).hexdigest()
_ARTIFACT = ApprovedArtifact(
    "fixture", "https://example.invalid", _DIGEST, len(_PAYLOAD), "raw", _DIGEST
)


def _cache(root: Path) -> ManagedCache:
    root = root.resolve()
    return locate_managed_cache(
        target=managed_target(),
        home=root,
        environ={"LOCALAPPDATA": str(root), "XDG_CACHE_HOME": str(root)},
    )


def _records(cache: ManagedCache) -> dict[str, ManagedTool]:
    return {"ruff": ManagedTool("0.17.6", "MIT", "standalone", {cache.target: _ARTIFACT}, None)}


@pytest.fixture
def local_stage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    cache = _cache(tmp_path)
    payload = tmp_path / "staged"
    payload.write_bytes(_PAYLOAD)
    calls: list[str] = []

    @contextmanager
    def stage(tool, target, *, consent):
        assert target == cache.target and consent
        calls.append(tool)
        yield payload

    monkeypatch.setattr(managed_install, "load_managed_manifest", lambda: _records(cache))
    monkeypatch.setattr(managed_install, "stage_managed_artifact", stage)
    return SimpleNamespace(cache=cache, calls=calls, payload=payload)


def test_missing_offline_cache_is_passive(local_stage) -> None:
    assert installed_managed_tool(local_stage.cache, "ruff") is None
    with pytest.raises(ManagedCacheError, match="approve setup"):
        install_managed_tool(local_stage.cache, "ruff", consent=True, offline=True)
    assert not local_stage.cache.directory.exists()
    assert local_stage.calls == []


def test_verified_entry_reused_and_corruption_requires_approved_recovery(local_stage) -> None:
    first = install_managed_tool(local_stage.cache, "ruff", consent=True)
    assert first.read_bytes() == _PAYLOAD
    assert installed_managed_tool(local_stage.cache, "ruff") == first
    assert install_managed_tool(local_stage.cache, "ruff", offline=True) == first
    assert local_stage.calls == ["ruff"]
    first.write_bytes(b"corrupt")

    with pytest.raises(InstalledArtifactError, match="pinned SHA-256"):
        install_managed_tool(local_stage.cache, "ruff")
    with pytest.raises(InstalledArtifactError, match="pinned SHA-256"):
        install_managed_tool(local_stage.cache, "ruff", consent=True, offline=True)
    assert local_stage.calls == ["ruff"]

    second = install_managed_tool(local_stage.cache, "ruff", consent=True)
    assert second != first and second.read_bytes() == _PAYLOAD
    assert first.read_bytes() == b"corrupt"
    assert local_stage.calls == ["ruff", "ruff"]


def test_digest_mismatch_cannot_activate_pending_generation(local_stage) -> None:
    local_stage.payload.write_bytes(b"tampered staging")
    with pytest.raises(InstalledArtifactError, match="pinned SHA-256"):
        install_managed_tool(local_stage.cache, "ruff", consent=True)
    assert installed_managed_tool(local_stage.cache, "ruff") is None
    local_stage.payload.write_bytes(_PAYLOAD)
    assert install_managed_tool(local_stage.cache, "ruff", consent=True).read_bytes() == _PAYLOAD


def test_recovery_preserves_unrelated_pending_files(local_stage) -> None:
    entry = local_stage.cache.entry("ruff", "0.17.6")
    local_stage.payload.write_bytes(b"tampered staging")
    with pytest.raises(InstalledArtifactError):
        install_managed_tool(local_stage.cache, "ruff", consent=True)
    unrelated = entry / ".pending" / "personal.txt"
    unrelated.write_bytes(b"unrelated")
    with pytest.raises(ManagedCacheError, match="unrelated files"):
        install_managed_tool(local_stage.cache, "ruff", consent=True)
    assert unrelated.read_bytes() == b"unrelated"


def _worker(root: Path, mode: str) -> None:
    cache = _cache(root)
    if mode == "lock":
        with _entry_lock(root / "waiting.lock"):
            (root / "locked").touch()
            time.sleep(10)
        return

    @contextmanager
    def stage(tool, target, *, consent):
        if mode == "interrupt":
            os._exit(37)
        with (root / "stage-count").open("ab") as log:
            log.write(b"1\n")
        time.sleep(0.15)
        yield root / "staged"

    with patch.object(managed_install, "load_managed_manifest", lambda: _records(cache)):
        with patch.object(managed_install, "stage_managed_artifact", stage):
            print(install_managed_tool(cache, "ruff", consent=True))


def _start_worker(root: Path, mode: str) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), str(root), mode],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
    )


def test_concurrent_processes_activate_only_one_generation(local_stage, tmp_path: Path) -> None:
    with _start_worker(tmp_path, "install") as first, _start_worker(tmp_path, "install") as second:
        try:
            first_out, first_err = first.communicate(timeout=10)
            second_out, second_err = second.communicate(timeout=10)
        finally:
            if first.poll() is None:
                first.kill()
            if second.poll() is None:
                second.kill()
    assert first.returncode == second.returncode == 0, (first_err, second_err)
    assert first_out == second_out
    assert (tmp_path / "stage-count").read_bytes() == b"1\n"
    assert installed_managed_tool(local_stage.cache, "ruff") == Path(first_out.strip())


def test_crash_releases_lock_and_does_not_mark_install_ready(local_stage, tmp_path: Path) -> None:
    with _start_worker(tmp_path, "interrupt") as process:
        try:
            _, error = process.communicate(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()
    assert process.returncode == 37, error
    assert installed_managed_tool(local_stage.cache, "ruff") is None
    recovered = install_managed_tool(local_stage.cache, "ruff", consent=True)
    assert recovered.read_bytes() == _PAYLOAD
    assert not (recovered.parent.parent / ".pending").exists()


def test_lock_wait_is_bounded_and_os_releases_dead_owner(tmp_path: Path) -> None:
    with _start_worker(tmp_path, "lock") as process:
        try:
            deadline = time.monotonic() + 5
            while not (tmp_path / "locked").exists():
                assert process.poll() is None and time.monotonic() < deadline
                time.sleep(0.02)
            with pytest.raises(ManagedCacheError, match="Another process"):
                with _entry_lock(tmp_path / "waiting.lock", timeout=0.05):
                    pytest.fail("the child still owns the lock")
        finally:
            if process.poll() is None:
                process.kill()
    with _entry_lock(tmp_path / "waiting.lock", timeout=0.05):
        assert (tmp_path / "waiting.lock").is_file()


if __name__ == "__main__":
    _worker(Path(sys.argv[1]), sys.argv[2])
