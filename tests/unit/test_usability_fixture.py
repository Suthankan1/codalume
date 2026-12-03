import ast
import runpy
from pathlib import Path

import pytest


def test_study_fixture_is_synthetic_and_will_not_replace_existing_files(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    create = runpy.run_path(str(root / "scripts/create_usability_fixture.py"))["create_fixture"]

    primary = tmp_path / "primary"
    create(primary)
    source = primary / "inventory sample.py"
    initial = source.read_bytes()
    ast.parse(initial)
    assert {path.name for path in primary.iterdir()} == {"inventory sample.py", "README.md"}
    with pytest.raises(FileExistsError):
        create(primary, include_partial=True)
    assert source.read_bytes() == initial and not (primary / "fixture.tf").exists()

    partial = tmp_path / "partial"
    create(partial, include_partial=True)
    assert (partial / "fixture.tf").is_file()
