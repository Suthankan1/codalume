from typing import Annotated

import typer

from codalume import __version__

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
