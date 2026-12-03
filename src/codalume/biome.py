"""Run isolated Biome lint and share its scratch workspace with formatting."""

import json
import os
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from codalume.coordinates import decode_snapshot, utf16_diagnostics
from codalume.diagnostics import Diagnostic, sorted_diagnostics
from codalume.discovery import Language, SourceTree, executable
from codalume.source_io import MAX_SOURCE_BYTES, read_source
from codalume.tool_process import ToolOutputError, run_tool

BIOME_EXECUTABLE = "biome"
_LINT_VERSION = "2.6.9"
_MINIMAL_CONFIG = '{"root":true}\n'


class BiomeError(Exception):
    """Biome setup or lint execution failed."""


@contextmanager
def isolated_biome_workspace(
    sources: SourceTree, action: str, *, config: str = _MINIMAL_CONFIG
) -> Iterator[Path]:
    """Create a minimal Biome configuration outside the selected project."""
    temp_root = Path(tempfile.gettempdir()).resolve()
    if temp_root.is_relative_to(sources.repository or sources.root):
        raise BiomeError(
            f"Isolated Biome {action} requires a temporary directory outside the project. "
            "Set TMPDIR, TEMP, or TMP to an external directory."
        )
    with tempfile.TemporaryDirectory(dir=temp_root) as directory:
        cwd = Path(directory).resolve()
        (cwd / "biome.json").write_text(config, encoding="utf-8")
        yield cwd


def _run(
    command: list[str], cwd: Path, env: dict[str, str], file: Path | None = None
) -> subprocess.CompletedProcess[bytes]:
    location = f" on {file.as_posix()!r}" if file is not None else ""
    try:
        return run_tool(command, cwd=cwd, env=env)
    except subprocess.TimeoutExpired as exc:
        raise BiomeError(f"Biome timed out{location}.") from exc
    except (ToolOutputError, OSError, ValueError) as exc:
        raise BiomeError(f"Biome failed{location}: {exc}") from exc


def _position(position: dict[str, object]) -> tuple[int, int]:
    line, column = position["line"], position["column"]
    if type(line) is not int or type(column) is not int or min(line, column) < 1:
        raise ValueError("invalid position")
    return line, column


def _diagnostics(
    result: subprocess.CompletedProcess[bytes], file: Path, staged: Path
) -> Iterator[Diagnostic]:
    try:
        report = json.loads(result.stdout)
        summary, items = report["summary"], report["diagnostics"]
        counts = tuple(summary[key] for key in ("errors", "warnings", "infos"))
        if any(type(count) is not int or count < 0 for count in counts):
            raise ValueError("invalid diagnostic counts")
        if (
            not isinstance(items, list)
            or len(items) != sum(counts)
            or result.returncode != int(counts[0] > 0)
            or summary["diagnosticsNotPrinted"] != 0
            or summary["skipped"] != 0
            or summary["changed"] != 0
            or summary["unchanged"] != 1
        ):
            raise ValueError("incomplete diagnostics or unexpected exit status")
        observed = {"error": 0, "warning": 0, "info": 0}
        for item in items:
            location = item["location"]
            if Path(location["path"]) not in (Path(staged.name), staged):
                raise ValueError("unexpected diagnostic file")
            start = _position(location["start"])
            end = _position(location["end"])
            category, message, severity = item["category"], item["message"], item["severity"]
            if not isinstance(category, str) or not isinstance(message, str) or not message:
                raise ValueError("invalid diagnostic fields")
            if category == "parse":
                code = "BIOME000"
            elif category.startswith("lint/") and len(category) > len("lint/"):
                code = category
            else:
                raise ValueError("unexpected diagnostic category")
            if end < start or severity not in observed:
                raise ValueError("invalid diagnostic location or severity")
            observed[severity] += 1
            yield Diagnostic(file.as_posix(), *start, *end, code, message, severity)
        if tuple(observed.values()) != counts:
            raise ValueError("inconsistent diagnostic severities")
    except (KeyError, RecursionError, TypeError, ValueError) as exc:
        raise BiomeError(
            f"Biome returned invalid lint diagnostics for {file.as_posix()!r}."
        ) from exc


def lint_biome(
    sources: SourceTree,
    language: Language,
    *,
    max_complexity: int | None = None,
    utf16: bool = False,
    executable_path: Path | None = None,
) -> list[Diagnostic]:
    """Lint bounded snapshots with defaults or only the opt-in complexity rule."""
    files = sources.files_for(language)
    if not files:
        return []
    if executable_path is not None and not executable_path.is_absolute():
        raise BiomeError("The selected Biome executable must have an absolute path.")
    tool = str(executable_path) if executable_path is not None else executable(BIOME_EXECUTABLE)
    if tool is None:
        raise BiomeError(f"Biome {_LINT_VERSION} is required. Put its executable on PATH.")
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("BIOME_")}
    config = _MINIMAL_CONFIG
    if max_complexity is not None:
        rule = {"level": "error", "options": {"maxAllowedComplexity": max_complexity}}
        rules = {"recommended": False, "complexity": {"noExcessiveCognitiveComplexity": rule}}
        config = json.dumps({"root": True, "linter": {"rules": rules}})
    try:
        with isolated_biome_workspace(sources, "lint", config=config) as cwd:
            version = _run([tool, "--version"], cwd, env)
            if version.returncode or version.stdout.strip() != f"Version: {_LINT_VERSION}".encode():
                raise BiomeError(f"Biome lint requires version {_LINT_VERSION}.")
            command = [
                tool,
                "lint",
                "--colors=off",
                "--reporter=json",
                f"--files-max-size={MAX_SOURCE_BYTES}",
                "--config-path",
                str(cwd / "biome.json"),
            ]

            def findings() -> Iterator[Diagnostic]:
                for file in files:
                    staged = cwd / f"snapshot{file.suffix}"
                    content = read_source(sources.root, file)
                    staged.write_bytes(content)
                    if not utf16:
                        del content
                    result = _run([*command, staged.name], cwd, env, file)
                    staged.unlink()
                    diagnostics = _diagnostics(result, file, staged)
                    if utf16:
                        yield from utf16_diagnostics(
                            diagnostics,
                            decode_snapshot(content, file),
                            include_bom=True,
                            universal_newlines=True,
                        )
                    else:
                        yield from diagnostics

            return sorted_diagnostics(findings())
    except OSError as exc:
        raise BiomeError(f"Could not prepare Biome linting: {exc}") from exc
