from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume.cli import app
from codalume.discovery import executable
from codalume.source_edit import supports_write

runner = CliRunner()
requires_biome = pytest.mark.skipif(executable("biome") is None, reason="Biome is unavailable")


def test_scan_detects_javascript_and_typescript_extensions(tmp_path: Path) -> None:
    for name in ("a.cjs", "b.jsx", "c.mjs", "d.tsx", "e.cts", "f.mts", "g.json"):
        (tmp_path / name).touch()
    result = runner.invoke(app, ["scan", str(tmp_path)])
    assert result.exit_code == 0
    assert result.stdout.splitlines() == [
        "javascript\ta.cjs",
        "javascript\tb.jsx",
        "javascript\tc.mjs",
        "typescript\td.tsx",
        "typescript\te.cts",
        "typescript\tf.mts",
    ]


@requires_biome
def test_biome_honors_configuration_and_excludes_without_writing(
    tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / "biome.json").write_text(
        '{"files":{"includes":["**","!ignored.js"]},'
        '"javascript":{"formatter":{"quoteStyle":"single"}}}',
        encoding="utf-8",
    )
    source = tmp_path / "app.js"
    original = b'const item={key:"value"}\n'
    source.write_bytes(original)
    excluded = tmp_path / "ignored.js"
    excluded.write_bytes(original)
    typed = tmp_path / "typed.ts"
    typed.write_bytes(b'const name:string="value"\n')
    log = tmp_path / "environment.log"
    monkeypatch.setenv("BIOME_LOG_FILE", str(log))
    monkeypatch.setenv("BIOME_CONFIG_PATH", str(tmp_path / "missing.json"))

    result = runner.invoke(app, ["format", str(tmp_path), "--language=javascript", "--diff"])
    assert result.exit_code == 1
    assert "+++ b/app.js" in result.stdout
    assert "+const item = { key: 'value' };" in result.stdout
    assert "ignored.js" not in result.stdout
    assert "typed.ts" not in result.stdout
    assert source.read_bytes() == excluded.read_bytes() == original
    assert not log.exists()


@requires_biome
@pytest.mark.skipif(not supports_write(), reason="write requires openat support")
def test_typescript_write_applies_only_to_included_typescript(tmp_path: Path) -> None:
    (tmp_path / "biome.json").write_text(
        '{"files":{"includes":["**","!ignored.ts"]}}', encoding="utf-8"
    )
    original = b"const count:number=2\n"
    source = tmp_path / "app.ts"
    ignored = tmp_path / "ignored.ts"
    source.write_bytes(original)
    ignored.write_bytes(original)
    js = tmp_path / "keep.js"
    js.write_bytes(b"const count=2\n")

    result = runner.invoke(app, ["format", str(tmp_path), "--language=typescript", "--write"])
    assert result.exit_code == 0
    assert result.stdout == "Updated 1 file.\n"
    assert source.read_bytes() == b"const count: number = 2;\n"
    assert ignored.read_bytes() == original
    assert js.read_bytes() == b"const count=2\n"


@requires_biome
def test_biome_errors_report_the_selected_file(tmp_path: Path) -> None:
    (tmp_path / "broken.ts").write_bytes(b"const = ;\n")
    result = runner.invoke(app, ["format", str(tmp_path), "--language=typescript", "--diff"])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "biome failed on 'broken.ts'" in result.stderr
