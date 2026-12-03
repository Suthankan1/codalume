import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from jsonschema import Draft202012Validator

from codalume import project_setup
from codalume.discovery import Language, SourceTree
from codalume.managed_cache import ManagedTarget, locate_managed_cache
from codalume.managed_resolution import ToolResolution
from codalume.project_setup import (
    apply_project_setup,
    inspect_project_tools,
    project_tool_groups,
    tool_result,
)


@pytest.fixture
def setup_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path.resolve()
    workspace = root / "workspace"
    workspace.mkdir()
    cache = locate_managed_cache(target=ManagedTarget.macos_arm64, home=root, environ={})
    monkeypatch.setattr(project_setup, "_project_cache", lambda _: cache)
    return workspace


def test_plan_only_includes_nonempty_selected_scope_and_shares_biome(setup_workspace: Path) -> None:
    sources = SourceTree(
        setup_workspace, None, (Path("x.py"), Path("x.js"), Path("x.ts"), Path("x.tf"))
    )
    assert project_tool_groups(sources, {Language.python, Language.go}) == {
        "ruff": ("python:check",)
    }
    assert project_tool_groups(sources) == {
        "ruff": ("python:check",),
        "biome": ("javascript:check", "typescript:check"),
        "terraform": ("terraform:check",),
    }


def test_passive_status_validates_schema_and_preserves_partial_coverage(
    setup_workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mocked = Mock(side_effect=[setup_workspace.parent / "ruff", None])
    monkeypatch.setattr(project_setup, "installed_managed_tool", mocked)
    plan = inspect_project_tools(
        setup_workspace,
        {
            "ruff": ("python:check",),
            "biome": ("javascript:check", "typescript:check"),
            "terraform": ("terraform:check",),
        },
    )
    code, result = tool_result("status", plan)
    schema_path = Path(__file__).resolve().parents[2] / "docs/schemas/setup-analysis-v1.json"
    Draft202012Validator(json.loads(schema_path.read_text(encoding="utf-8"))).validate(result)
    assert code == 2
    assert result["result"]["outcome"] == "blocked"
    assert [(item["id"], item["state"]) for item in result["result"]["coverage"]] == [
        ("python:check", "ready"),
        ("javascript:check", "missing"),
        ("typescript:check", "missing"),
        ("terraform:check", "unsupported"),
    ]
    assert result["extensions"]["downloads"] == [{"tool": "biome", "bytes": 88_233_152}]
    assert mocked.call_count == 2


def test_offline_or_noninteractive_denial_never_prepares_tools(
    setup_workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install = Mock(side_effect=AssertionError("no install expected"))
    monkeypatch.setattr(project_setup, "prepare_tool", install)
    plan = inspect_project_tools(setup_workspace, {"ruff": ("python:check",)})
    for offline, reason in ((False, "consent-required"), (True, "offline")):
        result, cancelled = apply_project_setup(
            setup_workspace, plan, consent=False, offline=offline
        )
        assert not cancelled and result[0].reason == reason
    install.assert_not_called()


def test_cancellation_keeps_completed_results_and_skips_future_downloads(
    setup_workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    artifact = setup_workspace.parent / "ruff"
    prepare = Mock(
        side_effect=[ToolResolution(artifact, "managed", "0.17.6", "ready"), KeyboardInterrupt]
    )
    monkeypatch.setattr(project_setup, "prepare_tool", prepare)
    plan = inspect_project_tools(
        setup_workspace, {"ruff": ("python:check",), "biome": ("typescript:check",)}
    )
    updated, cancelled = apply_project_setup(setup_workspace, plan, consent=True, offline=False)
    code, result = tool_result("setup", updated, cancelled=cancelled)
    assert cancelled and code == 2
    assert result["result"]["outcome"] == "cancelled"
    assert [(item.tool, item.state) for item in updated] == [
        ("ruff", "ready"),
        ("biome", "skipped"),
    ]
