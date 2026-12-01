from importlib.metadata import metadata, version

from typer.testing import CliRunner

import codalume
from codalume.cli import app

runner = CliRunner()


def test_package_can_be_imported() -> None:
    assert codalume.__name__ == "codalume"
    assert codalume.__file__ is not None


def test_distribution_metadata_is_declared() -> None:
    assert metadata("codalume-cli")["Name"] == "codalume-cli"
    assert version("codalume-cli") == codalume.__version__


def test_cli_help_displays_project_description() -> None:
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "code readability and consistency" in result.stdout


def test_cli_version_displays_installed_version() -> None:
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0
    assert f"codalume {codalume.__version__}" in result.stdout
