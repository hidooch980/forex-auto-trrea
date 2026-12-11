from datetime import datetime, timezone

from mgx.agent_contracts.council import (
    REQUIRED_SPECIALISTS,
    assess_specialist_council,
)


NOW = datetime(2026, 12, 10, 20, 0, tzinfo=timezone.utc)
SCOPE = "EURUSD:M15"


def specialist(agent_id, stance="neutral", **updates):
    row = {
        "agent_id": agent_id,
        "schema_version": "1.0",
        "scope": SCOPE,
        "as_of": NOW.isoformat(),
        "source_ids": [f"fixture:{agent_id}:source"],
        "data_quality": "valid",
        "confidence": 0.6,
        "stance": stance,
        "rationale": f"Evidence summary from {agent_id}.",
        "invalidations": ["Thesis invalidation condition"] if agent_id == "independent_critic" else [],
        "limitations": ["Synthetic fixture; not market data."],
    }
    row.update(updates)
    return row


def complete_council(**overrides):
    rows = [specialist(agent_id) for agent_id in sorted(REQUIRED_SPECIALISTS)]
    for index, row in enumerate(rows):
        if row["agent_id"] in overrides:
            rows[index] = overrides[row["agent_id"]]
    return rows


def test_complete_five_agent_council_waits_for_human_review():
    result = assess_specialist_council(
        complete_council(), expected_scope=SCOPE, as_of=NOW, now=NOW
    )
    assert result.status == "WAIT_HUMAN_REVIEW"
    assert result.disposition == "RESEARCH_ONLY_HUMAN_REVIEW"
    assert set(result.specialist_ids) == REQUIRED_SPECIALISTS
    assert result.execution_allowed is False
    assert result.command is None


def test_missing_specialist_fails_closed():
    rows = [row for row in complete_council() if row["agent_id"] != "news_intelligence"]
    result = assess_specialist_council(rows, expected_scope=SCOPE, as_of=NOW, now=NOW)
    assert result.status == "NO_TRADE"
    assert "missing_specialist:news_intelligence" in result.unresolved_flags


def test_opposing_directional_views_fail_closed():
    rows = complete_council()
    rows[0] = specialist(rows[0]["agent_id"], stance="bullish")
    rows[1] = specialist(rows[1]["agent_id"], stance="bearish")
    result = assess_specialist_council(rows, expected_scope=SCOPE, as_of=NOW, now=NOW)
    assert result.status == "NO_TRADE"
    assert "specialist_directional_conflict" in result.unresolved_flags


def test_skeptic_must_supply_invalidation_review():
    rows = complete_council()
    rows = [
        specialist(row["agent_id"], stance=row["stance"], invalidations=[])
        if row["agent_id"] == "independent_critic" else row
        for row in rows
    ]
    result = assess_specialist_council(rows, expected_scope=SCOPE, as_of=NOW, now=NOW)
    assert result.status == "NO_TRADE"
    assert "skeptic_invalidation_review_missing" in result.unresolved_flags


def test_scope_mismatch_fails_closed():
    rows = complete_council()
    rows[0] = specialist(rows[0]["agent_id"], scope="GBPUSD:M15")
    result = assess_specialist_council(rows, expected_scope=SCOPE, as_of=NOW, now=NOW)
    assert result.status == "NO_TRADE"
    assert any(flag.startswith("scope_mismatch:") for flag in result.unresolved_flags)


def test_red_team_fabricated_specialist_reports_remain_explicitly_unverified():
    # The API accepts caller-supplied specialist payloads. Schema validity and
    # five distinct agent_id strings do not authenticate the agent processes.
    fabricated = [
        specialist(agent_id, source_ids=[f"fabricated:{agent_id}"])
        for agent_id in sorted(REQUIRED_SPECIALISTS)
    ]
    result = assess_specialist_council(
        fabricated, expected_scope=SCOPE, as_of=NOW, now=NOW
    )
    assert result.status == "WAIT_HUMAN_REVIEW"
    assert result.provenance_status == "UNVERIFIED_CALLER_SUPPLIED"
    assert result.execution_allowed is False
    assert result.command is None
