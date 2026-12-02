import json
from pathlib import Path
from typing import Annotated

import typer

from codalume import __version__
from codalume.discovery import DiscoveryError, discover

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


@app.command()
def scan(
    path: Annotated[Path, typer.Argument(help="Directory to scan.")] = Path("."),
) -> None:
    """List supported source files under the selected directory."""
    try:
        sources = discover(path)
    except DiscoveryError as exc:
        typer.echo(f"codalume: {exc}", err=True)
        raise typer.Exit(2) from exc
    for file in sources.python_files:
        name = file.as_posix()
        shown = name if name.isprintable() else json.dumps(name, ensure_ascii=True)
        typer.echo(f"python\t{shown}")
