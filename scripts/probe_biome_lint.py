"""Probe Biome 2.6.9 lint reporting with disposable source snapshots."""

import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from codalume.discovery import executable
from codalume.tool_process import run_tool

VERSION = b"Version: 2.6.9"
BAD_JS = "export const café = (value) => value == 1;\n".encode()
GOOD_JS = BAD_JS.replace(b"==", b"===")
BAD_TS = BAD_JS.replace(b"(value)", b"(value: number)")
BAD_TSX = b"export const view = (value: number) => <span>{value == 1}</span>;\n"


def main() -> None:
    tool = executable("biome")
    if tool is None:
        raise SystemExit("Put Biome 2.6.9 on PATH.")
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("BIOME_")}
    with TemporaryDirectory(prefix="codalume-biome-lint-") as directory:
        root = Path(directory).resolve()
        version = run_tool([tool, "--version"], cwd=root, env=env)
        if version.returncode != 0 or version.stdout.strip() != VERSION:
            raise SystemExit("This probe requires Biome 2.6.9.")
        project = root / "project"
        project.mkdir()
        config = project / "biome.json"
        config.write_text(
            '{"files":{"includes":["**","!ignored.js"]},'
            '"linter":{"rules":{"suspicious":{"noDoubleEquals":"off"}}}}',
            encoding="utf-8",
        )
        original = project / "original.js"
        ignored = project / "ignored.js"
        original.write_bytes(GOOD_JS)
        ignored.write_bytes(BAD_JS)
        report_file = root / "report.json"

        def lint(
            cwd: Path, *args: str, content: bytes | None = None
        ) -> subprocess.CompletedProcess[bytes]:
            return run_tool(
                [
                    tool,
                    "lint",
                    "--colors=off",
                    "--reporter=json",
                    "--config-path",
                    str(cwd / "biome.json"),
                    *args,
                ],
                cwd=cwd,
                env=env,
                content=content,
            )

        for content in (GOOD_JS, BAD_JS):
            result = lint(project, "--stdin-file-path", original.name, content=content)
            assert result.returncode == 1 and result.stdout == content
            assert b"The contents aren't fixed" in result.stderr
        result = lint(
            project,
            "--stdin-file-path",
            original.name,
            "--reporter-file",
            str(report_file),
            content=BAD_JS,
        )
        assert result.returncode == 1 and not report_file.exists()
        excluded = lint(project, "--stdin-file-path", ignored.name, content=BAD_JS)
        assert (excluded.returncode, excluded.stdout) == (0, BAD_JS)
        original.write_bytes(BAD_JS)
        native = lint(project, original.name)
        assert native.returncode == 0 and json.loads(native.stdout)["diagnostics"] == []
        print("Native lint uses disk settings, and stdin echoes bytes without JSON.")

        scratch = root / "scratch"
        scratch.mkdir()
        (scratch / "biome.json").write_bytes(b'{"root":true}\n')
        for extension, content in ((".js", BAD_JS), (".ts", BAD_TS), (".tsx", BAD_TSX)):
            column = content.decode("utf-8").index("==") + 1
            snapshot = scratch / f"snapshot{extension}"
            snapshot.write_bytes(content)
            staged = lint(scratch, snapshot.name)
            assert staged.returncode == 1
            findings = json.loads(staged.stdout)
            assert findings["summary"]["diagnosticsNotPrinted"] == 0
            [finding] = findings["diagnostics"]
            assert finding["category"] == "lint/suspicious/noDoubleEquals"
            assert finding["severity"] == "error"
            assert finding["location"] == {
                "path": snapshot.name,
                "start": {"line": 1, "column": column},
                "end": {"line": 1, "column": column + 2},
            }
            assert snapshot.read_bytes() == content
            snapshot.unlink()
            print(f"Staged {extension} reported a finding at line 1, column {column}.")

        snapshot = scratch / "snapshot.js"
        snapshot.write_bytes(b"let local = 1;\n")
        warning = lint(scratch, "--max-diagnostics=1", snapshot.name)
        assert warning.returncode == 0
        warning_report = json.loads(warning.stdout)
        assert [d["severity"] for d in warning_report["diagnostics"]] == ["warning"] * 2
        assert warning_report["summary"]["diagnosticsNotPrinted"] == 0
        print("JSON returned status 0 with both warnings despite the display cap.")
        snapshot.write_bytes(b"//" + b"x" * (1024 * 1024) + b"\nexport const value = 1;\n")
        large = lint(scratch, "--files-max-size=8388608", snapshot.name)
        assert large.returncode == 0
        assert json.loads(large.stdout)["diagnostics"] == []
        print("The file-size override accepted a clean snapshot above Biome's default 1 MiB limit.")
        (scratch / "biome.json").write_bytes(b"{invalid")
        failure = lint(scratch, snapshot.name)
        assert failure.returncode == 1 and failure.stdout == b"" and failure.stderr
        print("An invalid configuration returned status 1 with empty JSON stdout.")
        assert set(project.iterdir()) == {config, original, ignored}
        assert set(scratch.iterdir()) == {snapshot, scratch / "biome.json"}
        assert original.read_bytes() == ignored.read_bytes() == BAD_JS


if __name__ == "__main__":
    main()
