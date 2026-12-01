from importlib.metadata import metadata, version

import codalume


def test_package_can_be_imported() -> None:
    assert codalume.__name__ == "codalume"
    assert codalume.__file__ is not None


def test_distribution_metadata_is_declared() -> None:
    assert metadata("codalume-cli")["Name"] == "codalume-cli"
    assert version("codalume-cli") == "0.1.0"
