"""Determine scan scope and enumerate supported local source files."""

import os
import shutil
import stat
import subprocess
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from codalume.tool_process import ToolOutputError, run_tool

_MAX_SOURCE_FILES = 100_000
_MAX_WALK_ENTRIES = 1_000_000

SKIP_DIRECTORIES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        ".tox",
        ".terraform",
        ".nox",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "__pycache__",
        "build",
        "dist",
        "node_modules",
        "site-packages",
        "target",
        "vendor",
        "venv",
    }
)


GIT_EXECUTABLE = "git"


class Language(StrEnum):
    python = "python"
    go = "go"
    java = "java"
    javascript = "javascript"
    typescript = "typescript"
    terraform = "terraform"
    csharp = "csharp"


_FILE_LANGUAGES = {
    ".py": Language.python,
    ".pyi": Language.python,
    ".go": Language.go,
    ".java": Language.java,
    ".js": Language.javascript,
    ".jsx": Language.javascript,
    ".cjs": Language.javascript,
    ".mjs": Language.javascript,
    ".ts": Language.typescript,
    ".tsx": Language.typescript,
    ".cts": Language.typescript,
    ".mts": Language.typescript,
    ".tf": Language.terraform,
    ".tfvars": Language.terraform,
    ".cs": Language.csharp,
    ".csx": Language.csharp,
}


def language_of(file: Path) -> Language | None:
    return _FILE_LANGUAGES.get(file.suffix)


class DiscoveryError(Exception):
    """The requested directory could not be scanned."""


@dataclass(frozen=True)
class SourceTree:
    root: Path
    repository: Path | None
    files: tuple[Path, ...]

    def files_for(self, language: Language) -> tuple[Path, ...]:
        return tuple(file for file in self.files if language_of(file) == language)

    @property
    def python_files(self) -> tuple[Path, ...]:
        return self.files_for(Language.python)


def is_link(info: os.stat_result) -> bool:
    """Identify symbolic links and Windows reparse points."""
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def executable(name: str) -> str | None:
    """Look up a tool using absolute PATH entries only."""
    filename = f"{name}.exe" if os.name == "nt" else name
    for entry in os.get_exec_path():
        if os.path.isabs(entry):
            found = shutil.which(os.path.join(entry, filename))
            if found:
                return found
    return None


def discover(path: Path, *, trusted_tools: bool = False) -> SourceTree:
    """Scan the selected directory and return sorted paths relative to it."""
    try:
        info = path.lstat()
        if is_link(info) or not stat.S_ISDIR(info.st_mode):
            raise DiscoveryError(f"Expected a directory, got {str(path)!r}.")
        root = path.resolve(strict=True)
        candidates: Iterable[Path]
        marker = next((p for p in (root, *root.parents) if _git_marker(p)), None)
        if marker is None:
            candidates = _walk(root)
            repository = None
        else:
            if is_link((marker / ".git").lstat()):
                raise DiscoveryError("A linked .git marker is unsupported.")
            if trusted_tools:
                from codalume.managed_resolution import trusted_git

                git = trusted_git(marker)
            else:
                git = executable(GIT_EXECUTABLE)
            if git is None:
                raise DiscoveryError("Git is required to scan a Git working tree.")
            top = _git(git, root, "rev-parse", "--show-toplevel").removesuffix(b"\n")
            if os.name == "nt":
                top = top.removesuffix(b"\r")
            repository = Path(os.fsdecode(top)).resolve(strict=True)
            if repository != marker or not root.is_relative_to(repository):
                raise DiscoveryError("Git reported an unexpected working-tree root.")
            listing = _git(
                git, root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--"
            )
            candidates = {Path(os.fsdecode(name)) for name in listing.split(b"\0") if name}
        return SourceTree(root, repository, _select_files(root, candidates))
    except (OSError, ValueError) as exc:
        raise DiscoveryError(f"Could not scan {str(path)!r}: {exc}") from exc


def _git_marker(directory: Path) -> bool:
    try:
        (directory / ".git").lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    return True


def _git(git: str, root: Path, *arguments: str) -> bytes:
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1")
    try:
        result = run_tool(
            [git, "--no-pager", "-c", "core.fsmonitor=false", *arguments],
            cwd=root,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise DiscoveryError("Git timed out while discovering source files.") from exc
    except ToolOutputError as exc:
        raise DiscoveryError(f"Git could not list the working tree: {exc}") from exc
    if result.returncode or result.stderr:
        detail = os.fsdecode(result.stderr).strip()
        raise DiscoveryError(f"Git could not list the working tree: {detail!r}")
    return result.stdout


def _walk(root: Path) -> Iterator[Path]:
    pending = [root]
    visited = 0
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                visited += 1
                if visited > _MAX_WALK_ENTRIES:
                    raise DiscoveryError(
                        f"Scan exceeds {_MAX_WALK_ENTRIES:,} directory entries. "
                        "Select a smaller directory."
                    )
                try:
                    info = entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue
                if is_link(info):
                    continue
                path = Path(entry.path)
                if stat.S_ISDIR(info.st_mode):
                    if entry.name not in SKIP_DIRECTORIES and not _git_marker(path):
                        pending.append(path)
                elif stat.S_ISREG(info.st_mode) and language_of(path) is not None:
                    yield path.relative_to(root)


def _select_files(root: Path, candidates: Iterable[Path]) -> tuple[Path, ...]:
    files = []
    for relative in candidates:
        if _is_source_file(root, relative):
            if len(files) == _MAX_SOURCE_FILES:
                raise DiscoveryError(
                    f"Scan exceeds {_MAX_SOURCE_FILES:,} source files. Select a smaller directory."
                )
            files.append(relative)
    files.sort(key=Path.as_posix)
    return tuple(files)


def _is_source_file(root: Path, relative: Path) -> bool:
    language = language_of(relative)
    if relative.anchor or ".." in relative.parts or language is None:
        return False
    parent = root
    try:
        for part in relative.parts[:-1]:
            if language == Language.csharp and part in {"bin", "obj"}:
                return False
            parent /= part
            info = parent.lstat()
            if part in SKIP_DIRECTORIES or is_link(info) or not stat.S_ISDIR(info.st_mode):
                return False
            if _git_marker(parent):
                return False
        info = (root / relative).lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    return stat.S_ISREG(info.st_mode) and not is_link(info)
