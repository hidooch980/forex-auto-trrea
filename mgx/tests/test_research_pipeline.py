from __future__ import annotations

import unittest

from mgx.financial_intelligence_architecture import (
    ResearchDisposition, ResearchPacket,
)
from mgx.gfimac import FusionResult
from mgx.mieds import (
    DataVerdict, Evidence, MarketKind, Opportunity, OpportunityScanItem,
    OpportunityScanReport, OpportunityScore,
)
from mgx.research_pipeline import evaluate_research_pipeline
from mgx.portfolio_currency_exposure import (
    CurrencyExposure, PortfolioCurrencyExposureReport,
)
from mgx.currency_exposure_risk import (
    CurrencyExposureLimit, CurrencyExposurePolicy,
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
        "ev-1", "price", "reviewed market evidence", ("feed-a",),
        "2026-12-05T00:00:00Z", "M5", DataVerdict.PASS,
    )
    return Opportunity(
        "opp-1", "EURUSD", MarketKind.SPOT_FX, "BUY", "strategy-v1",
        "BREAKOUT", "2026-12-05T00:00:00Z", DataVerdict.PASS, None,
        OpportunityScore(90.0, "UNVALIDATED_BASELINE", ()),
        (evidence,), (), ("close below invalidation",), "BULLISH", "M5",
        "LOW", "GOOD", "APPROVED", "NOT_APPLICABLE",
    )


def scan(*, disposition="CANDIDATE_FOR_HUMAN_REVIEW"):
    item = OpportunityScanItem("opp-1", disposition, "test", 90.0)
    return OpportunityScanReport((item,), (), (), (), (), ())


def fusion(*, status="VALID", conflicts=(), warnings=(), rejected=()):
    return FusionResult(
        ("record-1",), tuple(warnings), tuple(rejected), tuple(conflicts),
        status, "a" * 64,
    )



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


def council_envelope():
    proposal = TradeProposal(
        proposal_id="opp-1", instrument_id="EURUSD", hall_id="H01",
        side=TradeSide.BUY, timeframe="M5",
        as_of_utc="2026-12-05T00:00:00Z",
        expires_at_utc="2026-12-05T00:10:00Z",
        dataset_id="dataset-market-1", source_ids=("feed-a",),
        evidence_ids=("ev-1",), data_quality_status="PASS",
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
    values = {
        "packet_id": "packet-1",
        "instrument_id": "EURUSD",
        "timeframe": "M5",
        "as_of_utc": "2026-12-05T00:00:00Z",
        "source_ids": ("feed-a",),
        "evidence_ids": ("ev-1",),
        "dataset_hash": "a" * 64,
        "data_quality": "PASS",
        "cost_model_complete": True,
        "strategy_validation": "PASS",
        "risk_disposition": "PASS",
        "independent_risk_reviewer_id": "risk-reviewer",
        "proposer_identity_id": "researcher",
        "adversarial_review_complete": True,
        "strategy_validation_hash": strategy_validation_report().report_hash,
        "pre_trade_council_hash": council_envelope().report_hash,
    }
    values.update(changes)
    return ResearchPacket(**values)


def currency_exposure_report(*, net="50", gross="60", as_of="2026-12-05T00:00:00Z"):
    return PortfolioCurrencyExposureReport(
        as_of_utc=as_of, position_count=1,
        exposures=(CurrencyExposure("EUR", net, gross, net, "0"),),
        instrument_ids=("EURUSD",), source_ids=("mt5-local-snapshot",),
        reasons=("test_fixture",),
    )


def currency_exposure_policy():
    return CurrencyExposurePolicy(
        policy_id="policy-eur-v1", version="1",
        source_ref="operator-approved-local-policy",
        approved_by="risk-owner",
        created_at_utc="2026-12-04T00:00:00Z",
        limits=(CurrencyExposureLimit("EUR", "100", "1000"),),
    )


class ResearchPipelineTests(unittest.TestCase):
    def evaluate_with_currency_gate(self, *, report=None, policy=None, evaluated_at="2026-12-05T00:00:30Z"):
        return evaluate_research_pipeline(
            scan(), (opportunity(),),
            fusion_by_opportunity_id={"opp-1": fusion()},
            research_packets_by_opportunity_id={"opp-1": packet()},
            strategy_validation_reports={"opp-1": strategy_validation_report()},
            require_strategy_validation=True,
            pre_trade_council_envelopes={"opp-1": council_envelope()},
            require_pre_trade_council=True,
            currency_exposure_reports_by_opportunity_id={} if report is None else {"opp-1": report},
            currency_exposure_policies_by_opportunity_id={} if policy is None else {"opp-1": policy},
            currency_exposure_evaluated_at_utc=evaluated_at,
            require_currency_exposure_gate=True,
        )
    def evaluate(self, *, candidate=None, fusion_result=None, research_packet=None):
        return evaluate_research_pipeline(
            scan(), (opportunity(),),
            fusion_by_opportunity_id={} if fusion_result is None else {"opp-1": fusion_result},
            research_packets_by_opportunity_id={} if research_packet is None else {"opp-1": research_packet},
            strategy_validation_reports={"opp-1": strategy_validation_report()},
            require_strategy_validation=True,
            pre_trade_council_envelopes={"opp-1": council_envelope()},
            require_pre_trade_council=True,
        ).evaluations[0].gate_result

    def test_currency_exposure_gate_missing_report_fails_closed(self):
        report = self.evaluate_with_currency_gate(policy=currency_exposure_policy())
        self.assertEqual(
            report.evaluations[0].gate_result.disposition,
            ResearchDisposition.INSUFFICIENT_DATA,
        )
        self.assertIn(
            "currency_exposure_report_or_policy_missing",
            report.evaluations[0].gate_result.reasons,
        )

    def test_currency_exposure_limit_breach_vetoes_candidate(self):
        report = self.evaluate_with_currency_gate(
            report=currency_exposure_report(net="150", gross="150"),
            policy=currency_exposure_policy(),
        )
        item = report.evaluations[0]
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.BLOCKED_BY_RISK)
        self.assertIn("currency_exposure_limit_blocked", item.gate_result.reasons[0])
        self.assertEqual(item.currency_exposure_risk.status, "BLOCKED")
        self.assertFalse(report.execution_allowed)

    def test_currency_exposure_pass_allows_only_human_review(self):
        report = self.evaluate_with_currency_gate(
            report=currency_exposure_report(),
            policy=currency_exposure_policy(),
        )
        item = report.evaluations[0]
        self.assertEqual(item.gate_result.disposition, ResearchDisposition.READY_FOR_HUMAN_REVIEW)
        self.assertEqual(item.currency_exposure_risk.status, "PASS")
        self.assertTrue(report.human_approval_required)
        self.assertFalse(report.execution_allowed)

    def test_currency_exposure_stale_report_returns_wait(self):
        report = self.evaluate_with_currency_gate(
            report=currency_exposure_report(as_of="2026-12-04T23:00:00Z"),
            policy=currency_exposure_policy(),
            evaluated_at="2026-12-05T00:00:30Z",
        )
        self.assertEqual(report.evaluations[0].gate_result.disposition, ResearchDisposition.WAIT)
        self.assertEqual(report.evaluations[0].currency_exposure_risk.status, "STALE")

    def test_currency_exposure_gate_requires_explicit_complete_inputs(self):
        with self.assertRaisesRegex(ValueError, "currency_exposure_gate_inputs_required"):
            evaluate_research_pipeline(
                scan(), (opportunity(),),
                fusion_by_opportunity_id={"opp-1": fusion()},
                research_packets_by_opportunity_id={"opp-1": packet()},
                require_currency_exposure_gate=True,
            )

    def test_clean_candidate_reaches_human_review_only(self):
        result = self.evaluate(fusion_result=fusion(), research_packet=packet())
        self.assertEqual(result.disposition, ResearchDisposition.READY_FOR_HUMAN_REVIEW)
        self.assertTrue(result.human_approval_required)
        self.assertFalse(result.execution_allowed)

    def test_strategy_and_council_gates_must_be_explicitly_enabled(self):
        report = evaluate_research_pipeline(
            scan(), (opportunity(),),
            fusion_by_opportunity_id={"opp-1": fusion()},
            research_packets_by_opportunity_id={"opp-1": packet()},
        )
        self.assertEqual(
            report.evaluations[0].gate_result.disposition,
            ResearchDisposition.INSUFFICIENT_DATA,
        )
        self.assertIn(
            "strategy_validation_gate_not_enabled",
            report.evaluations[0].gate_result.reasons,
        )

    def test_missing_strategy_report_fails_closed_when_required(self):
        report = evaluate_research_pipeline(
            scan(), (opportunity(),),
            fusion_by_opportunity_id={"opp-1": fusion()},
            research_packets_by_opportunity_id={"opp-1": packet()},
            require_strategy_validation=True,
            strategy_validation_reports={},
            require_pre_trade_council=True,
            pre_trade_council_envelopes={"opp-1": council_envelope()},
        )
        self.assertEqual(
            report.evaluations[0].gate_result.disposition,
            ResearchDisposition.INSUFFICIENT_DATA,
        )
        self.assertIn(
            "strategy_validation_report_missing",
            report.evaluations[0].gate_result.reasons,
        )

    def test_missing_council_report_fails_closed_when_required(self):
        report = evaluate_research_pipeline(
            scan(), (opportunity(),),
            fusion_by_opportunity_id={"opp-1": fusion()},
            research_packets_by_opportunity_id={"opp-1": packet()},
            require_strategy_validation=True,
            strategy_validation_reports={"opp-1": strategy_validation_report()},
            require_pre_trade_council=True,
            pre_trade_council_envelopes={},
        )
        self.assertEqual(
            report.evaluations[0].gate_result.disposition,
            ResearchDisposition.INSUFFICIENT_DATA,
        )
        self.assertIn(
            "pre_trade_council_envelope_missing",
            report.evaluations[0].gate_result.reasons,
        )

    def test_missing_fusion_fails_closed(self):
        result = self.evaluate(research_packet=packet())
        self.assertEqual(result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("gfimac_fusion_result_missing", result.reasons)

    def test_missing_research_packet_fails_closed(self):
        result = self.evaluate(fusion_result=fusion())
        self.assertEqual(result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("research_packet_missing", result.reasons)

    def test_gfimac_conflict_forces_no_trade(self):
        result = self.evaluate(
            fusion_result=fusion(status="CONFLICTED", conflicts=(object(),)),
            research_packet=packet(),
        )
        self.assertEqual(result.disposition, ResearchDisposition.CONFLICTED_NO_TRADE)

    def test_gfimac_warning_or_rejected_record_cannot_pass(self):
        warning = self.evaluate(
            fusion_result=fusion(status="VALID_WITH_WARNINGS", warnings=("record-2",)),
            research_packet=packet(),
        )
        rejected = self.evaluate(
            fusion_result=fusion(rejected=("record-2",)),
            research_packet=packet(),
        )
        self.assertEqual(warning.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertEqual(rejected.disposition, ResearchDisposition.INSUFFICIENT_DATA)

    def test_packet_must_match_exact_instrument_time_and_evidence_hash(self):
        for changed in (
            {"instrument_id": "GBPUSD"},
            {"timeframe": "H1"},
            {"as_of_utc": "2026-12-05T00:01:00Z"},
            {"source_ids": ("other-feed",)},
            {"evidence_ids": ("other-evidence",)},
            {"dataset_hash": "b" * 64},
        ):
            with self.subTest(changed=changed):
                result = self.evaluate(fusion_result=fusion(), research_packet=packet(**changed))
                self.assertEqual(result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
                self.assertIn("research_packet_not_pinned_to_opportunity_evidence", result.reasons)

    def test_malformed_packet_identity_collections_fail_closed_without_type_error(self):
        for changed in (
            {"source_ids": ["feed-a"]},
            {"source_ids": ({"unhashable": "value"},)},
            {"evidence_ids": ["ev-1"]},
            {"evidence_ids": ({"unhashable": "value"},)},
        ):
            with self.subTest(changed=changed):
                result = self.evaluate(fusion_result=fusion(), research_packet=packet(**changed))
                self.assertEqual(result.disposition, ResearchDisposition.INSUFFICIENT_DATA)

    def test_financial_gate_risk_veto_remains_authoritative(self):
        result = self.evaluate(
            fusion_result=fusion(),
            research_packet=packet(risk_disposition="BLOCK"),
        )
        self.assertEqual(result.disposition, ResearchDisposition.BLOCKED_BY_RISK)
        self.assertFalse(result.execution_allowed)

    def test_non_candidate_is_not_promoted_to_financial_gate(self):
        report = evaluate_research_pipeline(
            scan(disposition="WAIT"), (opportunity(),),
            fusion_by_opportunity_id={"opp-1": fusion()},
            research_packets_by_opportunity_id={"opp-1": packet()},
            strategy_validation_reports={"opp-1": strategy_validation_report()},
            require_strategy_validation=True,
            pre_trade_council_envelopes={"opp-1": council_envelope()},
            require_pre_trade_council=True,
        )
        self.assertEqual(report.evaluations, ())
        self.assertFalse(report.execution_allowed)

    def test_duplicate_opportunity_identity_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate_opportunity_id"):
            evaluate_research_pipeline(
                scan(), (opportunity(), opportunity()),
                fusion_by_opportunity_id={"opp-1": fusion()},
                research_packets_by_opportunity_id={"opp-1": packet()},
            )


if __name__ == "__main__":
    unittest.main()
