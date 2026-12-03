import json
from importlib.resources import files
from pathlib import Path

import pytest

from codalume.managed_cache import ManagedTarget
from codalume.managed_manifest import ManagedManifestError, _parse_manifest, load_managed_manifest


def test_packaged_manifest_covers_every_managed_target() -> None:
    tools = load_managed_manifest()
    assert set(tools["ruff"].artifacts) == set(tools["biome"].artifacts) == set(ManagedTarget)
    assert tools["ruff"].version == "0.17.6"
    assert tools["biome"].version == "2.6.9"
    assert tools["ruff"].artifacts[ManagedTarget.windows_arm64].format == "zip"
    assert tools["ruff"].artifacts[ManagedTarget.macos_x64].format == "tar.gz"
    biome = tools["biome"].artifacts[ManagedTarget.linux_x64]
    assert biome.format == "raw"
    assert biome.sha256 == "5409e32eb17b47e0d1d9bbf213b749eba1f9c35d8b18fbd2ee55971157918a57"
    assert all(
        not tool.artifacts and tool.deferred_reason
        for name, tool in tools.items()
        if name not in {"ruff", "biome", "google-java-format", "gofmt", "codalume-go-readability"}
    )


def test_java_manifest_only_approves_native_release_targets() -> None:
    java = load_managed_manifest()["google-java-format"]
    assert set(java.artifacts) == {
        ManagedTarget.macos_arm64,
        ManagedTarget.linux_arm64,
        ManagedTarget.linux_x64,
        ManagedTarget.windows_x64,
    }
    assert java.version == "2.0.0" and java.deferred_reason
    assert all(
        asset.format == "raw" and asset.binary_sha256 == asset.sha256
        for asset in java.artifacts.values()
    )


def test_go_manifest_pins_archive_and_executable_for_each_target() -> None:
    gofmt = load_managed_manifest()["gofmt"]
    assert gofmt.version == "1.26.0"
    assert set(gofmt.artifacts) == set(ManagedTarget)
    for target, artifact in gofmt.artifacts.items():
        assert artifact.sha256 != artifact.binary_sha256
        assert artifact.url.startswith("https://go.dev/dl/go1.26.0.")
        assert artifact.format == (
            "go-sdk-zip" if target.startswith("windows") else "go-sdk-tar.gz"
        )


def test_go_readability_manifest_pins_only_native_verified_release_targets() -> None:
    helper = load_managed_manifest()["codalume-go-readability"]
    assert helper.version == "0.1.0a3" and helper.deferred_reason
    assert set(helper.artifacts) == {
        ManagedTarget.linux_x64,
        ManagedTarget.linux_arm64,
        ManagedTarget.macos_arm64,
        ManagedTarget.windows_x64,
    }
    for target, artifact in helper.artifacts.items():
        assert artifact.format == "go-helper-zip" and artifact.sha256 != artifact.binary_sha256
        assert artifact.name == f"codalume-go-readability-0.1.0a3-afc32e259f38-{target}.zip"
        assert "/go-helper-v0.1.0-alpha.3/" in artifact.url


def test_manifest_does_not_read_repository_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "managed_artifacts_v1.json").write_bytes(b"replace the packaged file")
    (tmp_path / ".codalume.toml").write_text('[tools.ruff]\nurl = "https://example.com/ruff"\n')
    monkeypatch.chdir(tmp_path)

    assert load_managed_manifest()["ruff"].artifacts


@pytest.fixture
def manifest_data() -> dict:
    content = files("codalume").joinpath("managed_artifacts_v1.json").read_bytes()
    return json.loads(content)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("url", "http://github.com/astral-sh/ruff", "Unapproved artifact"),
        ("url", "https://github.com.evil.example/astral-sh/ruff", "Unapproved artifact"),
        ("url", "https://github.com/other-owner/ruff/releases/download/0.17.6/ruff", "Unapproved"),
        ("url", "https://example.com/ruff%2F..", "Unapproved"),
        ("name", "../ruff.zip", "Unapproved artifact"),
        ("format", "raw", "Unapproved artifact"),
        ("sha256", "unsafe", "Invalid SHA-256"),
        ("size", True, "Invalid artifact size"),
        ("size", 134_217_729, "Invalid artifact size"),
    ],
)
def test_invalid_artifact_fields_fail_closed(
    manifest_data: dict, field: str, value: object, message: str
) -> None:
    manifest_data["tools"]["ruff"]["artifacts"]["linux-x64"][field] = value
    with pytest.raises(ManagedManifestError, match=message):
        _parse_manifest(json.dumps(manifest_data).encode())


def test_missing_artifact_requires_deferral(manifest_data: dict) -> None:
    del manifest_data["tools"]["ruff"]["artifacts"]["windows-x64"]
    with pytest.raises(ManagedManifestError, match="requires an explicit deferral"):
        _parse_manifest(json.dumps(manifest_data).encode())


def test_incomplete_artifact_is_rejected(manifest_data: dict) -> None:
    del manifest_data["tools"]["ruff"]["artifacts"]["linux-x64"]["sha256"]
    with pytest.raises(ManagedManifestError, match="Incomplete or unexpected artifact fields"):
        _parse_manifest(json.dumps(manifest_data).encode())


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b'{"tools":{"ruff":{"version":"1","version":"2"}}}', "duplicate keys"),
        (b'{"schema_version":true,"tools":{}}', "invalid installed tool manifest schema"),
        (b'{"schema_version":2,"tools":{}}', "invalid installed tool manifest schema"),
        (b'{"schema_version":1,"tools":{}}', "unknown or missing managed tools"),
        (b"\xff", "not valid UTF-8 JSON"),
        (b" " * 65_537, "size limit"),
    ],
)
def test_invalid_manifest_is_rejected(content: bytes, message: str) -> None:
    with pytest.raises(ManagedManifestError, match=message):
        _parse_manifest(content)
