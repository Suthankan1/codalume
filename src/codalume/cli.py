import json
from dataclasses import asdict
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from codalume import __version__
from codalume.discovery import DiscoveryError, SourceTree, discover
from codalume.ruff_adapter import RuffError, lint
from codalume.source_io import SourceError

app = typer.Typer(
    name="codalume",
    help="Local-first, repository-aware code readability and consistency checks.",
    add_completion=False,
    no_args_is_help=True,
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"codalume {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_version_callback,
            is_eager=True,
            help="Show the installed version and exit.",
        ),
    ] = False,
) -> None:
    """Codalume: illuminate your code."""


def _display(value: str) -> str:
    return value if value.isprintable() else json.dumps(value, ensure_ascii=True)


def _sources(path: Path) -> SourceTree:
    try:
        return discover(path)
    except DiscoveryError as exc:
        typer.echo(f"codalume: {exc}", err=True)
        raise typer.Exit(2) from exc


@app.command()
def scan(
    path: Annotated[Path, typer.Argument(help="Directory to scan.")] = Path("."),
) -> None:
    """List supported source files under the selected directory."""
    for file in _sources(path).python_files:
        typer.echo(f"python\t{_display(file.as_posix())}")


class ReportFormat(StrEnum):
    text = "text"
    json = "json"


@app.command()
def check(
    path: Annotated[Path, typer.Argument(help="Directory to check.")] = Path("."),
    output: Annotated[
        ReportFormat, typer.Option("--format", help="Diagnostic output format.")
    ] = ReportFormat.text,
) -> None:
    """Lint discovered Python files with Ruff."""
    try:
        findings = lint(_sources(path))
    except (RuffError, SourceError) as exc:
        typer.echo(f"codalume: {exc}", err=True)
        raise typer.Exit(2) from exc

    if output == ReportFormat.json:
        typer.echo(json.dumps({"schema_version": 1, "diagnostics": [asdict(d) for d in findings]}))
    else:
        for finding in findings:
            location = f"{_display(finding.path)}:{finding.line}:{finding.column}"
            typer.echo(f"{location} {_display(finding.code)} {_display(finding.message)}")
        if not findings:
            typer.echo("No lint findings.")
    if findings:
        raise typer.Exit(1)
