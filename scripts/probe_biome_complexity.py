"""Check the installed Biome complexity rule on controlled JS-family snapshots."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from codalume.discovery import executable
from codalume.tool_process import run_tool

_RULE = "noExcessiveCognitiveComplexity"
_PREFIX = 'const emoji = "🚀";\tfunction détour'


def main() -> None:
    tool = executable("biome")
    if tool is None:
        raise SystemExit("Put Biome 2.6.9 on PATH.")
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("BIOME_")}
    with TemporaryDirectory(prefix="codalume-biome-complexity-") as directory:
        root = Path(directory).resolve()
        version = run_tool([tool, "--version"], cwd=root, env=env)
        assert version.returncode == 0 and version.stdout.strip() == b"Version: 2.6.9"
        config = root / "biome.json"

        def lint(file: Path, limit: int):
            settings = {
                "root": True,
                "linter": {
                    "rules": {
                        "recommended": False,
                        "complexity": {
                            _RULE: {"level": "error", "options": {"maxAllowedComplexity": limit}}
                        },
                    },
                },
            }
            config.write_text(json.dumps(settings), encoding="utf-8")
            result = run_tool(
                [
                    tool,
                    "lint",
                    "--colors=off",
                    "--reporter=json",
                    "--config-path",
                    str(config),
                    file.name,
                ],
                cwd=root,
                env=env,
            )
            if not result.stdout:
                raise RuntimeError(result.stderr.decode("utf-8", errors="replace"))
            return result.returncode, json.loads(result.stdout)

        for extension in (".js", ".jsx", ".ts", ".tsx"):
            parameter = "value: number" if extension in {".ts", ".tsx"} else "value"
            return_value = "<span />" if extension in {".jsx", ".tsx"} else "value"
            source = (
                f"{_PREFIX}({parameter}) {{\n"
                "  if (value) {\n"
                f"    if (value > 1) return {return_value};\n"
                "  }\n"
                "}\n"
            )
            file = root / f"snapshot{extension}"
            file.write_text(source, encoding="utf-8")
            status, report = lint(file, 2)
            assert status == 1 and report["summary"]["diagnosticsNotPrinted"] == 0
            [finding] = report["diagnostics"]
            assert finding["category"] == f"lint/complexity/{_RULE}"
            assert finding["severity"] == "error"
            assert finding["location"] == {
                "path": file.name,
                "start": {"line": 1, "column": 29},
                "end": {"line": 1, "column": 35},
            }
            assert finding["message"] == "Excessive complexity of 3 detected (max: 2)."

            status, clean = lint(file, 3)
            assert status == 0 and clean["diagnostics"] == []
            assert file.read_bytes() == source.encode()
            print(extension, finding["location"], finding["message"])


if __name__ == "__main__":
    main()
