"""Format source snapshots with local executables that read stdin."""

import os
import subprocess

from codalume.discovery import Language, SourceTree, executable
from codalume.source_edit import SourceChange
from codalume.source_io import read_snapshot

_BIOME = ("biome", "format", "--colors=off")

COMMANDS = {
    Language.go: ("gofmt",),
    Language.javascript: _BIOME,
    Language.typescript: _BIOME,
    Language.java: (
        "google-java-format",
        "--cleanup=false",
        "--skip-sorting-imports",
        "--skip-removing-unused-imports",
        "--skip-reordering-modifiers",
        "--skip-reflowing-long-strings",
        "--skip-javadoc-formatting",
        "-",
    ),
}
JAVA_STARTUP_ENV = frozenset(
    {"JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS", "CLASSPATH"}
)


class ExternalFormatError(Exception):
    """A formatter was unavailable or could not format source."""


def propose_external_format(sources: SourceTree, language: Language) -> list[SourceChange]:
    name, *arguments = COMMANDS[language]
    tool = executable(name)
    if tool is None:
        raise ExternalFormatError(f"{name} is required. Put its executable on PATH.")
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper() not in JAVA_STARTUP_ENV and not key.upper().startswith(("GO", "BIOME_"))
    }
    changes = []
    for file in sources.files_for(language):
        before = read_snapshot(sources.root, file)
        command = [tool, *arguments]
        if name == "biome":
            command.append(f"--stdin-file-path={sources.root / file}")
        try:
            result = subprocess.run(
                command,
                cwd=sources.root,
                env=env,
                input=before.content,
                capture_output=True,
                timeout=30,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ExternalFormatError(f"{name} timed out on {file.as_posix()!r}.") from exc
        except (OSError, ValueError) as exc:
            raise ExternalFormatError(f"Could not run {name}: {exc}") from exc
        if result.returncode:
            detail = result.stderr.decode("utf-8", errors="replace").partition("\n")[0][:300]
            raise ExternalFormatError(f"{name} failed on {file.as_posix()!r}: {detail!r}")
        if before.content != result.stdout:
            changes.append(SourceChange(file, before, result.stdout))
    return changes
