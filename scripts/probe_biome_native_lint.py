"""Test native Biome settings in a synthetic tree without loading a plugin."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from codalume.discovery import executable
from codalume.tool_process import run_tool

_SOURCE = b"export const equivalent = (value) => value == 1;\n"
_RULE = "lint/suspicious/noDoubleEquals"


def main() -> None:
    tool = executable("biome")
    if tool is None:
        raise SystemExit("Put Biome 2.6.9 on PATH.")
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("BIOME_")}
    with TemporaryDirectory(prefix="codalume-biome-native-") as directory:
        project = Path(directory).resolve()
        version = run_tool([tool, "--version"], cwd=project, env=env)
        assert version.returncode == 0 and version.stdout.strip() == b"Version: 2.6.9"

        nested = project / "nested"
        nested.mkdir()
        (project / "biome.json").write_text(
            '{"files":{"includes":["**","!**/excluded.js"]},'
            '"linter":{"rules":{"suspicious":{"noDoubleEquals":"off"}}}}',
            encoding="utf-8",
        )
        nested_config = nested / "biome.json"
        settings = {
            "extends": "//",
            "linter": {"rules": {"suspicious": {"noDoubleEquals": "error"}}},
        }
        nested_config.write_text(json.dumps(settings), encoding="utf-8")
        paths = ("root.js", "nested/source.js", "nested/excluded.js")
        for path in paths:
            (project / path).write_bytes(_SOURCE)

        def lint(*args: str, content: bytes | None = None):
            return run_tool(
                [
                    tool,
                    "lint",
                    "--colors=off",
                    "--reporter=json",
                    "--no-errors-on-unmatched",
                    *args,
                ],
                cwd=project,
                env=env,
                content=content,
            )

        for name in paths:
            result = lint(name)
            codes = [row["category"] for row in json.loads(result.stdout)["diagnostics"]]
            expected = [_RULE] if name == "nested/source.js" else []
            assert (result.returncode, codes) == (int(bool(expected)), expected)
            print(f"{name} status {result.returncode}, diagnostics {codes}")

        snapshot = _SOURCE.replace(b"value == 1", b"value == 2")
        stdin = lint("--stdin-file-path", "nested/source.js", content=snapshot)
        assert (stdin.returncode, stdin.stdout) == (1, snapshot)
        print("Native stdin returned the supplied snapshot bytes instead of JSON.")

        # A nonexistent path demonstrates plugin resolution without loading any plugin code.
        settings["plugins"] = ["./nonexistent.grit"]
        nested_config.write_text(json.dumps(settings), encoding="utf-8")
        unresolved = lint("nested/source.js")
        assert unresolved.returncode == 1
        assert b"nonexistent.grit" in unresolved.stderr
        assert not (nested / "nonexistent.grit").exists()
        assert all((project / path).read_bytes() == _SOURCE for path in paths)
        print("The nested plugin declaration triggered resolution of the missing path.")


if __name__ == "__main__":
    main()
