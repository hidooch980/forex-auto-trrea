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
    }
    values.update(changes)
    return ResearchPacket(**values)


class ResearchPipelineTests(unittest.TestCase):
    def evaluate(self, *, candidate=None, fusion_result=None, research_packet=None):
        return evaluate_research_pipeline(
            scan(), (opportunity(),),
            fusion_by_opportunity_id={} if fusion_result is None else {"opp-1": fusion_result},
            research_packets_by_opportunity_id={} if research_packet is None else {"opp-1": research_packet},
        ).evaluations[0].gate_result

    def test_candidate_without_typed_strategy_and_council_reviews_fails_closed(self):
        result = self.evaluate(fusion_result=fusion(), research_packet=packet())
        self.assertEqual(result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("strategy_validation_gate_not_enabled", result.reasons)

    def test_candidate_cannot_reach_human_review_with_unverified_hash_references(self):
        result = self.evaluate(
            fusion_result=fusion(),
            research_packet=packet(
                strategy_validation_hash="b" * 64,
                pre_trade_council_hash="c" * 64,
            ),
        )
        self.assertEqual(result.disposition, ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("strategy_validation_gate_not_enabled", result.reasons)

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
