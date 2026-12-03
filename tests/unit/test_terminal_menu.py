import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from codalume import cli

runner = CliRunner()


def test_bare_noninteractive_command_keeps_help_and_status(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "interactive_terminal", lambda: False)
    bare = runner.invoke(cli.app, [])
    help_result = runner.invoke(cli.app, ["--help"])
    assert bare.exit_code == 2 and bare.stderr == ""
    assert bare.stdout.rstrip("\n") == help_result.stdout.rstrip("\n")
    assert "Choose a number" not in bare.stdout


def test_numbered_actions_reuse_existing_services(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "interactive_terminal", lambda: True)
    analyze, setup, status = Mock(), Mock(), Mock()
    format_preview, fixes = Mock(), Mock()
    for name, command in {
        "analyze_project": analyze,
        "setup": setup,
        "status": status,
        "format_sources": format_preview,
        "fix": fixes,
    }.items():
        monkeypatch.setattr(cli, name, command)
    entered = runner.invoke(cli.app, [], input="9\n1\n2\n3\n1\n2\n0\n4\nq\n", env={"NO_COLOR": "1"})
    assert entered.exit_code == 0, entered.output
    assert "Choose one of the listed numbers" in entered.stdout
    assert "Review Python changes" in entered.stdout and "0. Back" in entered.stdout
    analyze.assert_called_once_with()
    setup.assert_called_once_with()
    status.assert_called_once_with()
    format_preview.assert_called_once_with(diff=True, isolated=True, managed=True)
    fixes.assert_called_once_with(diff=True, isolated=True, managed=True)


def test_interactive_eof_cancels_without_invoking_a_service(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli, "interactive_terminal", lambda: True)
    action = Mock(side_effect=AssertionError("unexpected action"))
    monkeypatch.setattr(cli, "analyze_project", action)
    result = runner.invoke(cli.app, [], input="")
    assert result.exit_code == 0
    assert "Cancelled." in result.stdout
    action.assert_not_called()


@pytest.mark.skipif(os.name == "nt", reason="POSIX pseudo-terminal")
def test_bare_command_and_back_navigation_on_real_terminal(tmp_path: Path) -> None:
    import errno
    import pty
    import select
    import time

    master, slave = pty.openpty()
    command = [sys.executable, "-c", "from codalume.cli import app; app()"]
    process = subprocess.Popen(
        command,
        cwd=tmp_path,
        stdin=slave,
        stdout=slave,
        stderr=slave,
        env={**os.environ, "NO_COLOR": "1", "TERM": "dumb"},
    )
    os.close(slave)
    output = bytearray()
    try:
        os.write(master, b"3\n0\n0\n")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            readable, _, _ = select.select([master], [], [], 0.1)
            if not readable:
                continue
            try:
                chunk = os.read(master, 4096)
            except OSError as error:
                if error.errno == errno.EIO:
                    break
                raise
            if not chunk:
                break
            output.extend(chunk)
        assert process.wait(timeout=2) == 0
    finally:
        os.close(master)
        if process.poll() is None:
            process.kill()
            process.wait(timeout=2)
    assert output.count(b"Choose a number") == 3
    assert b"Review Python changes" in output
    assert b"0. Back" in output and b"0. Exit" in output
    assert b"\x1b[" not in output
