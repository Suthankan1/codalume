import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from codalume import managed_cache
from codalume.managed_cache import (
    ManagedCacheError,
    ManagedTarget,
    _check_posix_directory,
    locate_managed_cache,
    managed_target,
)


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_trusted_group_only_applies_to_ancestors() -> None:
    ancestor = SimpleNamespace(st_uid=os.geteuid(), st_gid=80, st_mode=0o775)
    _check_posix_directory(ancestor, private=False, trusted_group=80)
    with pytest.raises(ManagedCacheError, match="trusted parent directories"):
        _check_posix_directory(ancestor, private=False, trusted_group=81)
    with pytest.raises(ManagedCacheError, match="private to this user"):
        _check_posix_directory(ancestor, private=True, trusted_group=80)


@pytest.mark.parametrize(
    ("system", "machine", "expected"),
    [
        ("Linux", "x86_64", ManagedTarget.linux_x64),
        ("Linux", "aarch64", ManagedTarget.linux_arm64),
        ("Darwin", "x86_64", ManagedTarget.macos_x64),
        ("Darwin", "arm64", ManagedTarget.macos_arm64),
        ("Windows", "AMD64", ManagedTarget.windows_x64),
        ("Windows", "ARM64", ManagedTarget.windows_arm64),
    ],
)
def test_platform_aliases(system: str, machine: str, expected: ManagedTarget) -> None:
    assert managed_target(system=system, machine=machine) is expected


@pytest.mark.parametrize(
    ("platform_tag", "expected"),
    [("win-amd64", ManagedTarget.windows_x64), ("win-arm64", ManagedTarget.windows_arm64)],
)
def test_windows_target_uses_the_interpreter_build_with_no_machine_environment(
    platform_tag: str, expected: ManagedTarget, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(managed_cache, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(
        managed_cache, "sysconfig", SimpleNamespace(get_platform=lambda: platform_tag)
    )
    monkeypatch.setattr(managed_cache, "platform", SimpleNamespace(machine=lambda: ""))
    assert managed_target(system="Windows") is expected


@pytest.mark.parametrize(("system", "machine"), [("FreeBSD", "amd64"), ("Linux", "riscv64")])
def test_unsupported_target_has_local_fallback_guidance(system: str, machine: str) -> None:
    with pytest.raises(ManagedCacheError, match="locally installed tool"):
        managed_target(system=system, machine=machine)


@pytest.mark.parametrize(
    ("target", "variable", "configured", "default_base"),
    [
        (ManagedTarget.linux_x64, "XDG_CACHE_HOME", "relative/cache", ".cache"),
        (ManagedTarget.linux_arm64, "XDG_CACHE_HOME", "", ".cache"),
        (ManagedTarget.macos_arm64, "XDG_CACHE_HOME", "ignored", "Library/Caches"),
        (ManagedTarget.windows_x64, "LOCALAPPDATA", "", "AppData/Local"),
    ],
)
def test_user_cache_layout_is_passive(
    tmp_path: Path, target: ManagedTarget, variable: str, configured: str, default_base: str
) -> None:
    home = tmp_path.resolve()
    cache = locate_managed_cache(target=target, home=home, environ={variable: configured})
    expected_root = home / default_base / "codalume"
    assert cache.directory == expected_root
    assert cache.entry("ruff", "0.17.6") == expected_root / "v1" / "tool-ruff" / "0.17.6" / target
    assert list(home.iterdir()) == []


@pytest.mark.parametrize(
    ("target", "variable"),
    [
        (ManagedTarget.linux_x64, "XDG_CACHE_HOME"),
        (ManagedTarget.windows_arm64, "LOCALAPPDATA"),
    ],
)
def test_absolute_environment_base(tmp_path: Path, target: ManagedTarget, variable: str) -> None:
    home = tmp_path.resolve()
    base = home / "cache override"
    cache = locate_managed_cache(target=target, home=home, environ={variable: str(base)})

    assert cache.directory == base / "codalume"
    assert not base.exists()
    with pytest.raises(ManagedCacheError, match="absolute local cache path"):
        locate_managed_cache(target=target, home=home, environ={variable: str(base / "..")})


def test_relative_windows_cache_base_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ManagedCacheError, match="absolute local cache path"):
        locate_managed_cache(
            target=ManagedTarget.windows_x64,
            home=tmp_path.resolve(),
            environ={"LOCALAPPDATA": "relative"},
        )


@pytest.mark.parametrize(
    ("tool", "version"),
    [
        ("../ruff", "1.2.3"),
        ("ruff/subdir", "1.2.3"),
        (r"ruff\subdir", "1.2.3"),
        ("ruff", ".."),
        ("ruff", "1:2"),
        ("ruff", "/tmp/1"),
        ("ruff", "1."),
    ],
)
def test_unsafe_entry_components_are_rejected(tmp_path: Path, tool: str, version: str) -> None:
    cache = locate_managed_cache(
        target=ManagedTarget.linux_x64, home=tmp_path.resolve(), environ={}
    )
    with pytest.raises(ManagedCacheError, match="ID or version is invalid"):
        cache.entry(tool, version)


def test_rejects_file_in_place_of_cache_directory(tmp_path: Path) -> None:
    home = tmp_path.resolve()
    base = home / ".cache"
    base.mkdir()
    (base / "codalume").write_bytes(b"unrelated file")

    with pytest.raises(ManagedCacheError, match="real directories"):
        locate_managed_cache(target=ManagedTarget.linux_x64, home=home, environ={})


def test_rejects_cache_symlink_and_symlink_added_after_lookup(tmp_path: Path) -> None:
    home = tmp_path.resolve()
    cache = locate_managed_cache(target=ManagedTarget.linux_arm64, home=home, environ={})
    outside = home / "outside"
    outside.mkdir()
    cache.directory.parent.mkdir()
    try:
        cache.directory.symlink_to(outside, target_is_directory=True)
    except OSError as error:
        if os.name == "nt" and error.winerror == 1314:
            pytest.skip("Windows account cannot create test symlinks")
        raise

    with pytest.raises(ManagedCacheError, match="real directories"):
        locate_managed_cache(target=cache.target, home=home, environ={})
    with pytest.raises(ManagedCacheError, match="real directories"):
        cache.entry("ruff", "0.17.6")
    assert list(outside.iterdir()) == []


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_rejects_broad_permissions_and_missing_user_access(tmp_path: Path) -> None:
    home = tmp_path.resolve()
    cache = locate_managed_cache(target=ManagedTarget.linux_x64, home=home, environ={})
    cache.directory.mkdir(mode=0o700, parents=True)
    cache.directory.chmod(0o750)
    with pytest.raises(ManagedCacheError, match="private to this user"):
        cache.entry("ruff", "0.17.6")

    cache.directory.chmod(0o500)
    with pytest.raises(ManagedCacheError, match="read, write and search access"):
        cache.entry("ruff", "0.17.6")

    cache.directory.chmod(0o700)
    cache.directory.parent.chmod(0o777)
    with pytest.raises(ManagedCacheError, match="trusted parent directories"):
        cache.entry("ruff", "0.17.6")


def test_inspection_error_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path.resolve()
    cache = locate_managed_cache(target=ManagedTarget.macos_x64, home=home, environ={})
    cache.directory.parent.mkdir(parents=True)
    lstat = Path.lstat

    def deny_cache_access(path: Path) -> os.stat_result:
        if path == cache.directory.parent:
            raise PermissionError("access denied")
        return lstat(path)

    monkeypatch.setattr(Path, "lstat", deny_cache_access)
    with pytest.raises(ManagedCacheError, match="Cannot inspect the managed cache path"):
        cache.entry("ruff", "0.17.6")


def test_reparse_directory_is_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path.resolve()
    cache = locate_managed_cache(target=ManagedTarget.windows_x64, home=home, environ={})
    cache.directory.parent.mkdir(parents=True)
    lstat = Path.lstat

    def report_reparse_point(path: Path) -> os.stat_result | SimpleNamespace:
        if path == cache.directory:
            return SimpleNamespace(
                st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT
            )
        return lstat(path)

    monkeypatch.setattr(Path, "lstat", report_reparse_point)
    with pytest.raises(ManagedCacheError, match="real directories"):
        cache.entry("ruff", "0.17.6")
