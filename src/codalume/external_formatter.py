"""Format source snapshots with local executables that read stdin."""

import os
import subprocess

from codalume.discovery import Language, SourceTree, executable
from codalume.source_edit import EditProposals, SourceChange
from codalume.source_io import read_snapshot
from codalume.tool_process import ToolOutputError, run_tool

_BIOME = ("biome", "format", "--colors=off")

COMMANDS = {
    Language.csharp: (
        "csharpier",
        "format",
        "--no-cache",
        "--no-msbuild-check",
        "--log-level",
        "Error",
    ),
    Language.go: ("gofmt",),
    Language.javascript: _BIOME,
    Language.typescript: _BIOME,
    Language.terraform: ("terraform", "fmt", "-no-color", "-write=false", "-"),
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
FILENAME_OPTIONS = {"biome": "--stdin-file-path", "csharpier": "--stdin-path"}
STARTUP_ENV = frozenset(
    {
        "JAVA_TOOL_OPTIONS",
        "_JAVA_OPTIONS",
        "JDK_JAVA_OPTIONS",
        "CLASSPATH",
        "DOTNET_STARTUP_HOOKS",
        "DOTNET_ADDITIONAL_DEPS",
        "DOTNET_SHARED_STORE",
        "CORECLR_ENABLE_PROFILING",
    }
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
        if key.upper() not in STARTUP_ENV and not key.upper().startswith(("GO", "BIOME_", "TF_"))
    }
    if name == "terraform":
        env.update(CHECKPOINT_DISABLE="1", TF_CLI_CONFIG_FILE=os.devnull)
    if name == "csharpier":
        env.update(DOTNET_CLI_TELEMETRY_OPTOUT="1")
    proposals = EditProposals()
    for file in sources.files_for(language):
        before = read_snapshot(sources.root, file)
        command = [tool, *arguments]
        if filename_option := FILENAME_OPTIONS.get(name):
            command.extend((filename_option, str(sources.root / file)))
        try:
            result = run_tool(
                command,
                cwd=sources.root,
                env=env,
                content=before.content,
            )
        except subprocess.TimeoutExpired as exc:
            raise ExternalFormatError(f"{name} timed out on {file.as_posix()!r}.") from exc
        except ToolOutputError as exc:
            raise ExternalFormatError(f"{name} failed on {file.as_posix()!r}: {exc}") from exc
        except (OSError, ValueError) as exc:
            raise ExternalFormatError(f"Could not run {name}: {exc}") from exc
        if result.returncode:
            detail = (
                result.stderr.decode("utf-8", errors="replace").strip().partition("\n")[0][:300]
            )
            raise ExternalFormatError(f"{name} failed on {file.as_posix()!r}: {detail!r}")
        if name == "csharpier" and not result.stdout:
            # CSharpier emits no bytes for ignored or generated files.
            continue
        if before.content != result.stdout:
            proposals.add(file, before, result.stdout)
    return proposals.changes
