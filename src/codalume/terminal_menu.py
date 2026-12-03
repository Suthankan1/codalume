"""Plain keyboard-driven navigation for an interactive terminal."""

from collections.abc import Callable

import typer


def interactive_terminal() -> bool:
    """Require a terminal on both streams before accepting keyboard input."""
    return typer.get_text_stream("stdin").isatty() and typer.get_text_stream("stdout").isatty()


def choose_actions(
    title: str, actions: tuple[tuple[str, Callable[[], None]], ...], *, back: str
) -> None:
    """Dispatch numbered actions until the user goes back, exits or cancels."""
    while True:
        typer.echo(title)
        for index, (label, _) in enumerate(actions, start=1):
            typer.echo(f"  {index}. {label}")
        typer.echo(f"  0. {back}")
        try:
            choice = typer.prompt("Choose a number", default="0", show_default=False).strip()
        except (KeyboardInterrupt, typer.Abort):
            typer.echo("Cancelled.")
            return
        if choice in {"0", "q", "quit", "back"}:
            return
        if choice not in {str(index) for index in range(1, len(actions) + 1)}:
            typer.echo("Choose one of the listed numbers.")
            continue
        _, action = actions[int(choice) - 1]
        try:
            action()
        except typer.Exit:
            # Operational exit statuses already have a user-facing report.
            pass
        except (KeyboardInterrupt, typer.Abort):
            typer.echo("Cancelled.")
            return
