import os
from pathlib import Path

from pytest import MonkeyPatch

from codalume.capabilities import CAPABILITIES, tool_availability
from codalume.discovery import Language


def test_capabilities_cover_supported_operations() -> None:
    formatters = {
        Language.python: "ruff",
        Language.go: "gofmt",
        Language.java: "google-java-format",
        Language.javascript: "biome",
        Language.typescript: "biome",
        Language.terraform: "terraform",
        Language.csharp: "csharpier",
    }
    expected = {(language, "scan", None, False) for language in Language}
    expected.update(
        (language, operation, formatter, False)
        for language, formatter in formatters.items()
        for operation in ("check", "format")
    )
    expected.update(
        {
            (Language.python, "fix", "ruff", False),
            (Language.python, "readability", None, False),
            (Language.go, "readability", "codalume-go-readability", True),
            (Language.javascript, "check --lint --isolated", "biome", False),
            (Language.typescript, "check --lint --isolated", "biome", False),
            (Language.javascript, "readability", "biome", False),
            (Language.typescript, "readability", "biome", False),
        }
    )
    assert len(CAPABILITIES) == len(expected)
    assert {
        (row.language, row.operation, row.executable, row.optional_helper) for row in CAPABILITIES
    } == expected


def test_availability_only_resolves_absolute_path_entries(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    absolute = tmp_path / "absolute"
    relative = tmp_path / "relative"
    for directory, name in ((absolute, "biome"), (relative, "ruff")):
        directory.mkdir()
        # The file can be located but is deliberately not a runnable native tool.
        filename = f"{name}.exe" if os.name == "nt" else name
        tool = directory / filename
        tool.write_bytes(b"invalid executable")
        tool.chmod(0o700)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", os.pathsep.join(("relative", str(absolute))))
    assert tool_availability() == {
        "ruff": False,
        "gofmt": False,
        "codalume-go-readability": False,
        "google-java-format": False,
        "biome": True,
        "terraform": False,
        "csharpier": False,
        "git": False,
    }
