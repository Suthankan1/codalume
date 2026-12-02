import os
import subprocess
import sys
from pathlib import Path

import pytest

from codalume import tool_process
from codalume.tool_process import ToolOutputError, run_tool


def test_run_tool_captures_input_output_and_status(tmp_path: Path) -> None:
    command = [
        sys.executable,
        "-c",
        "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read()); "
        "sys.stderr.buffer.write(b'details'); sys.exit(3)",
    ]

    result = run_tool(command, cwd=tmp_path, env=dict(os.environ), content=b"raw\x00bytes")

    assert (result.returncode, result.stdout, result.stderr) == (3, b"raw\x00bytes", b"details")


@pytest.mark.parametrize("name", ["stdout", "stderr"])
def test_run_tool_rejects_output_past_the_limit(tmp_path: Path, monkeypatch, name: str) -> None:
    monkeypatch.setattr(tool_process, f"_{name.upper()}_LIMIT", 64)
    command = [sys.executable, "-c", f"import sys; sys.{name}.buffer.write(b'a' * 80)"]

    with pytest.raises(ToolOutputError, match=rf"{name} exceeded 64 bytes"):
        run_tool(command, cwd=tmp_path, env=dict(os.environ))


def test_run_tool_enforces_its_deadline(tmp_path: Path) -> None:
    command = [sys.executable, "-c", "from time import sleep; sleep(10)"]

    with pytest.raises(subprocess.TimeoutExpired):
        run_tool(command, cwd=tmp_path, env=dict(os.environ), timeout=0.1)


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX process groups")
def test_tool_and_helper_share_a_group_separate_from_codalume(tmp_path: Path) -> None:
    command = [
        sys.executable,
        "-c",
        "import os, subprocess, sys; print(os.getpid(), flush=True); "
        "subprocess.run([sys.executable, '-c', 'import os; print(os.getpgrp())'], check=True)",
    ]
    result = run_tool(command, cwd=tmp_path, env=dict(os.environ))
    assert result.returncode == 0, result.stderr
    leader, helper_group = map(int, result.stdout.splitlines())
    assert helper_group == leader
    assert helper_group != os.getpgrp()


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX process groups")
@pytest.mark.parametrize("failure", ["timeout", "stdout"])
def test_interrupted_tool_group_is_signalled_and_leader_reaped(tmp_path, monkeypatch, failure):
    import signal

    signals = []
    killpg = os.killpg

    def record_signal(group, sig):
        signals.append((group, sig))
        killpg(group, sig)

    monkeypatch.setattr(os, "killpg", record_signal)
    monkeypatch.setattr(tool_process, "_STDOUT_LIMIT", 1)
    program = "import time; time.sleep(30)"
    timeout = 0.1
    expected = subprocess.TimeoutExpired
    if failure == "stdout":
        program = "print('ok', flush=True); " + program
        timeout = 10
        expected = ToolOutputError
    with pytest.raises(expected):
        run_tool(
            [sys.executable, "-c", program], cwd=tmp_path, env=dict(os.environ), timeout=timeout
        )

    [(leader, sent)] = signals
    assert sent == signal.SIGKILL
    with pytest.raises(ChildProcessError):
        os.waitpid(leader, os.WNOHANG)


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX process groups")
def test_denied_group_signal_preserves_output_error_and_reaps_child(tmp_path, monkeypatch):
    groups = []

    def deny_group_signal(group, _signal):
        groups.append(group)
        raise PermissionError("process group signal denied")

    monkeypatch.setattr(os, "killpg", deny_group_signal)
    monkeypatch.setattr(tool_process, "_STDOUT_LIMIT", 1)
    command = [sys.executable, "-c", "import time; print('ok', flush=True); time.sleep(30)"]

    with pytest.raises(ToolOutputError, match="stdout exceeded 1 bytes"):
        run_tool(command, cwd=tmp_path, env=dict(os.environ), timeout=5)

    [leader] = groups
    with pytest.raises(ChildProcessError):
        os.waitpid(leader, os.WNOHANG)
