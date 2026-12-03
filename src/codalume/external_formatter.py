"""Format source snapshots with local executables that read stdin."""

import os
import subprocess
from collections.abc import Generator, Iterator
from contextlib import closing, nullcontext
from io import BytesIO
from itertools import zip_longest
from pathlib import Path

from codalume.biome import BIOME_EXECUTABLE, BiomeError, isolated_biome_workspace
from codalume.diagnostics import Diagnostic, sorted_diagnostics
from codalume.discovery import Language, SourceTree, executable
from codalume.source_edit import EditProposals, SourceChange
from codalume.source_io import read_snapshot
from codalume.tool_process import ToolOutputError, run_tool

_BIOME = (BIOME_EXECUTABLE, "format", "--colors=off")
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

FILENAME_OPTIONS = {BIOME_EXECUTABLE: "--stdin-file-path", "csharpier": "--stdin-path"}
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
    sources: SourceTree,
    language: Language,
    *,
    isolated: bool = False,
    executable_path: Path | None = None,
) -> list[SourceChange]:
    return list(
        _external_format_proposals(
            sources, language, isolated=isolated, executable_path=executable_path
        )
    )


def _external_format_proposals(
    sources: SourceTree, language: Language, *, isolated: bool, executable_path: Path | None
) -> Generator[SourceChange, None, None]:
    name, *arguments = COMMANDS[language]
    files = sources.files_for(language)
    if not files:
        return
    if executable_path is not None and not executable_path.is_absolute():
        raise ExternalFormatError(f"The selected {name} executable must have an absolute path.")
    tool = str(executable_path) if executable_path is not None else executable(name)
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
        if executable_path is not None:
            # Use the same registered runtime as the managed version probe.
            env = {
                key: value
                for key, value in env.items()
                if not key.upper().startswith(("DOTNET_", "CORECLR_", "COMPLUS_", "COR_"))
            }
        env.update(DOTNET_CLI_TELEMETRY_OPTOUT="1")
    try:
        workspace = (
            isolated_biome_workspace(sources, "formatting")
            if isolated
            else nullcontext(sources.root)
        )
        with workspace as cwd:
            if isolated:
                arguments.extend(("--config-path", str(cwd / "biome.json")))
            yield from _format_sources(sources.root, files, name, [tool, *arguments], env, cwd)
    except BiomeError as exc:
        raise ExternalFormatError(str(exc)) from exc
    except OSError as exc:
        raise ExternalFormatError(f"Could not prepare {name} formatting: {exc}") from exc


def _format_sources(
    root: Path,
    files: tuple[Path, ...],
    name: str,
    command: list[str],
    env: dict[str, str],
    cwd: Path,
) -> Iterator[SourceChange]:
    proposals = EditProposals()
    for file in files:
        before = read_snapshot(root, file)
        invocation = command.copy()
        if filename_option := FILENAME_OPTIONS.get(name):
            filename = file if cwd == root else Path(f"stdin{file.suffix}")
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
            yield proposals.propose(file, before, result.stdout)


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
    sources: SourceTree,
    language: Language,
    *,
    isolated: bool = False,
    executable_path: Path | None = None,
) -> list[Diagnostic]:
    with closing(
        _external_format_proposals(
            sources, language, isolated=isolated, executable_path=executable_path
        )
    ) as changes:
        return sorted_diagnostics(_format_finding(change, language) for change in changes)


def check_go_format(sources: SourceTree) -> list[Diagnostic]:
    return check_external_format(sources, Language.go)
