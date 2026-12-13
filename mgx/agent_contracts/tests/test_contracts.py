from datetime import datetime, timedelta, timezone

import pytest

from mgx.agent_contracts import validate_agent_output


NOW = datetime(2026, 11, 2, 12, 0, tzinfo=timezone.utc)


def payload(**updates):
    value = {
        "agent_id": "technical_structure",
        "schema_version": "1.0",
        "scope": "EURUSD:M15",
        "as_of": NOW.isoformat(),
        "source_ids": ["mt5:EURUSD:M15:2026-11-02T11:45:00Z"],
        "data_quality": "valid",
        "confidence": 0.72,
        "stance": "bullish",
        "rationale": "Higher highs and positive momentum in validated bars.",
        "invalidations": ["Break below prior swing low"],
        "limitations": ["No order-flow feed"],
    }
    value.update(updates)
    return value


def test_valid_output_normalizes_and_passes():
    result = validate_agent_output(payload(), now=NOW)
    assert result.agent_id == "technical_structure"
    assert result.source_ids[0].startswith("mt5:")
    assert result.to_dict()["as_of"].endswith("+00:00")


def test_missing_sources_rejected():
    with pytest.raises(ValueError, match="source_id"):
        validate_agent_output(payload(source_ids=[]), now=NOW)


def test_stale_output_rejected():
    old = (NOW - timedelta(hours=1)).isoformat()
    with pytest.raises(ValueError, match="stale"):
        validate_agent_output(payload(as_of=old), now=NOW)


def test_future_output_rejected():
    future = (NOW + timedelta(minutes=2)).isoformat()
    with pytest.raises(ValueError, match="future"):
        validate_agent_output(payload(as_of=future), now=NOW)


def test_invalid_data_quality_rejected():
    with pytest.raises(ValueError, match="data quality"):
        validate_agent_output(payload(data_quality="degraded"), now=NOW)


def test_confidence_bounds_enforced():
    with pytest.raises(ValueError, match="confidence"):
        validate_agent_output(payload(confidence=1.1), now=NOW)


def test_unavailable_must_have_zero_confidence():
    with pytest.raises(ValueError, match="zero confidence"):
        validate_agent_output(payload(stance="unavailable"), now=NOW)


def test_duplicate_sources_rejected():
    with pytest.raises(ValueError, match="unique"):
        validate_agent_output(payload(source_ids=["x", "x"]), now=NOW)


@pytest.mark.parametrize("value", [True, False, float("nan"), float("inf"), 0, -1])
def test_max_age_policy_rejects_non_positive_or_non_finite_values(value):
    with pytest.raises(ValueError, match="max_age_seconds"):
        validate_agent_output(payload(), now=NOW, max_age_seconds=value)


@pytest.mark.parametrize("value", [True, -1, float("nan"), float("inf")])
def test_future_skew_policy_rejects_invalid_values(value):
    with pytest.raises(ValueError, match="max_future_skew_seconds"):
        validate_agent_output(payload(), now=NOW, max_future_skew_seconds=value)


def test_boolean_confidence_is_not_accepted_as_numeric_probability():
    with pytest.raises(ValueError, match="confidence"):
        validate_agent_output(payload(confidence=True), now=NOW)


@pytest.mark.parametrize("sources", [["source", 7], ["source", ""], "source"])
def test_source_ids_require_non_empty_text_list(sources):
    with pytest.raises(ValueError, match="source_ids"):
        validate_agent_output(payload(source_ids=sources), now=NOW)


@pytest.mark.parametrize("field,value", [
    ("invalidations", [7]),
    ("invalidations", [""]),
    ("limitations", [None]),
    ("limitations", ["same", "same"]),
])
def test_review_text_fields_reject_coercion_empty_and_duplicates(field, value):
    with pytest.raises(ValueError, match=field):
        validate_agent_output(payload(**{field: value}), now=NOW)


def test_unknown_execution_fields_are_rejected_from_specialist_output():
    with pytest.raises(ValueError, match="unexpected agent output fields"):
        validate_agent_output(payload(order_send=True), now=NOW)


def test_review_text_fields_require_ordered_list_or_tuple():
    with pytest.raises(ValueError, match="invalidations"):
        validate_agent_output(payload(invalidations={"set-based", "unordered"}), now=NOW)


def test_string_confidence_is_not_coerced_to_numeric():
    with pytest.raises(ValueError, match="confidence"):
        validate_agent_output(payload(confidence="0.72"), now=NOW)
