from pathlib import Path

import pytest

from codalume.discovery import Language, SourceTree
from codalume.policy import CheckMode, PlannedCheck, PolicyError, load_policy

_POLICY = ".codalume.toml"
_FIXTURES = Path(__file__).resolve().parents[2] / "docs" / "examples"
_GO_PLAN = b'version = 1\n[[checks]]\nlanguage = "go"\n'


@pytest.mark.parametrize(
    ("fixture", "expected"),
    [
        (
            "policy-v1-mixed.toml",
            (
                PlannedCheck(Language.python, CheckMode.isolated),
                PlannedCheck(Language.go, CheckMode.native),
                PlannedCheck(Language.javascript, CheckMode.isolated_lint),
            ),
        ),
        (
            "policy-v1-native.toml",
            (
                PlannedCheck(Language.python, CheckMode.native),
                PlannedCheck(Language.typescript, CheckMode.isolated),
                PlannedCheck(Language.typescript, CheckMode.isolated_lint),
            ),
        ),
    ],
)
def test_loads_policy_fixture_in_declaration_order(
    tmp_path: Path, fixture: str, expected: tuple[PlannedCheck, ...]
) -> None:
    root = tmp_path.resolve()
    (root / _POLICY).write_bytes((_FIXTURES / fixture).read_bytes())
    assert load_policy(SourceTree(root, None, ())) == expected


def test_nested_scope_uses_one_repository_policy(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    nested = root / "nested"
    nested.mkdir()
    (root / _POLICY).write_bytes(_GO_PLAN)
    (nested / _POLICY).write_bytes(b"invalid")

    assert load_policy(SourceTree(nested, root, ())) == (
        PlannedCheck(Language.go, CheckMode.native),
    )
    with pytest.raises(PolicyError, match="Invalid TOML"):
        load_policy(SourceTree(nested, None, ()))
    (nested / _POLICY).unlink()
    with pytest.raises(PolicyError, match="Expected .codalume.toml"):
        load_policy(SourceTree(nested, None, ()))


@pytest.mark.parametrize(
    ("content", "error"),
    [
        (b"\xff", "Invalid TOML"),
        (b"version = 1\nversion = 1", "Invalid TOML"),
        (b"version = 1\nunexpected = 2", "supports only version and checks"),
        (b"version = true", "requires version = 1"),
        (b"version = 2", "requires version = 1"),
        (b"version = 1\nchecks = []", "requires between 1 and 9 checks"),
        (b"version = 1\nchecks = {} ", "requires between 1 and 9 checks"),
        (b'version = 1\nchecks = ["go"]', "must specify a language"),
        (b"version = 1\n[[checks]]\nlanguage = 1", "unsupported or missing language"),
        (b'version = 1\n[[checks]]\nlanguage = "ruby"', "unsupported or missing language"),
        (_GO_PLAN + b'other = "x"', "must specify a language"),
        (_GO_PLAN + b'mode = "isolated"', "unsupported mode for go"),
        (_GO_PLAN + b"mode = [1]", "unsupported mode for go"),
        (_GO_PLAN + b'[[checks]]\nlanguage = "go"\nmode = "native"', "Repeated audit operation"),
        (_GO_PLAN + b'[[checks]]\nlanguage = "go"\n' * 9, "requires between 1 and 9 checks"),
    ],
)
def test_rejects_invalid_policy(tmp_path: Path, content: bytes, error: str) -> None:
    root = tmp_path.resolve()
    (root / _POLICY).write_bytes(content)
    with pytest.raises(PolicyError, match=error):
        load_policy(SourceTree(root, None, ()))


def test_policy_is_bounded_before_parsing(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    policy = root / _POLICY
    policy.write_bytes(_GO_PLAN.ljust(16 * 1024, b" "))
    assert load_policy(SourceTree(root, None, ())) == (PlannedCheck(Language.go, CheckMode.native),)

    with policy.open("ab") as stream:
        stream.write(b" ")
    with pytest.raises(PolicyError, match="16 KiB maximum"):
        load_policy(SourceTree(root, None, ()))


def test_policy_does_not_follow_symlinks(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    target = root / "elsewhere.toml"
    target.write_bytes(_GO_PLAN)
    try:
        (root / _POLICY).symlink_to(target)
    except (NotImplementedError, OSError):
        pytest.skip("symbolic links are unavailable")

    with pytest.raises(PolicyError, match="Could not safely read .codalume.toml"):
        load_policy(SourceTree(root, None, ()))
