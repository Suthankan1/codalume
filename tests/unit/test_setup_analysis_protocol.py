import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

DOCS = Path(__file__).resolve().parents[2] / "docs"


@pytest.fixture
def protocol_validator() -> Draft202012Validator:
    schema = json.loads((DOCS / "schemas/setup-analysis-v1.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def test_protocol_examples_match_schema_and_stream_rules(
    protocol_validator: Draft202012Validator,
) -> None:
    examples = json.loads((DOCS / "examples/setup-analysis-v1.json").read_text(encoding="utf-8"))
    expected_outcomes = {
        "ready": "ready",
        "offline_missing": "blocked",
        "failed_download": "failed",
        "cancelled": "cancelled",
        "partial": "partial",
    }
    assert examples.keys() == expected_outcomes.keys()
    for name, events in examples.items():
        for event in events:
            protocol_validator.validate(event)
        assert [event["sequence"] for event in events] == list(range(len(events)))
        assert len({event["request_id"] for event in events}) == 1
        assert len({event["operation"] for event in events}) == 1
        assert [event["event"] for event in events] == ["progress"] * (len(events) - 1) + ["result"]
        assert events[-1]["result"]["outcome"] == expected_outcomes[name]


@pytest.mark.parametrize(
    "result",
    [
        {"outcome": "partial", "coverage": []},
        {"outcome": "failed", "coverage": [{"id": "python:check", "state": "failed"}]},
        {"outcome": "ready", "coverage": [], "prompt": "Download?"},
    ],
)
def test_protocol_rejects_invalid_analysis_results(
    protocol_validator: Draft202012Validator, result: dict[str, object]
) -> None:
    envelope = {
        "schema_version": 1,
        "operation": "analyze",
        "sequence": 0,
        "request_id": "test",
        "event": "result",
        "result": result,
    }
    assert not protocol_validator.is_valid(envelope)
