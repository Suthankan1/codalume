"""Format source snapshots with local executables that read stdin."""

import os
import subprocess
import tempfile
from contextlib import nullcontext
from io import BytesIO
from itertools import zip_longest
from pathlib import Path

from codalume.diagnostics import Diagnostic, sorted_diagnostics
from codalume.discovery import Language, SourceTree, executable
from codalume.source_edit import EditProposals, SourceChange
from codalume.source_io import read_snapshot
from codalume.tool_process import ToolOutputError, run_tool

_BIOME = ("biome", "format", "--colors=off")
BIOME_LANGUAGES = frozenset({Language.javascript, Language.typescript})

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
_FORMAT_CHECK_CODES = {
    Language.go: "GO001",
    Language.java: "JAVA001",
    Language.javascript: "JS001",
    Language.typescript: "TS001",
    Language.terraform: "TF001",
    Language.csharp: "CS001",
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


def propose_external_format(
    sources: SourceTree, language: Language, *, isolated: bool = False
) -> list[SourceChange]:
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
    try:
        if isolated:
            temp_root = Path(tempfile.gettempdir()).resolve()
            if temp_root.is_relative_to(sources.repository or sources.root):
                raise ExternalFormatError(
                    "Isolated Biome formatting requires a temporary directory outside the project. "
                    "Set TMPDIR, TEMP, or TMP to an external directory."
                )
            workspace = tempfile.TemporaryDirectory(dir=temp_root)
        else:
            workspace = nullcontext()
        with workspace as directory:
            cwd = sources.root
            if directory is not None:
                cwd = Path(directory).resolve()
                config = cwd / "biome.json"
                config.write_text('{"root":true}\n', encoding="utf-8")
                arguments.extend(("--config-path", str(config)))
            return _format_sources(sources, language, [tool, *arguments], env, cwd)
    except OSError as exc:
        raise ExternalFormatError(f"Could not prepare {name} formatting: {exc}") from exc


def _format_sources(
    sources: SourceTree, language: Language, command: list[str], env: dict[str, str], cwd: Path
) -> list[SourceChange]:
    name = COMMANDS[language][0]
    proposals = EditProposals()
    for file in sources.files_for(language):
        before = read_snapshot(sources.root, file)
        invocation = command.copy()
        if filename_option := FILENAME_OPTIONS.get(name):
            filename = file if cwd == sources.root else Path(f"stdin{file.suffix}")
            invocation.extend((filename_option, str(cwd / filename)))
        try:
            result = run_tool(
                invocation,
                cwd=cwd,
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


def _format_finding(change: SourceChange, language: Language) -> Diagnostic:
    pairs = zip_longest(BytesIO(change.before.content), BytesIO(change.after))
    line, original = next(
        (number, original)
        for number, (original, formatted) in enumerate(pairs, 1)
        if original != formatted
    )
    if original is None:
        line = max(1, line - 1)
    formatter = COMMANDS[language][0]
    return Diagnostic(
        change.file.as_posix(),
        line,
        1,
        line,
        1,
        _FORMAT_CHECK_CODES[language],
        f"File needs {formatter} formatting. "
        f"Preview it with codalume format --language {language} --diff.",
        "warning",
    )


def check_external_format(
    sources: SourceTree, language: Language, *, isolated: bool = False
) -> list[Diagnostic]:
    proposals = propose_external_format(sources, language, isolated=isolated)
    return sorted_diagnostics(_format_finding(change, language) for change in proposals)


def check_go_format(sources: SourceTree) -> list[Diagnostic]:
    return check_external_format(sources, Language.go)
