import unittest

from mgx.mieds import (
    DataVerdict, Evidence, MarketKind, Opportunity, OpportunityScore,
    build_entry_map,
)
from mgx.research_opportunity_ranker import (
    REQUIRED_COST_COMPONENTS,
    ResearchRankingContext,
    ResearchRankingError,
    rank_research_opportunities,
)


NOW = "2026-12-05T12:00:00Z"


def opportunity(oid="candidate", *, risk="APPROVED", prop="APPROVED",
                evidence_time="2026-12-05T11:59:00Z"):
    entry = build_entry_map(
        side="BUY", entry_low=1.1, entry_high=1.101, ideal_entry=1.1005,
        trigger_price=1.101, stop_loss=1.099, take_profits=(1.103,),
        transaction_cost_price=0.0001,
        setup_expires_at_utc="2026-12-05T13:00:00Z",
    )
    evidence = Evidence(
        "evidence-" + oid, "price", "persisted source-backed observation",
        ("feed-a",), evidence_time, "M5", DataVerdict.PASS,
    )
    return Opportunity(
        oid, "EURUSD", MarketKind.SPOT_FX, "BUY", "strategy-v1", "BREAKOUT",
        "2026-12-05T11:59:00Z", DataVerdict.PASS, entry,
        OpportunityScore(86.0, "UNVALIDATED_BASELINE", ()),
        (evidence,), (), ("close below invalidation",), "BULLISH", "M5",
        "LOW", "GOOD", risk, prop,
    )


def context(oid="candidate", *, mtf="VALIDATED", news="ASSESSED",
            costs=None, evidence_time="2026-12-05T11:59:00Z"):
    cost_values = {name: 0.1 for name in REQUIRED_COST_COMPONENTS}
    if costs is not None:
        cost_values.update(costs)
    return ResearchRankingContext(
        mtf_status=mtf,
        news_status=news,
        costs=cost_values,
        cost_currency="USD",
        cost_basis="per_standard_lot",
        evidence_observed_at_utc={"evidence-" + oid: evidence_time},
    )


def run(items, contexts, **kwargs):
    return rank_research_opportunities(
        items,
        contexts_by_opportunity=contexts,
        now_utc=NOW,
        trigger_confirmations={item.opportunity_id: True for item in items},
        source_health_state_by_id={"feed-a": "RECENT_SUCCESS_REPORTED"},
        surveillance_state_by_opportunity={
            item.opportunity_id: "RESEARCH_CONTINUE_NO_PATTERN_FLAGGED" for item in items
        },
        **kwargs,
    )


class ResearchOpportunityRankerTests(unittest.TestCase):
    def test_complete_research_context_reaches_human_review_queue_only(self):
        item = opportunity()
        report = run((item,), {"candidate": context()})
        self.assertEqual(
            report.scan.best_opportunities[0].disposition,
            "CANDIDATE_FOR_HUMAN_REVIEW",
        )
        self.assertTrue(report.human_review_required)
        self.assertFalse(report.execution_allowed)

    def test_missing_context_never_enters_ranked_queue(self):
        report = run((opportunity(),), {})
        self.assertEqual(report.scan.best_opportunities, ())
        self.assertEqual(
            report.scan.waiting_for_confirmation[0].reason,
            "research_context_missing",
        )

    def test_missing_cost_component_blocks_ranking(self):
        item = opportunity()
        ctx = context(costs={"swap": None})
        report = run((item,), {"candidate": ctx})
        self.assertEqual(report.scan.best_opportunities, ())
        self.assertEqual(
            report.scan.waiting_for_confirmation[0].reason,
            "transaction_cost_components_incomplete",
        )

    def test_invalid_cost_value_is_rejected_as_bad_input(self):
        item = opportunity()
        ctx = context(costs={"spread": -0.1})
        with self.assertRaisesRegex(ResearchRankingError, "cost_component_invalid"):
            run((item,), {"candidate": ctx})

    def test_unknown_cost_component_is_rejected(self):
        item = opportunity()
        ctx = context(costs={"tax": 0.1})
        with self.assertRaisesRegex(ResearchRankingError, "unknown_cost_components"):
            run((item,), {"candidate": ctx})

    def test_unvalidated_mtf_and_blocked_news_wait(self):
        mtf_report = run((opportunity(),), {"candidate": context(mtf="UNAVAILABLE")})
        self.assertEqual(
            mtf_report.scan.waiting_for_confirmation[0].reason,
            "multi_timeframe_context_not_validated",
        )
        news_report = run((opportunity(),), {"candidate": context(news="NEWS_BLOCKED")})
        self.assertEqual(
            news_report.scan.waiting_for_confirmation[0].reason,
            "news_evidence_blocked",
        )

    def test_unmapped_or_unassessed_news_waits(self):
        report = run((opportunity(),), {"candidate": context(news="UNKNOWN")})
        self.assertEqual(
            report.scan.waiting_for_confirmation[0].reason,
            "news_risk_not_assessed",
        )

    def test_stale_evidence_waits(self):
        item = opportunity()
        ctx = context(evidence_time="2026-12-05T11:00:00Z")
        report = run((item,), {"candidate": ctx}, max_age_seconds=300)
        self.assertEqual(
            report.scan.waiting_for_confirmation[0].reason,
            "research_evidence_stale",
        )

    def test_future_evidence_is_rejected(self):
        item = opportunity()
        ctx = context(evidence_time="2026-12-05T12:00:01Z")
        report = run((item,), {"candidate": ctx})
        self.assertEqual(
            report.scan.rejected_opportunities[0].reason,
            "future_research_evidence",
        )

    def test_risk_or_prop_veto_still_overrides_complete_research_context(self):
        item = opportunity(risk="VETO")
        report = run((item,), {"candidate": context()})
        self.assertEqual(report.scan.best_opportunities, ())
        self.assertEqual(
            report.scan.rejected_opportunities[0].reason,
            "risk_or_prop_veto",
        )

    def test_missing_evidence_timestamp_waits(self):
        item = opportunity()
        ctx = ResearchRankingContext(
            "VALIDATED", "ASSESSED",
            {name: 0.1 for name in REQUIRED_COST_COMPONENTS},
            "USD", "per_standard_lot", {},
        )
        report = run((item,), {"candidate": ctx})
        self.assertEqual(
            report.scan.waiting_for_confirmation[0].reason,
            "evidence_timestamp_missing",
        )

    def test_malformed_news_status_is_rejected(self):
        item = opportunity()
        ctx = context()
        malformed = ResearchRankingContext(
            ctx.mtf_status, ["ASSESSED"], ctx.costs, ctx.cost_currency,
            ctx.cost_basis, ctx.evidence_observed_at_utc,
        )
        with self.assertRaisesRegex(ResearchRankingError, "news_status_must_be_string"):
            run((item,), {"candidate": malformed})

    def test_unrelated_evidence_timestamp_is_rejected(self):
        item = opportunity()
        ctx = context()
        timestamps = dict(ctx.evidence_observed_at_utc)
        timestamps["unrelated-record"] = "2026-12-05T11:59:00Z"
        malformed = ResearchRankingContext(
            ctx.mtf_status, ctx.news_status, ctx.costs, ctx.cost_currency,
            ctx.cost_basis, timestamps,
        )
        with self.assertRaisesRegex(ResearchRankingError, "evidence_timestamp_manifest_mismatch"):
            run((item,), {"candidate": malformed})

    def test_cost_metadata_is_mandatory(self):
        item = opportunity()
        ctx = ResearchRankingContext(
            "VALIDATED", "ASSESSED",
            {name: 0.1 for name in REQUIRED_COST_COMPONENTS},
            "", "per_standard_lot", {"evidence-candidate": "2026-12-05T11:59:00Z"},
        )
        with self.assertRaisesRegex(ResearchRankingError, "cost_currency_and_basis_required"):
            run((item,), {"candidate": ctx})


if __name__ == "__main__":
    unittest.main()
