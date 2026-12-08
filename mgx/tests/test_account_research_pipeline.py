from __future__ import annotations

import tempfile
from dataclasses import replace
import unittest
from pathlib import Path
from unittest.mock import patch

from mgx.account_survival import (
    AccountProfile, AccountSnapshot, AccountType, DrawdownMode, LimitKind,
    MeasurementBasis, PermissionStatus, PositionRisk, PositionSizeRequest, PropRuleSet,
    TradeProposal as AccountTradeProposal,
)
from mgx.financial_intelligence_architecture import ResearchDisposition, ResearchPacket
from mgx.gfimac import CostClass, FusionResult, SourceContract, SourceStatus
from mgx.source_health import ObservationOutcome
from mgx.integrated_store import IntegratedStoreError, MGXIntegratedStore
from mgx.mieds import (
    DataVerdict, Evidence, MarketKind, Opportunity, OpportunityScanItem,
    OpportunityScanReport, OpportunityScore, build_entry_map, scan_opportunities,
)
from mgx.research_pipeline import AccountRiskContext, AccountTradeRequest, evaluate_research_pipeline
from mgx.account_currency_valuation import (
    AccountCurrencyRiskPolicy, AccountCurrencyValuationReport,
)
from mgx.strategy_validation import (
    StrategyTradeResult, ValidationPolicy, WalkForwardFold, validate_strategy,
)
from mgx.pre_trade_council import (
    COUNCIL_ROLES, IndependentRiskReview, MemberOpinion, RiskDecision,
    Stance, TradeProposal, TradeSide, evaluate_pre_trade_council_envelope,
)


def opportunity():
    evidence = Evidence(
        "market-evidence-1", "price", "reviewed market evidence", ("market-feed",),
        "2026-12-05T00:00:00Z", "M5", DataVerdict.PASS,
    )
    return Opportunity(
        "opp-account-1", "EURUSD", MarketKind.SPOT_FX, "BUY", "strategy-v1",
        "BREAKOUT", "2026-12-05T00:00:00Z", DataVerdict.PASS, None,
        OpportunityScore(90.0, "UNVALIDATED_BASELINE", ()),
        (evidence,), (), ("close below invalidation",), "BULLISH", "M5",
        "LOW", "GOOD", "APPROVED", "NOT_APPLICABLE",
    )


def scan():
    item = OpportunityScanItem("opp-account-1", "CANDIDATE_FOR_HUMAN_REVIEW", "test", 90.0)
    return OpportunityScanReport((item,), (), (), (), (), ())


def fusion():
    return FusionResult(("market-record-1",), (), (), (), "VALID", "a" * 64)


def validation_trade(trade_id, day):
    return StrategyTradeResult(
        trade_id, "strategy-v1", "EURUSD", "BUY",
        f"2026-01-{day:02d}T10:00:00Z", f"2026-01-{day:02d}T11:00:00Z",
        f"2026-01-{day:02d}T09:59:00Z", "USD",
        20.0, 0.5, 0.5, 0.2, 0.2, 0.4, 0.2,
        "strategy-history-v1", "e" * 64,
        ("historical-market-feed",), (f"history-{trade_id}",),
    )


def strategy_validation_report():
    fold = WalkForwardFold(
        "fold-1",
        (validation_trade("train-1", 1), validation_trade("train-2", 2)),
        (validation_trade("validation-1", 3),),
        (validation_trade("oos-1", 4), validation_trade("oos-2", 5)),
    )
    policy = ValidationPolicy(1, 2, 1, 2, 2, "USD", 10000, 10, 1, 0)
    return validate_strategy(
        strategy_id="strategy-v1", strategy_version_hash="d" * 64,
        instrument_id="EURUSD", as_of_utc="2026-12-05T00:00:00Z",
        folds=(fold,),
        frozen_holdout=(validation_trade("holdout-1", 6), validation_trade("holdout-2", 7)),
        holdout_frozen=True, policy=policy,
    )


def council_envelope(proposal_id="opp-account-1"):
    proposal = TradeProposal(
        proposal_id=proposal_id, instrument_id="EURUSD", hall_id="H01",
        side=TradeSide.BUY, timeframe="M5",
        as_of_utc="2026-12-05T00:00:00Z",
        expires_at_utc="2026-12-05T00:10:00Z",
        dataset_id="dataset-market-1", source_ids=("market-feed",),
        evidence_ids=("market-evidence-1",), data_quality_status="PASS",
        proposer_identity_id="researcher", proposed_risk_pct=0.20,
        policy_max_risk_pct=0.25, dataset_hash="a" * 64,
    )
    opinions = tuple(
        MemberOpinion(
            member_id=f"council-member-{index:02d}", role=role,
            identity_id=f"council-identity-{index:02d}",
            stance=Stance.BULLISH if index < 12 else Stance.BEARISH,
            confidence=0.80, rationale=f"Evidence-based view from {role}",
            evidence_ids=(f"council-evidence-{index:02d}",),
            counter_evidence_ids=(), as_of_utc="2026-12-04T23:59:00Z",
            conflict_disclosed=True, probability_for_proposal=0.80,
        )
        for index, role in enumerate(COUNCIL_ROLES)
    )
    risk_review = IndependentRiskReview(
        reviewer_identity_id="independent-risk-officer",
        decision=RiskDecision.PASS, reviewed_at_utc="2026-12-05T00:00:01Z",
        proposed_risk_pct=0.20, approved_max_risk_pct=0.25,
        hard_flags=(), evidence_ids=("independent-risk-evidence",),
    )
    return evaluate_pre_trade_council_envelope(
        proposal, opinions, risk_review, now_utc="2026-12-05T00:00:02Z",
    )


def packet(**changes):
    values = dict(
        packet_id="research-packet-1", instrument_id="EURUSD", timeframe="M5",
        as_of_utc="2026-12-05T00:00:00Z", source_ids=("market-feed",),
        evidence_ids=("market-evidence-1",), dataset_hash="a" * 64,
        data_quality="PASS", cost_model_complete=True, strategy_validation="PASS",
        risk_disposition="PASS", independent_risk_reviewer_id="risk-reviewer",
        proposer_identity_id="researcher", adversarial_review_complete=True,
        strategy_validation_hash=strategy_validation_report().report_hash,
        pre_trade_council_hash=council_envelope().report_hash,
    )
    values.update(changes)
    return ResearchPacket(**values)


def account_trade_request(*, requested_volume=0.1, trigger_confirmed=True,
                          source_data_valid=True, emergency_lock_active=False):
    proposal = AccountTradeProposal(
        order_id="opp-account-1", account_id="prop-account-1",
        instrument_id="EURUSD", side="BUY", requested_volume=requested_volume,
        stop_distance_price=0.01, value_per_price_per_lot=10000,
        transaction_cost_per_lot=0, margin_per_lot=1000,
        correlation_group="USD_MAJOR", trigger_confirmed=trigger_confirmed,
        source_data_valid=source_data_valid, commission_per_lot=2,
        swap_per_lot=1, spread_cost_per_lot=3, slippage_cost_per_lot=4,
    )
    sizing = PositionSizeRequest(
        risk_budget=500, stop_distance_price=0.01,
        value_per_price_per_lot=10000, transaction_cost_per_lot=0,
        margin_per_lot=1000, commission_per_lot=2, swap_per_lot=1,
        spread_cost_per_lot=3, slippage_cost_per_lot=4,
        volume_step=0.01, minimum_volume=0.01, maximum_volume=100,
    )
    return AccountTradeRequest(
        proposal, sizing, 2, 500, emergency_lock_active,
    )


def account_context(*, equity=9700, evaluation_time="2026-12-05T00:00:05Z",
                    max_age=30, dataset_hash="b" * 64,
                    source_ids=("account-feed",), include_trade_request=True,
                    trade_request=None):
    profile = AccountProfile(
        "prop-account-1", AccountType.PROP, "Example Prop", "USD",
        "Europe/Berlin", "00:00", 10000, 100, 50, "rules-v1",
    )
    rules = PropRuleSet(
        "rules-v1", "Example Prop", "2026.1", "https://official.example/rules",
        "2026-12-04T20:00:00Z", "2026-12-04T20:00:00Z",
        "Europe/Berlin", "00:00", LimitKind.AMOUNT, 500,
        MeasurementBasis.EQUITY, LimitKind.AMOUNT, 1000,
        MeasurementBasis.EQUITY, DrawdownMode.STATIC,
        verified_by="human-review-record-1",
    )
    snapshot = AccountSnapshot(
        "prop-account-1", "2026-12-05T00:00:00Z", 10000, equity,
        10000, 10000, "2026-12-04T23:00:00Z", 10500, 10500,
        1000, equity - 10000, 100, 1, connection_healthy=True,
    )
    return AccountRiskContext(
        profile, snapshot, rules, (), evaluation_time,
        source_ids, ("account-snapshot-evidence-1",), dataset_hash,
        max_age, 90,
        trade_request=(trade_request if trade_request is not None else
                       account_trade_request() if include_trade_request else None),
        rules_source_ids=("prop-rules-feed",),
    )


def account_currency_valuation(**changes):
    values = dict(
        account_currency="USD", as_of_utc="2026-12-05T00:00:00Z",
        currency_count=2, net_value_account="878.00", gross_value_account="1322.00",
        valuations=(), quote_ids=("q-eurusd",), source_ids=("fx-quote-feed",),
        instrument_ids=("FX.EURUSD.SPOT",),
    )
    values.update(changes)
    return AccountCurrencyValuationReport(**values)


def account_currency_policy(**changes):
    values = dict(
        policy_id="USD-ACCOUNT-RISK-1", version="v1", account_currency="USD",
        maximum_absolute_net_value="1000", maximum_gross_value="1500",
        source_ref="operator-approved-account-risk-policy", approved_by="risk-owner",
        created_at_utc="2026-12-04T20:00:00Z",
    )
    values.update(changes)
    return AccountCurrencyRiskPolicy(**values)


def register_account_source(store, *, source_id="account-feed",
                            outcome=ObservationOutcome.SUCCESS):
    source = SourceContract(
        source_id, "Local MT5 Terminal", "LOCAL_READ_ONLY_TERMINAL",
        "https://example.invalid/account-data-contract",
        ("account_snapshot",), "local read-only account snapshot terms",
        CostClass.FREE, "terminal polling cadence: 60 seconds",
        ("prop-account-1",), "none", 60,
        SourceStatus.REVIEWED, "2026-12-04T20:00:00Z",
    )
    store.sources.register(
        source, event_id=f"{source_id}-register",
        actor_ref="test-operator", recorded_at_utc="2026-12-04T23:59:50Z",
        idempotency_key=f"{source_id}-register",
    )
    store.sources.observe(
        source_id=source_id, outcome=outcome,
        observed_at_utc="2026-12-04T23:59:55Z", latency_ms=20,
        event_id=f"{source_id}-health", actor_ref="test-operator",
        recorded_at_utc="2026-12-04T23:59:56Z",
        idempotency_key=f"{source_id}-health",
    )


def register_prop_rules_source(store, *, source_id="prop-rules-feed",
                               outcome=ObservationOutcome.SUCCESS,
                               official_url="https://official.example/rules",
                               coverage=("Example Prop",)):
    source = SourceContract(
        source_id, "Example Prop Official Rules", "OFFICIAL_PROP_RULES",
        official_url, ("prop_rules",), "official prop firm rule terms",
        CostClass.FREE, "manual official rule review cadence: 24 hours",
        coverage, "none", 86400,
        SourceStatus.REVIEWED, "2026-12-04T20:00:00Z",
    )
    store.sources.register(
        source, event_id=f"{source_id}-register",
        actor_ref="test-operator", recorded_at_utc="2026-12-04T23:59:50Z",
        idempotency_key=f"{source_id}-register",
    )
    store.sources.observe(
        source_id=source_id, outcome=outcome,
        observed_at_utc="2026-12-04T23:59:55Z", latency_ms=50,
        event_id=f"{source_id}-health", actor_ref="test-operator",
        recorded_at_utc="2026-12-04T23:59:56Z",
        idempotency_key=f"{source_id}-health",
    )


def register_all_account_sources(store, *, account_outcome=ObservationOutcome.SUCCESS,
                                 rules_outcome=ObservationOutcome.SUCCESS):
    register_account_source(store, outcome=account_outcome)
    register_prop_rules_source(store, outcome=rules_outcome)


def register_fx_conversion_source(store, *, source_id="fx-quote-feed"):
    source = SourceContract(
        source_id, "Reviewed Local FX Quote Feed", "LOCAL_FX_QUOTE_FEED",
        "https://example.invalid/fx-quote-feed", ("fx_conversion_quotes",),
        "test-only reviewed point-in-time FX quote contract", CostClass.FREE,
        "local point-in-time quote snapshot cadence: 60 seconds",
        ("prop-account-1",), "none", 60,
        SourceStatus.REVIEWED, "2026-12-04T20:00:00Z",
    )
    store.sources.register(
        source, event_id=f"{source_id}-register",
        actor_ref="test-operator", recorded_at_utc="2026-12-04T23:59:50Z",
        idempotency_key=f"{source_id}-register",
    )
    store.sources.observe(
        source_id=source_id, outcome=ObservationOutcome.SUCCESS,
        observed_at_utc="2026-12-04T23:59:55Z", latency_ms=20,
        event_id=f"{source_id}-health", actor_ref="test-operator",
        recorded_at_utc="2026-12-04T23:59:56Z",
        idempotency_key=f"{source_id}-health",
    )


def run_integrated_account_pipeline(context, *, require_account_currency_risk=False):
    with tempfile.TemporaryDirectory() as tmp:
        store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite")
        register_all_account_sources(store)
        if require_account_currency_risk:
            register_fx_conversion_source(store)
        with patch.object(store, "_scan_account_gate_opportunities", return_value=scan()):
            report = store.evaluate_account_research_pipeline(
                (opportunity(),), now_utc="2026-12-05T00:00:00Z",
                trigger_confirmations={}, fusion_by_opportunity_id={"opp-account-1": fusion()},
                research_packets_by_opportunity_id={"opp-account-1": packet()},
                account_risk_contexts={"opp-account-1": context},
                strategy_validation_reports={"opp-account-1": strategy_validation_report()},
                require_account_currency_risk=require_account_currency_risk,
                pre_trade_council_envelopes={"opp-account-1": council_envelope()},
            )
        return report.evaluations[0]


def evaluate(contexts, *, require=True, research_packet=None, require_account_currency_risk=False):
    return evaluate_research_pipeline(
        scan(), (opportunity(),),
        fusion_by_opportunity_id={"opp-account-1": fusion()},
        research_packets_by_opportunity_id={
            "opp-account-1": packet() if research_packet is None else research_packet
        },
        account_risk_contexts=contexts,
        require_account_context=require,
        require_account_currency_risk=require_account_currency_risk,
        strategy_validation_reports={"opp-account-1": strategy_validation_report()},
        require_strategy_validation=True,
        pre_trade_council_envelopes={"opp-account-1": council_envelope()},
        require_pre_trade_council=True,
    ).evaluations[0]


class AccountSurvivalResearchGateTests(unittest.TestCase):
    def test_account_currency_risk_gate_passes_only_with_matching_account_profile(self):
        context = replace(
            account_context(),
            account_currency_valuation=account_currency_valuation(),
            account_currency_risk_policy=account_currency_policy(),
            account_currency_source_ids=("fx-quote-feed",),
            account_currency_evidence_ids=("q-eurusd",),
        )
        item = evaluate(
            {"opp-account-1": context}, require_account_currency_risk=True,
        )
        self.assertIsNotNone(
            item.account_risk.account_currency_risk,
            "account currency gate was not evaluated: gate="
            + repr(item.gate_result.reasons)
            + "; source_validation="
            + repr(item.account_risk.source_validation_reasons),
        )
        self.assertIsNotNone(
            item.account_risk.account_currency_risk,
            "account currency gate was not evaluated: gate="
            + repr(item.gate_result.reasons)
            + "; source_validation="
            + repr(item.account_risk.source_validation_reasons),
        )
        self.assertEqual(item.account_risk.account_currency_risk.status, "PASS")
        self.assertEqual(
            item.gate_result.disposition, ResearchDisposition.READY_FOR_HUMAN_REVIEW,
            repr(item.gate_result.reasons),
        )
        self.assertFalse(item.account_risk.account_currency_risk.execution_allowed)

    def test_account_currency_risk_gate_blocks_net_or_gross_limit_breach(self):
        context = replace(
            account_context(),
            account_currency_valuation=account_currency_valuation(),
            account_currency_risk_policy=account_currency_policy(
                maximum_absolute_net_value="800", maximum_gross_value="1200",
            ),
            account_currency_source_ids=("fx-quote-feed",),
            account_currency_evidence_ids=("q-eurusd",),
        )
        item = evaluate(
            {"opp-account-1": context}, require_account_currency_risk=True,
        )
        self.assertEqual(item.account_risk.account_currency_risk.status, "BLOCKED")
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.BLOCKED_BY_RISK)

    def test_account_currency_risk_gate_requires_valuation_and_policy(self):
        item = evaluate(
            {"opp-account-1": account_context()}, require_account_currency_risk=True,
        )
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("account_currency_valuation_or_policy_missing", item.gate_result.reasons)

    def test_account_currency_risk_gate_rejects_profile_currency_mismatch(self):
        context = replace(
            account_context(),
            account_currency_valuation=account_currency_valuation(account_currency="EUR"),
            account_currency_risk_policy=account_currency_policy(account_currency="EUR"),
            account_currency_source_ids=("fx-quote-feed",),
            account_currency_evidence_ids=("q-eurusd",),
        )
        item = evaluate(
            {"opp-account-1": context}, require_account_currency_risk=True,
        )
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("account_currency_does_not_match_account_profile", item.gate_result.reasons)

    def test_account_currency_risk_gate_waits_for_stale_valuation(self):
        context = replace(
            account_context(),
            account_currency_valuation=account_currency_valuation(
                as_of_utc="2026-12-04T23:00:00Z",
            ),
            account_currency_risk_policy=account_currency_policy(),
            account_currency_source_ids=("fx-quote-feed",),
            account_currency_evidence_ids=("q-eurusd",),
        )
        item = evaluate(
            {"opp-account-1": context}, require_account_currency_risk=True,
        )
        self.assertEqual(item.account_risk.account_currency_risk.status, "STALE")
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.WAIT)

    def test_account_currency_risk_requires_account_context(self):
        with self.assertRaisesRegex(ValueError, "account_currency_risk_requires_account_context"):
            evaluate_research_pipeline(
                scan(), (opportunity(),),
                fusion_by_opportunity_id={"opp-account-1": fusion()},
                research_packets_by_opportunity_id={"opp-account-1": packet()},
                require_account_currency_risk=True,
            )

    def test_integrated_store_verifies_fx_source_and_enforces_account_currency_risk(self):
        context = replace(
            account_context(),
            account_currency_valuation=account_currency_valuation(),
            account_currency_risk_policy=account_currency_policy(),
            account_currency_source_ids=("fx-quote-feed",),
            account_currency_evidence_ids=("q-eurusd",),
        )
        item = run_integrated_account_pipeline(
            context, require_account_currency_risk=True,
        )
        self.assertEqual(item.account_risk.account_currency_risk.status, "PASS")
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.READY_FOR_HUMAN_REVIEW)

    def test_pending_mieds_risk_labels_are_deferred_only_to_mandatory_account_gate(self):
        pending = replace(
            opportunity(), risk_gate="WAIT", prop_gate="RULE_UNVERIFIED",
            entry_map=build_entry_map(
                side="BUY", entry_low=1.1, entry_high=1.101,
                ideal_entry=1.1005, trigger_price=1.101, stop_loss=1.099,
                take_profits=(1.103,), transaction_cost_price=0.0001,
                setup_expires_at_utc="2026-12-05T00:10:00Z",
            ),
        )
        common = dict(
            now_utc="2026-12-05T00:00:10Z",
            trigger_confirmations={pending.opportunity_id: True},
            source_health_state_by_id={"market-feed": "RECENT_SUCCESS_REPORTED"},
            surveillance_state_by_opportunity={
                pending.opportunity_id: "RESEARCH_CONTINUE_NO_PATTERN_FLAGGED"
            },
            session_open_by_opportunity={pending.opportunity_id: True},
        )
        ordinary = scan_opportunities((pending,), **common)
        self.assertEqual(len(ordinary.best_opportunities), 0)
        self.assertEqual(ordinary.waiting_for_confirmation[0].reason, "prop_rules_unverified")

        deferred = scan_opportunities(
            (pending,), defer_account_risk_gate=True, **common,
        )
        self.assertEqual(len(deferred.best_opportunities), 1)
        self.assertEqual(deferred.best_opportunities[0].disposition,
                         "CANDIDATE_FOR_HUMAN_REVIEW")

        hard_block = replace(pending, risk_gate="BLOCKED")
        blocked = scan_opportunities(
            (hard_block,), defer_account_risk_gate=True, **common,
        )
        self.assertEqual(len(blocked.rejected_opportunities), 1)
        self.assertEqual(blocked.rejected_opportunities[0].reason, "risk_or_prop_veto")

    def test_account_pipeline_cannot_accept_caller_controlled_gate_deferral(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite")
            with self.assertRaisesRegex(ValueError, "account_risk_gate_deferral_is_store_managed"):
                store.evaluate_account_research_pipeline(
                    (opportunity(),), now_utc="2026-12-05T00:00:00Z",
                    trigger_confirmations={}, fusion_by_opportunity_id={},
                    research_packets_by_opportunity_id={}, account_risk_contexts={},
                    strategy_validation_reports={}, pre_trade_council_envelopes={},
                    defer_account_risk_gate=False,
                )
            with self.assertRaisesRegex(ValueError, "account_gate_inputs_are_store_managed|mieds_source_health_surveillance_and_account_gate_inputs_are_store_managed"):
                store.scan_opportunities(
                    (opportunity(),), now_utc="2026-12-05T00:00:00Z",
                    trigger_confirmations={}, defer_account_risk_gate=True,
                )
            with self.assertRaisesRegex(ValueError, "mieds_source_health_surveillance_and_account_gate_inputs_are_store_managed"):
                store.scan_opportunities(
                    (opportunity(),), now_utc="2026-12-05T00:00:00Z",
                    trigger_confirmations={},
                    surveillance_state_by_opportunity={"opp-account-1": "RESEARCH_CONTINUE_NO_PATTERN_FLAGGED"},
                )


    def test_real_store_scanner_defers_pending_risk_to_account_survival_and_reaches_human_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite")
            register_all_account_sources(store)
            market_source = SourceContract(
                "market-feed", "Reviewed Test Market Feed", "LOCAL_TEST_FEED",
                "https://example.invalid/market-feed", ("ohlc_candles",),
                "test-only reviewed OHLC contract", CostClass.FREE,
                "test observation every 60 seconds", ("EURUSD",), "none", 60,
                SourceStatus.REVIEWED, "2026-12-04T20:00:00Z",
            )
            store.sources.register(
                market_source, event_id="market-feed-register",
                actor_ref="test-operator", recorded_at_utc="2026-12-04T23:59:50Z",
                idempotency_key="market-feed-register",
            )
            store.sources.observe(
                source_id="market-feed", outcome=ObservationOutcome.SUCCESS,
                observed_at_utc="2026-12-04T23:59:55Z", latency_ms=15,
                event_id="market-feed-health", actor_ref="test-operator",
                recorded_at_utc="2026-12-04T23:59:56Z",
                idempotency_key="market-feed-health",
            )
            candidate = replace(
                opportunity(), risk_gate="WAIT", prop_gate="RULE_UNVERIFIED",
                entry_map=build_entry_map(
                    side="BUY", entry_low=1.1, entry_high=1.101,
                    ideal_entry=1.1005, trigger_price=1.101, stop_loss=1.099,
                    take_profits=(1.103,), transaction_cost_price=0.0001,
                    setup_expires_at_utc="2026-12-05T00:10:00Z",
                ),
            )
            report = store.evaluate_account_research_pipeline(
                (candidate,), now_utc="2026-12-05T00:00:10Z",
                trigger_confirmations={candidate.opportunity_id: True},
                fusion_by_opportunity_id={candidate.opportunity_id: fusion()},
                research_packets_by_opportunity_id={candidate.opportunity_id: packet()},
                account_risk_contexts={candidate.opportunity_id: account_context()},
                strategy_validation_reports={candidate.opportunity_id: strategy_validation_report()},
                pre_trade_council_envelopes={candidate.opportunity_id: council_envelope()},
            )
            self.assertEqual(report.evaluations, ())
            self.assertEqual(
                report.scan_report.waiting_for_confirmation[0].reason,
                "surveillance_status_missing",
            )
            self.assertFalse(report.execution_allowed)

    def test_healthy_verified_account_reaches_human_review_only(self):
        item = evaluate({"opp-account-1": account_context()})
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.READY_FOR_HUMAN_REVIEW)
        self.assertEqual(item.account_risk.account_id, "prop-account-1")
        self.assertEqual(item.account_risk.guard.compliance_status, "PASS_VERIFIED_RULESET")
        self.assertTrue(item.gate_result.human_approval_required)
        self.assertFalse(item.gate_result.execution_allowed)

    def test_missing_account_context_fails_closed_when_required(self):
        item = evaluate({})
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("account_risk_context_missing_or_invalid", item.gate_result.reasons)

    def test_account_drawdown_veto_precedes_financial_research_gate(self):
        item = evaluate({"opp-account-1": account_context(equity=9400)})
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.BLOCKED_BY_RISK)
        self.assertTrue(any("daily_drawdown_limit_reached" in reason for reason in item.gate_result.reasons))

    def test_stale_account_snapshot_fails_closed(self):
        item = evaluate({"opp-account-1": account_context(
            evaluation_time="2026-12-05T00:01:00Z", max_age=10,
        )})
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.BLOCKED_BY_RISK)
        self.assertIn("account_guard:snapshot_stale_or_future", item.gate_result.reasons)

    def test_integrated_pipeline_rechecks_snapshot_freshness_at_actual_cutoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite")
            register_all_account_sources(store)
            with patch.object(store, "_scan_account_gate_opportunities", return_value=scan()):
                report = store.evaluate_account_research_pipeline(
                    (opportunity(),), now_utc="2026-12-05T00:00:40Z",
                    trigger_confirmations={}, fusion_by_opportunity_id={"opp-account-1": fusion()},
                    research_packets_by_opportunity_id={"opp-account-1": packet()},
                    account_risk_contexts={"opp-account-1": account_context(
                        evaluation_time="2026-12-05T00:00:05Z", max_age=30,
                    )},
                    strategy_validation_reports={"opp-account-1": strategy_validation_report()},
                    pre_trade_council_envelopes={"opp-account-1": council_envelope()},
                )
            item = report.evaluations[0]
            self.assertEqual(item.gate_result.disposition, ResearchDisposition.BLOCKED_BY_RISK)
            self.assertIn("account_guard:snapshot_stale_or_future", item.gate_result.reasons)

    def test_batch_fails_closed_for_multiple_candidates_on_same_account(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite")
            register_all_account_sources(store)
            first = opportunity()
            second = replace(first, opportunity_id="opp-account-2")
            first_item = scan().best_opportunities[0]
            second_item = replace(first_item, opportunity_id=second.opportunity_id)
            batch_scan = replace(
                scan(), best_opportunities=(first_item, second_item),
            )
            second_request = account_trade_request()
            second_request = replace(
                second_request,
                proposal=replace(
                    second_request.proposal, order_id=second.opportunity_id,
                ),
            )
            with patch.object(store, "_scan_account_gate_opportunities", return_value=batch_scan):
                report = store.evaluate_account_research_pipeline(
                    (first, second), now_utc="2026-12-05T00:00:10Z",
                    trigger_confirmations={},
                    fusion_by_opportunity_id={
                        first.opportunity_id: fusion(), second.opportunity_id: fusion(),
                    },
                    research_packets_by_opportunity_id={
                        first.opportunity_id: packet(), second.opportunity_id: packet(),
                    },
                    account_risk_contexts={
                        first.opportunity_id: account_context(),
                        second.opportunity_id: account_context(trade_request=second_request),
                    },
                    strategy_validation_reports={
                        first.opportunity_id: strategy_validation_report(),
                        second.opportunity_id: strategy_validation_report(),
                    },
                    pre_trade_council_envelopes={
                        first.opportunity_id: council_envelope(first.opportunity_id),
                        second.opportunity_id: council_envelope(second.opportunity_id),
                    },
                )
            self.assertEqual(len(report.evaluations), 2)
            for item in report.evaluations:
                self.assertEqual(item.gate_result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
                self.assertIn(
                    "account_source_registry_or_health_gate_failed",
                    item.gate_result.reasons,
                )
                self.assertIn(
                    "multiple_candidates_same_account_requires_aggregate_risk_gate",
                    item.account_risk.source_validation_reasons,
                )

    def test_account_guard_persistence_rejects_incomplete_source_lineage(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite")
            register_all_account_sources(store)
            with patch.object(store, "_scan_account_gate_opportunities", return_value=scan()):
                report = store.evaluate_account_research_pipeline(
                    (opportunity(),), now_utc="2026-12-05T00:00:10Z",
                    trigger_confirmations={}, fusion_by_opportunity_id={"opp-account-1": fusion()},
                    research_packets_by_opportunity_id={"opp-account-1": packet()},
                    account_risk_contexts={"opp-account-1": account_context()},
                    strategy_validation_reports={"opp-account-1": strategy_validation_report()},
                    pre_trade_council_envelopes={"opp-account-1": council_envelope()},
                )
            self.assertEqual(
                report.evaluations[0].gate_result.disposition,
                ResearchDisposition.READY_FOR_HUMAN_REVIEW,
            )
            account = report.evaluations[0].account_risk
            tampered_account = replace(
                account, source_health_states=(), source_revisions=(),
            )
            tampered_item = replace(report.evaluations[0], account_risk=tampered_account)
            tampered_report = replace(report, evaluations=(tampered_item,))
            with self.assertRaisesRegex(ValueError, "account_guard_ready_evaluation_not_verified"):
                store.persist_account_research_report(
                    tampered_report, actor_ref="test-reviewer",
                    recorded_at_utc="2026-12-05T00:00:10Z",
                    event_id="tampered-account-guard",
                    idempotency_key="tampered-account-guard-idempotency",
                )
            wrong_identity = replace(account, account_id="different-account")
            wrong_identity_report = replace(
                report,
                evaluations=(replace(
                    report.evaluations[0], account_risk=wrong_identity,
                ),),
            )
            with self.assertRaisesRegex(ValueError, "account_guard_ready_evaluation_not_verified"):
                store.persist_account_research_report(
                    wrong_identity_report, actor_ref="test-reviewer",
                    recorded_at_utc="2026-12-05T00:00:10Z",
                    event_id="wrong-account-guard",
                    idempotency_key="wrong-account-guard-idempotency",
                )
            self.assertEqual(store.phase3.count, 0)
            self.assertTrue(store.verify())

    def test_missing_or_invalid_account_provenance_fails_closed(self):
        item = evaluate({"opp-account-1": account_context(dataset_hash="not-a-hash")})
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("account_survival_input_invalid", item.gate_result.reasons)

    def test_context_mapping_required_flag_rejects_absent_mapping(self):
        with self.assertRaisesRegex(ValueError, "account_risk_contexts_required"):
            evaluate_research_pipeline(
                scan(), (opportunity(),), fusion_by_opportunity_id={"opp-account-1": fusion()},
                research_packets_by_opportunity_id={"opp-account-1": packet()},
                require_account_context=True,
            )

    def test_general_research_pipeline_remains_backward_compatible(self):
        item = evaluate_research_pipeline(
            scan(), (opportunity(),), fusion_by_opportunity_id={"opp-account-1": fusion()},
            research_packets_by_opportunity_id={"opp-account-1": packet()},
            strategy_validation_reports={"opp-account-1": strategy_validation_report()},
            require_strategy_validation=True,
            pre_trade_council_envelopes={"opp-account-1": council_envelope()},
            require_pre_trade_council=True,
        ).evaluations[0]
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.READY_FOR_HUMAN_REVIEW)
        self.assertIsNone(item.account_risk)

    def test_missing_official_prop_rules_source_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite")
            register_account_source(store)
            with patch.object(store, "_scan_account_gate_opportunities", return_value=scan()):
                report = store.evaluate_account_research_pipeline(
                    (opportunity(),), now_utc="2026-12-05T00:00:00Z",
                    trigger_confirmations={}, fusion_by_opportunity_id={"opp-account-1": fusion()},
                    research_packets_by_opportunity_id={"opp-account-1": packet()},
                    account_risk_contexts={"opp-account-1": account_context()},
                    strategy_validation_reports={"opp-account-1": strategy_validation_report()},
                    pre_trade_council_envelopes={"opp-account-1": council_envelope()},
                )
            item = report.evaluations[0]
            self.assertEqual(item.gate_result.disposition, ResearchDisposition.BLOCKED_BY_PROP_RULES)
            self.assertIn("prop_rules_source_registry_or_health_gate_failed", item.gate_result.reasons)
            self.assertIn("prop_rules_source_not_registered:prop-rules-feed",
                          item.account_risk.rules_source_validation_reasons)

    def test_prop_rules_source_url_and_firm_scope_must_match(self):
        for source_options, expected_reason in (
            ({"official_url": "https://other.example/rules"}, "prop_rules_official_url_mismatch"),
            ({"coverage": ("Other Firm",)}, "prop_rules_firm_scope_mismatch"),
        ):
            with tempfile.TemporaryDirectory() as tmp:
                store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite")
                register_account_source(store)
                register_prop_rules_source(store, **source_options)
                with patch.object(store, "_scan_account_gate_opportunities", return_value=scan()):
                    report = store.evaluate_account_research_pipeline(
                        (opportunity(),), now_utc="2026-12-05T00:00:00Z",
                        trigger_confirmations={}, fusion_by_opportunity_id={"opp-account-1": fusion()},
                        research_packets_by_opportunity_id={"opp-account-1": packet()},
                        account_risk_contexts={"opp-account-1": account_context()},
                        strategy_validation_reports={"opp-account-1": strategy_validation_report()},
                        pre_trade_council_envelopes={"opp-account-1": council_envelope()},
                    )
                item = report.evaluations[0]
                self.assertEqual(item.gate_result.disposition, ResearchDisposition.BLOCKED_BY_PROP_RULES)
                self.assertTrue(any(expected_reason in reason
                                    for reason in item.account_risk.rules_source_validation_reasons))

    def test_failed_official_prop_rules_health_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite")
            register_all_account_sources(store, rules_outcome=ObservationOutcome.FAILURE)
            with patch.object(store, "_scan_account_gate_opportunities", return_value=scan()):
                report = store.evaluate_account_research_pipeline(
                    (opportunity(),), now_utc="2026-12-05T00:00:00Z",
                    trigger_confirmations={}, fusion_by_opportunity_id={"opp-account-1": fusion()},
                    research_packets_by_opportunity_id={"opp-account-1": packet()},
                    account_risk_contexts={"opp-account-1": account_context()},
                    strategy_validation_reports={"opp-account-1": strategy_validation_report()},
                    pre_trade_council_envelopes={"opp-account-1": council_envelope()},
                )
            item = report.evaluations[0]
            self.assertEqual(item.gate_result.disposition, ResearchDisposition.BLOCKED_BY_PROP_RULES)
            self.assertIn(("prop-rules-feed", "FAILURE_REPORTED"),
                          item.account_risk.rules_source_health_states)

    def test_unregistered_account_source_fails_closed_in_integrated_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite")
            with patch.object(store, "_scan_account_gate_opportunities", return_value=scan()):
                report = store.evaluate_account_research_pipeline(
                    (opportunity(),), now_utc="2026-12-05T00:00:00Z",
                    trigger_confirmations={}, fusion_by_opportunity_id={"opp-account-1": fusion()},
                    research_packets_by_opportunity_id={"opp-account-1": packet()},
                    account_risk_contexts={"opp-account-1": account_context()},
                    strategy_validation_reports={"opp-account-1": strategy_validation_report()},
                    pre_trade_council_envelopes={"opp-account-1": council_envelope()},
                )
            item = report.evaluations[0]
            self.assertEqual(item.gate_result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
            self.assertIn("account_source_registry_or_health_gate_failed", item.gate_result.reasons)
            self.assertIn("account_source_not_registered:account-feed",
                          item.account_risk.source_validation_reasons)
            self.assertEqual(item.account_risk.source_health_states,
                             (("account-feed", "SOURCE_NOT_REGISTERED"),))

    def test_failed_operator_reported_account_source_health_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite")
            register_all_account_sources(store, account_outcome=ObservationOutcome.FAILURE)
            with patch.object(store, "_scan_account_gate_opportunities", return_value=scan()):
                report = store.evaluate_account_research_pipeline(
                    (opportunity(),), now_utc="2026-12-05T00:00:00Z",
                    trigger_confirmations={}, fusion_by_opportunity_id={"opp-account-1": fusion()},
                    research_packets_by_opportunity_id={"opp-account-1": packet()},
                    account_risk_contexts={"opp-account-1": account_context()},
                    strategy_validation_reports={"opp-account-1": strategy_validation_report()},
                    pre_trade_council_envelopes={"opp-account-1": council_envelope()},
                )
            item = report.evaluations[0]
            self.assertEqual(item.gate_result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
            self.assertIn(("account-feed", "FAILURE_REPORTED"),
                          item.account_risk.source_health_states)

    def test_integrated_store_exposes_mandatory_account_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite")
            register_all_account_sources(store)
            with patch.object(store, "_scan_account_gate_opportunities", return_value=scan()):
                report = store.evaluate_account_research_pipeline(
                    (opportunity(),), now_utc="2026-12-05T00:00:00Z",
                    trigger_confirmations={}, fusion_by_opportunity_id={"opp-account-1": fusion()},
                    research_packets_by_opportunity_id={"opp-account-1": packet()},
                    account_risk_contexts={"opp-account-1": account_context()},
                    strategy_validation_reports={"opp-account-1": strategy_validation_report()},
                    pre_trade_council_envelopes={"opp-account-1": council_envelope()},
                )
            self.assertEqual(report.evaluations[0].gate_result.disposition,
                             ResearchDisposition.READY_FOR_HUMAN_REVIEW)
            self.assertFalse(report.execution_allowed)
            self.assertEqual(report.evaluations[0].account_risk.source_revisions,
                             (("account-feed", 1),))
            self.assertEqual(report.evaluations[0].account_risk.source_health_states,
                             (("account-feed", "RECENT_SUCCESS_REPORTED"),))
            self.assertEqual(report.evaluations[0].account_risk.rules_source_revisions,
                             (("prop-rules-feed", 1),))
            self.assertEqual(report.evaluations[0].account_risk.rules_source_health_states,
                             (("prop-rules-feed", "RECENT_SUCCESS_REPORTED"),))
            self.assertTrue(store.verify())


    def test_dynamic_position_size_and_trade_permission_are_reported(self):
        item = run_integrated_account_pipeline(account_context())
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.READY_FOR_HUMAN_REVIEW)
        self.assertEqual(item.account_risk.permission_decision.status, PermissionStatus.APPROVED)
        self.assertAlmostEqual(item.account_risk.maximum_permitted_position_size, 0.85)
        self.assertFalse(item.gate_result.execution_allowed)

    def test_emergency_lock_vetoes_account_trade_permission(self):
        item = run_integrated_account_pipeline(account_context(
            trade_request=account_trade_request(emergency_lock_active=True),
        ))
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.BLOCKED_BY_RISK)
        self.assertEqual(item.account_risk.permission_decision.status, PermissionStatus.EMERGENCY_LOCK)

    def test_unconfirmed_entry_trigger_returns_wait(self):
        item = run_integrated_account_pipeline(account_context(
            trade_request=account_trade_request(trigger_confirmed=False),
        ))
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.WAIT)
        self.assertEqual(item.account_risk.permission_decision.status, PermissionStatus.WAIT)

    def test_invalid_market_data_blocks_account_trade_permission(self):
        item = run_integrated_account_pipeline(account_context(
            trade_request=account_trade_request(source_data_valid=False),
        ))
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertEqual(item.account_risk.permission_decision.status, PermissionStatus.INSUFFICIENT_DATA)

    def test_oversized_request_is_limited_not_auto_executed(self):
        item = run_integrated_account_pipeline(account_context(
            trade_request=account_trade_request(requested_volume=1.0),
        ))
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.READY_FOR_HUMAN_REVIEW)
        self.assertEqual(item.account_risk.permission_decision.status, PermissionStatus.APPROVED_WITH_LIMITS)
        self.assertAlmostEqual(item.account_risk.permission_decision.maximum_volume, 0.85)
        self.assertFalse(item.gate_result.execution_allowed)

    def test_trade_volume_off_step_fails_closed(self):
        from dataclasses import replace
        request = account_trade_request()
        malformed = replace(request, proposal=replace(request.proposal, requested_volume=0.105))
        item = run_integrated_account_pipeline(account_context(trade_request=malformed))
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("account_survival_input_invalid", item.gate_result.reasons)

    def test_position_sizing_cost_mismatch_fails_closed(self):
        from dataclasses import replace
        request = account_trade_request()
        malformed = replace(request, sizing=replace(request.sizing, spread_cost_per_lot=3.5))
        item = run_integrated_account_pipeline(account_context(trade_request=malformed))
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("account_survival_input_invalid", item.gate_result.reasons)

    def test_missing_trade_request_fails_closed_in_strict_path(self):
        item = run_integrated_account_pipeline(account_context(include_trade_request=False))
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("account_trade_request_missing", item.gate_result.reasons)

    def test_trade_request_instrument_or_order_mismatch_fails_closed(self):
        from dataclasses import replace
        request = account_trade_request()
        mismatched = replace(request, proposal=replace(request.proposal, instrument_id="GBPUSD"))
        item = run_integrated_account_pipeline(account_context(trade_request=mismatched))
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("account_trade_request_not_pinned_to_opportunity", item.gate_result.reasons)

    def test_strategy_validation_report_is_required_and_hash_pinned(self):
        missing = evaluate_research_pipeline(
            scan(), (opportunity(),), fusion_by_opportunity_id={"opp-account-1": fusion()},
            research_packets_by_opportunity_id={"opp-account-1": packet()},
            account_risk_contexts={"opp-account-1": account_context()},
            require_account_context=True, strategy_validation_reports={},
            require_strategy_validation=True,
            pre_trade_council_envelopes={"opp-account-1": council_envelope()},
            require_pre_trade_council=True,
        ).evaluations[0]
        self.assertEqual(missing.gate_result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("strategy_validation_report_missing", missing.gate_result.reasons)

        report = strategy_validation_report()
        mismatch = evaluate_research_pipeline(
            scan(), (opportunity(),), fusion_by_opportunity_id={"opp-account-1": fusion()},
            research_packets_by_opportunity_id={
                "opp-account-1": packet(strategy_validation_hash="f" * 64)
            },
            account_risk_contexts={"opp-account-1": account_context()},
            require_account_context=True,
            strategy_validation_reports={"opp-account-1": report},
            require_strategy_validation=True,
            pre_trade_council_envelopes={"opp-account-1": council_envelope()},
            require_pre_trade_council=True,
        ).evaluations[0]
        self.assertEqual(mismatch.gate_result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("research_packet_not_pinned_to_strategy_validation_report",
                      mismatch.gate_result.reasons)

    def test_modified_strategy_validation_report_fails_integrity_check(self):
        from dataclasses import replace
        report = replace(strategy_validation_report(), reasons=("forged_reason",))
        result = evaluate_research_pipeline(
            scan(), (opportunity(),), fusion_by_opportunity_id={"opp-account-1": fusion()},
            research_packets_by_opportunity_id={"opp-account-1": packet()},
            account_risk_contexts={"opp-account-1": account_context()},
            require_account_context=True,
            strategy_validation_reports={"opp-account-1": report},
            require_strategy_validation=True,
            pre_trade_council_envelopes={"opp-account-1": council_envelope()},
            require_pre_trade_council=True,
        ).evaluations[0]
        self.assertEqual(result.gate_result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("strategy_validation_report_integrity_invalid", result.gate_result.reasons)

    def test_pre_trade_council_is_required_and_pinned_to_market_evidence(self):
        missing = evaluate_research_pipeline(
            scan(), (opportunity(),), fusion_by_opportunity_id={"opp-account-1": fusion()},
            research_packets_by_opportunity_id={"opp-account-1": packet()},
            account_risk_contexts={"opp-account-1": account_context()},
            require_account_context=True,
            strategy_validation_reports={"opp-account-1": strategy_validation_report()},
            require_strategy_validation=True,
            pre_trade_council_envelopes={}, require_pre_trade_council=True,
        ).evaluations[0]
        self.assertEqual(missing.gate_result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("pre_trade_council_envelope_missing", missing.gate_result.reasons)

        mismatch = evaluate_research_pipeline(
            scan(), (opportunity(),), fusion_by_opportunity_id={"opp-account-1": fusion()},
            research_packets_by_opportunity_id={
                "opp-account-1": packet(pre_trade_council_hash="f" * 64)
            },
            account_risk_contexts={"opp-account-1": account_context()},
            require_account_context=True,
            strategy_validation_reports={"opp-account-1": strategy_validation_report()},
            require_strategy_validation=True,
            pre_trade_council_envelopes={"opp-account-1": council_envelope()},
            require_pre_trade_council=True,
        ).evaluations[0]
        self.assertEqual(mismatch.gate_result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("pre_trade_council_not_pinned_to_opportunity_evidence",
                      mismatch.gate_result.reasons)

    def test_modified_pre_trade_council_envelope_fails_closed(self):
        from dataclasses import replace
        altered = replace(council_envelope(), report_hash="f" * 64)
        result = evaluate_research_pipeline(
            scan(), (opportunity(),), fusion_by_opportunity_id={"opp-account-1": fusion()},
            research_packets_by_opportunity_id={"opp-account-1": packet()},
            account_risk_contexts={"opp-account-1": account_context()},
            require_account_context=True,
            strategy_validation_reports={"opp-account-1": strategy_validation_report()},
            require_strategy_validation=True,
            pre_trade_council_envelopes={"opp-account-1": altered},
            require_pre_trade_council=True,
        ).evaluations[0]
        self.assertEqual(result.gate_result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("pre_trade_council_envelope_integrity_invalid", result.gate_result.reasons)

    def test_account_guard_lineage_rejects_changed_account_source_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "lineage.sqlite")
            account = {
                "source_ids": ["account-feed"],
                "source_revisions": [["account-feed", 1]],
                "source_health_states": [["account-feed", "RECENT_SUCCESS_REPORTED"]],
                "rules_source_ids": ["prop-rules-feed"],
                "rules_source_revisions": [["prop-rules-feed", 1]],
                "rules_source_health_states": [["prop-rules-feed", "RECENT_SUCCESS_REPORTED"]],
            }
            with patch.object(
                store, "gfimac_snapshot_details",
                return_value=(None,
                    {"account-feed": "RECENT_SUCCESS_REPORTED",
                     "prop-rules-feed": "RECENT_SUCCESS_REPORTED"},
                    {"account-feed": 2, "prop-rules-feed": 1}),
            ):
                with self.assertRaisesRegex(
                    IntegratedStoreError, "account_guard_account_source_revision_changed"
                ):
                    store._validate_account_source_lineage_at(
                        account, valid_at_utc="2026-12-05T00:00:10Z"
                    )

    def test_account_guard_lineage_rejects_changed_prop_rules_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "lineage.sqlite")
            account = {
                "source_ids": ["account-feed"],
                "source_revisions": [["account-feed", 1]],
                "source_health_states": [["account-feed", "RECENT_SUCCESS_REPORTED"]],
                "rules_source_ids": ["prop-rules-feed"],
                "rules_source_revisions": [["prop-rules-feed", 1]],
                "rules_source_health_states": [["prop-rules-feed", "RECENT_SUCCESS_REPORTED"]],
            }
            with patch.object(
                store, "gfimac_snapshot_details",
                return_value=(None,
                    {"account-feed": "RECENT_SUCCESS_REPORTED",
                     "prop-rules-feed": "RECENT_SUCCESS_REPORTED"},
                    {"account-feed": 1, "prop-rules-feed": 2}),
            ):
                with self.assertRaisesRegex(
                    Exception, "account_guard_rules_source_revision_changed"
                ):
                    store._validate_account_source_lineage_at(
                        account, valid_at_utc="2026-12-05T00:00:10Z"
                    )

    def test_account_guard_lineage_rejects_stale_source_health_at_finalization(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "lineage.sqlite")
            account = {
                "source_ids": ["account-feed"],
                "source_revisions": [["account-feed", 1]],
                "source_health_states": [["account-feed", "RECENT_SUCCESS_REPORTED"]],
                "rules_source_ids": ["prop-rules-feed"],
                "rules_source_revisions": [["prop-rules-feed", 1]],
                "rules_source_health_states": [["prop-rules-feed", "RECENT_SUCCESS_REPORTED"]],
            }
            with patch.object(
                store, "gfimac_snapshot_details",
                return_value=(None,
                    {"account-feed": "RECENT_SUCCESS_REPORTED",
                     "prop-rules-feed": "STALE"},
                    {"account-feed": 1, "prop-rules-feed": 1}),
            ):
                with self.assertRaisesRegex(
                    Exception, "account_guard_rules_source_health_not_current"
                ):
                    store._validate_account_source_lineage_at(
                        account, valid_at_utc="2026-12-05T00:00:10Z"
                    )

    def test_account_research_report_persists_atomically_and_idempotently(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite")
            register_all_account_sources(store)
            with patch.object(store, "_scan_account_gate_opportunities", return_value=scan()):
                report = store.evaluate_account_research_pipeline(
                    (opportunity(),), now_utc="2026-12-05T00:00:00Z",
                    trigger_confirmations={}, fusion_by_opportunity_id={"opp-account-1": fusion()},
                    research_packets_by_opportunity_id={"opp-account-1": packet()},
                    account_risk_contexts={"opp-account-1": account_context()},
                    strategy_validation_reports={"opp-account-1": strategy_validation_report()},
                    pre_trade_council_envelopes={"opp-account-1": council_envelope()},
                )
            first = store.persist_account_research_report(
                report, actor_ref="test-operator",
                recorded_at_utc="2026-12-05T00:00:06Z",
                event_id="account-research-run-1",
                idempotency_key="account-research-run-1",
            )
            repeated = store.persist_account_research_report(
                report, actor_ref="test-operator",
                recorded_at_utc="2026-12-05T00:00:06Z",
                event_id="account-research-run-1",
                idempotency_key="account-research-run-1",
            )
            self.assertEqual(first.event_hash, repeated.event_hash)
            self.assertEqual(store.phase3.count, 1)
            self.assertTrue(store.verify())
            stored = store.phase3.list_events(limit=10)[0]
            self.assertEqual(stored.event_type, "account_guard_decision")
            self.assertEqual(stored.payload["evaluation_count"], 1)
            saved = stored.payload["evaluations"][0]
            self.assertEqual(saved["account_risk"]["source_ids"], ["account-feed"])
            self.assertEqual(saved["account_risk"]["evidence_ids"], ["account-snapshot-evidence-1"])
            self.assertEqual(saved["account_risk"]["source_revisions"], [["account-feed", 1]])
            self.assertEqual(saved["account_risk"]["source_health_states"],
                             [["account-feed", "RECENT_SUCCESS_REPORTED"]])
            self.assertEqual(saved["strategy_validation"]["report_hash"],
                             strategy_validation_report().report_hash)
            self.assertEqual(saved["pre_trade_council"]["report_hash"],
                             council_envelope().report_hash)
            self.assertEqual(saved["account_risk"]["permission_decision"]["status"], "APPROVED")
            self.assertEqual(saved["account_risk"]["rules_source_revisions"],
                             [["prop-rules-feed", 1]])
            self.assertEqual(saved["account_risk"]["rules_source_health_states"],
                             [["prop-rules-feed", "RECENT_SUCCESS_REPORTED"]])
            self.assertAlmostEqual(
                saved["account_risk"]["maximum_permitted_position_size"], 0.85,
            )
            self.assertFalse(saved["execution_allowed"])

    def test_fail_closed_missing_account_evidence_is_still_auditable(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite")
            register_all_account_sources(store)
            with patch.object(store, "_scan_account_gate_opportunities", return_value=scan()):
                report = store.evaluate_account_research_pipeline(
                    (opportunity(),), now_utc="2026-12-05T00:00:00Z",
                    trigger_confirmations={}, fusion_by_opportunity_id={"opp-account-1": fusion()},
                    research_packets_by_opportunity_id={"opp-account-1": packet()},
                    account_risk_contexts={"opp-account-1": account_context(dataset_hash="invalid")},
                    strategy_validation_reports={"opp-account-1": strategy_validation_report()},
                    pre_trade_council_envelopes={"opp-account-1": council_envelope()},
                )
            event = store.persist_account_research_report(
                report, actor_ref="test-operator",
                recorded_at_utc="2026-12-05T00:00:06Z",
                event_id="account-research-failed-1",
                idempotency_key="account-research-failed-1",
            )
            saved = event.payload["evaluations"][0]
            self.assertEqual(saved["research_disposition"], "INSUFFICIENT_DATA")
            self.assertIsNone(saved["account_risk"]["twin"])
            self.assertTrue(store.verify())

    def test_account_research_persistence_rejects_non_account_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite")
            report = evaluate_research_pipeline(
                scan(), (opportunity(),), fusion_by_opportunity_id={"opp-account-1": fusion()},
                research_packets_by_opportunity_id={"opp-account-1": packet()},
            )
            with self.assertRaisesRegex(ValueError, "account_risk_evaluation_required"):
                store.persist_account_research_report(
                    report, actor_ref="test", recorded_at_utc="2026-12-05T00:00:06Z",
                    event_id="no-account-context", idempotency_key="no-account-context",
                )
            self.assertEqual(store.phase3.count, 0)


if __name__ == "__main__":
    unittest.main()
