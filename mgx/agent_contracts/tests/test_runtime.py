from datetime import datetime, timezone

import pytest

from mgx.agent_contracts.council import REQUIRED_SPECIALISTS
from mgx.agent_runtime import AgentRuntimeError, ResearchContext, SpecialistRuntime


NOW = datetime(2026, 12, 10, 20, 0, tzinfo=timezone.utc)
SOURCE = "fixture:EURUSD:M15:closed-bars"


def context():
    return ResearchContext(
        scope="EURUSD:M15",
        as_of=NOW,
        source_ids=(SOURCE,),
        evidence=({"source_id": SOURCE, "kind": "closed_ohlc_fixture", "metadata": {"quality": "valid"}},),
    )


def output(agent_id):
    return {
        "agent_id": agent_id,
        "schema_version": "1.0",
        "scope": "EURUSD:M15",
        "as_of": NOW.isoformat(),
        "source_ids": [SOURCE],
        "data_quality": "valid",
        "confidence": 0.5,
        "stance": "neutral",
        "rationale": "Contract fixture only; not market analysis.",
        "invalidations": ["Evidence invalidation condition"] if agent_id == "independent_critic" else [],
        "limitations": ["Synthetic test fixture."],
    }


def configured_runtime():
    runtime = SpecialistRuntime()
    for specialist_id in REQUIRED_SPECIALISTS:
        runtime.register(specialist_id, lambda ctx, agent_id=specialist_id: output(agent_id))
    return runtime


def test_unconfigured_runtime_fails_closed_without_fabricating_agents():
    result = SpecialistRuntime().run(context(), now=NOW)
    assert result.council.status == "NO_TRADE"
    assert result.council.disposition == "WAIT / NO_TRADE"
    assert all(status == "NOT_CONFIGURED" for _, status in result.provider_status)
    assert result.execution_allowed is False
    assert result.command is None


def test_fully_configured_provider_contract_reaches_human_review_only():
    result = configured_runtime().run(context(), now=NOW)
    assert result.council.status == "WAIT_HUMAN_REVIEW"
    assert set(result.council.specialist_ids) == REQUIRED_SPECIALISTS
    assert all(status == "OUTPUT_RECEIVED" for _, status in result.provider_status)
    assert result.execution_allowed is False
    assert result.command is None


def test_provider_failure_forces_no_trade_even_if_other_reports_are_valid():
    runtime = SpecialistRuntime()
    for specialist_id in REQUIRED_SPECIALISTS:
        if specialist_id == "news_intelligence":
            def failed_provider(ctx):
                raise RuntimeError("offline")
            runtime.register(specialist_id, failed_provider)
        else:
            runtime.register(
                specialist_id,
                lambda ctx, agent_id=specialist_id: output(agent_id),
            )
    result = runtime.run(context(), now=NOW)
    assert result.council.status == "NO_TRADE"
    assert "provider_failed:news_intelligence:RuntimeError" in result.council.unresolved_flags
    assert result.execution_allowed is False


def test_provider_cannot_claim_source_outside_context():
    runtime = SpecialistRuntime()
    for specialist_id in REQUIRED_SPECIALISTS:
        runtime.register(
            specialist_id,
            lambda ctx, agent_id=specialist_id: dict(
                output(agent_id), source_ids=["unregistered:source"]
            ),
        )
    result = runtime.run(context(), now=NOW)
    assert result.council.status == "NO_TRADE"
    assert "provider_failed:market_data_sentinel:AgentRuntimeError" in result.council.unresolved_flags


def test_runtime_rejects_duplicate_and_unknown_provider_registration():
    runtime = SpecialistRuntime()
    runtime.register("news_intelligence", lambda ctx: output("news_intelligence"))
    with pytest.raises(AgentRuntimeError, match="already_registered"):
        runtime.register("news_intelligence", lambda ctx: output("news_intelligence"))
    with pytest.raises(AgentRuntimeError, match="unknown_specialist"):
        runtime.register("order_executor", lambda ctx: {})


def test_context_rejects_unregistered_evidence_source():
    invalid = ResearchContext(
        scope="EURUSD:M15", as_of=NOW, source_ids=(SOURCE,),
        evidence=({"source_id": "unregistered:source"},),
    )
    with pytest.raises(AgentRuntimeError, match="source_not_in_context"):
        SpecialistRuntime().run(invalid, now=NOW)


def test_context_rejects_naive_timestamp():
    invalid = ResearchContext(
        scope="EURUSD:M15", as_of=datetime(2026, 12, 10, 20, 0),
        source_ids=(SOURCE,), evidence=(),
    )
    with pytest.raises(AgentRuntimeError, match="timezone_aware"):
        SpecialistRuntime().run(invalid, now=NOW)


def test_context_requires_evidence_for_every_declared_source():
    invalid = ResearchContext(
        scope="EURUSD:M15", as_of=NOW, source_ids=(SOURCE, "fixture:news"),
        evidence=({"source_id": SOURCE},),
    )
    with pytest.raises(AgentRuntimeError, match="source_ids_must_match_evidence"):
        SpecialistRuntime().run(invalid, now=NOW)


def test_context_rejects_empty_evidence_even_when_source_ids_exist():
    invalid = ResearchContext(
        scope="EURUSD:M15", as_of=NOW, source_ids=(SOURCE,), evidence=(),
    )
    with pytest.raises(AgentRuntimeError, match="evidence_must_be_nonempty"):
        SpecialistRuntime().run(invalid, now=NOW)


def test_provider_cannot_mutate_nested_context_evidence():
    runtime = SpecialistRuntime()
    mutation_results = []

    def provider(ctx):
        try:
            ctx.evidence[0]["metadata"]["quality"] = "forged"
        except TypeError:
            mutation_results.append("blocked")
        return output("market_data_sentinel")

    runtime.register("market_data_sentinel", provider)
    result = runtime.run(context(), now=NOW)
    assert mutation_results == ["blocked"]
    assert result.council.status == "NO_TRADE"


def test_provider_source_ids_must_be_ordered_unique_sequence():
    for invalid_sources in ({SOURCE}, [SOURCE, SOURCE]):
        runtime = SpecialistRuntime()
        for specialist_id in REQUIRED_SPECIALISTS:
            runtime.register(
                specialist_id,
                lambda ctx, agent_id=specialist_id, sources=invalid_sources: dict(
                    output(agent_id), source_ids=sources
                ),
            )
        result = runtime.run(context(), now=NOW)
        assert result.council.status == "NO_TRADE"
        assert all(status == "FAILED" for _, status in result.provider_status)
        assert any(flag.startswith("provider_failed:") for flag in result.council.unresolved_flags)



def test_runtime_rejects_invalid_freshness_policy_before_calling_providers():
    runtime = SpecialistRuntime()
    calls = []
    for specialist_id in REQUIRED_SPECIALISTS:
        runtime.register(
            specialist_id,
            lambda ctx, agent_id=specialist_id: (
                calls.append(agent_id) or output(agent_id)
            ),
        )

    with pytest.raises(AgentRuntimeError, match="max_age_seconds"):
        runtime.run(context(), now=NOW, max_age_seconds=float("nan"))
    with pytest.raises(AgentRuntimeError, match="max_age_seconds"):
        runtime.run(context(), now=NOW, max_age_seconds=True)
    with pytest.raises(AgentRuntimeError, match="timezone_aware"):
        runtime.run(context(), now=datetime(2026, 12, 10, 20, 0))

    assert calls == []


def test_provider_scope_mismatch_reaches_council_and_fails_closed():
    runtime = SpecialistRuntime()
    for specialist_id in REQUIRED_SPECIALISTS:
        runtime.register(
            specialist_id,
            lambda ctx, agent_id=specialist_id: dict(
                output(agent_id),
                scope="GBPUSD:M15" if agent_id == "technical_structure" else ctx.scope,
            ),
        )

    result = runtime.run(context(), now=NOW)

    assert result.council.status == "NO_TRADE"
    assert "scope_mismatch:technical_structure" in result.council.unresolved_flags
    assert result.execution_allowed is False
    assert result.command is None


def test_provider_timestamp_mismatch_reaches_council_and_fails_closed():
    from datetime import timedelta

    runtime = SpecialistRuntime()
    for specialist_id in REQUIRED_SPECIALISTS:
        runtime.register(
            specialist_id,
            lambda ctx, agent_id=specialist_id: dict(
                output(agent_id),
                as_of=(NOW - timedelta(seconds=1)).isoformat()
                if agent_id == "news_intelligence" else ctx.as_of.isoformat(),
            ),
        )

    result = runtime.run(context(), now=NOW)

    assert result.council.status == "NO_TRADE"
    assert "asof_mismatch:news_intelligence" in result.council.unresolved_flags
    assert result.execution_allowed is False
    assert result.command is None

def test_context_rejects_non_finite_evidence_numbers():
    invalid = ResearchContext(
        scope="EURUSD:M15", as_of=NOW, source_ids=(SOURCE,),
        evidence=({"source_id": SOURCE, "value": float("nan")},),
    )
    with pytest.raises(AgentRuntimeError, match="numbers_must_be_finite"):
        SpecialistRuntime().run(invalid, now=NOW)


def test_context_rejects_custom_mutable_evidence_objects():
    class MutablePayload:
        pass

    invalid = ResearchContext(
        scope="EURUSD:M15", as_of=NOW, source_ids=(SOURCE,),
        evidence=({"source_id": SOURCE, "payload": MutablePayload()},),
    )
    with pytest.raises(AgentRuntimeError, match="json_compatible"):
        SpecialistRuntime().run(invalid, now=NOW)


def test_context_rejects_non_text_evidence_mapping_keys():
    invalid = ResearchContext(
        scope="EURUSD:M15", as_of=NOW, source_ids=(SOURCE,),
        evidence=({"source_id": SOURCE, 7: "unexpected"},),
    )
    with pytest.raises(AgentRuntimeError, match="keys_must_be_text"):
        SpecialistRuntime().run(invalid, now=NOW)
