import unittest
from datetime import datetime, timedelta, timezone

from mgx.capability_adapters import MarketResearchContext, build_market_capabilities, build_mgx_capabilities
from mgx.orchestrator import CanonicalState, MGXCore, ResearchRequest
from mgx.portfolio_risk_guard import PortfolioLimits, PortfolioSnapshot, Position, TradeIntent
from mgx.risk_behavior_guard import AccountRisk, BehaviorMetrics, RiskLimits, TradeProposal
from mgx.risk_capability_adapters import RiskResearchContext, build_risk_capabilities
from mgx.fundamental_capability_adapters import FundamentalResearchContext
from mgx.think_tank import DossierStatus

ASOF = "2026-12-10T12:00:00Z"


def risk_context(*, veto=False):
    account = AccountRisk(0.0, 0.0, 0.0, 0, 0, False)
    behavior = BehaviorMetrics(0, 120.0, 1.0, 1.0, 10.0, 60.0)
    proposal = TradeProposal(3.0 if veto else 0.1, 2.0, True, True, True, True)
    portfolio = PortfolioSnapshot(10000.0, ())
    trade = TradeIntent(
        "forex", "EURUSD", "long", 1000.0,
        300.0 if veto else 10.0, 100.0, 100000.0, 1.0, True, True,
    )
    return RiskResearchContext(
        account, behavior, proposal, portfolio, trade,
        PortfolioLimits(2.0, 1.0, 3.0, 35.0, 25.0, 5.0, 30.0),
        RiskLimits(3.5 if veto else 0.25, 1.0, 2.0, 5.0, 8, 3, 4, 1.5, 15, 1.25, 1.25),
        "account-snapshot-1", "portfolio-snapshot-1", "behavior-dataset-1",
        "trade-1", "owner-risk-policy", "v1", "local-account-import",
        "local-portfolio-import", "local-behavior-journal", "owner-policy-file",
        ASOF, ASOF, ASOF, 120.0,
    )


def market_context():
    start = datetime(2026, 12, 10, 11, 40, tzinfo=timezone.utc)
    bars = []
    previous = 1.1000
    for index in range(20):
        close = 1.1000 + index * 0.00008 + (0.00012 if index % 2 else -0.00006)
        open_price = previous
        bars.append({
            "time": (start + timedelta(minutes=index)).timestamp(),
            "open": open_price,
            "high": max(open_price, close) + 0.0005,
            "low": min(open_price, close) - 0.0005,
            "close": close,
            "volume": 100 + index,
        })
        previous = close
    return MarketResearchContext(
        market_source_id="operator-import:closed-bars",
        market_dataset_id="bars-fixture-1",
        closed_bars=tuple(bars),
        news_dataset_id="news-fixture-1",
        news_articles=({
            "id": "article-1", "source": "TEST_SOURCE",
            "title": "Central bank publishes statement",
            "summary": "Policy outlook remains uncertain",
            "currencies": ["EUR", "USD"], "impact": "medium",
            "published_at": "2026-12-10T11:50:00+00:00",
        },),
        market_data_max_age_seconds=180,
        expected_interval_seconds=60,
        news_max_age_hours=24,
    )


def fundamental_context():
    return {
        "source_id": "operator-import:official-release",
        "dataset_id": "macro-fixture-1",
        "observations": ({
            "event_id": "TEST-EUR-001",
            "event_name": "Test-only policy release",
            "currency": "EUR",
            "importance": "medium",
            "published_at_utc": "2026-12-10T11:55:00Z",
            "event_time_utc": "2026-12-10T11:50:00Z",
            "actual": 2.5,
            "forecast": 2.4,
            "previous": 2.3,
        },),
    }

def request(context=None):
    return ResearchRequest(
        "risk-req", "EURUSD", "H01", ASOF,
        required_departments=("D10",),
        minimum_evidence_packets=2,
        risk_context=context,
    )

class RiskCapabilityAdapterTests(unittest.TestCase):

    def test_evidence_digest_rejects_non_finite_values(self):
        from mgx.risk_capability_adapters import _digest
        with self.assertRaises(ValueError):
            _digest({"risk_metric": float("nan")})
        with self.assertRaises(ValueError):
            _digest({"risk_metric": float("-inf")})

    def test_boolean_snapshot_age_limit_is_rejected(self):
        context = risk_context()
        invalid = RiskResearchContext(
            **{**context.__dict__, "max_snapshot_age_seconds": True}
        )
        with self.assertRaisesRegex(ValueError, "max_snapshot_age_seconds_invalid"):
            build_risk_capabilities()[0].run(request(invalid))

    def test_both_risk_guards_are_wired_to_one_core(self):
        result = MGXCore(build_risk_capabilities()).run_research(request(risk_context()))
        self.assertEqual(result.failed_capabilities, ())
        self.assertEqual(result.dossier.status, DossierStatus.READY_FOR_HUMAN_REVIEW)
        self.assertEqual(result.canonical_state, CanonicalState.WAIT_HUMAN_REVIEW)
        self.assertFalse(result.execution_allowed)
        self.assertIsNone(result.command)

    def test_portfolio_veto_blocks_central_dossier(self):
        result = MGXCore(build_risk_capabilities()).run_research(
            request(risk_context(veto=True))
        )
        self.assertEqual(result.dossier.status, DossierStatus.BLOCKED_BY_RISK_OR_AUDIT)
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)
        self.assertFalse(result.execution_allowed)

    def test_behavior_veto_blocks_without_portfolio_veto(self):
        context = risk_context()
        behavior = BehaviorMetrics(0, 30.0, 2.0, 1.0, 10.0, 60.0)
        invalid = RiskResearchContext(
            **{**context.__dict__, "behavior_metrics": behavior}
        )
        result = MGXCore(build_risk_capabilities()).run_research(request(invalid))
        self.assertEqual(result.dossier.status, DossierStatus.BLOCKED_BY_RISK_OR_AUDIT)
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)
        self.assertFalse(result.execution_allowed)
        self.assertIn("data_quality_not_pass:risk-req:behavior-risk", result.dossier.governance_flags)
        self.assertNotIn("data_quality_not_pass:risk-req:portfolio-risk", result.dossier.governance_flags)
        self.assertEqual(result.failed_capabilities, ())

    def test_missing_context_fails_closed(self):
        result = MGXCore(build_risk_capabilities()).run_research(request())
        self.assertEqual(
            result.failed_capabilities,
            ("behavior_risk_veto", "portfolio_risk_veto"),
        )
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_stale_snapshot_fails_closed(self):
        context = risk_context()
        stale = RiskResearchContext(
            **{**context.__dict__, "account_as_of_utc": "2026-12-10T11:00:00Z"}
        )
        result = MGXCore(build_risk_capabilities()).run_research(request(stale))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)
        self.assertIn("behavior_risk_veto", result.failed_capabilities)
        self.assertIn("portfolio_risk_veto", result.failed_capabilities)

    def test_no_guard_defaults_are_implicitly_used(self):
        context = risk_context()
        invalid = RiskResearchContext(
            **{**context.__dict__, "portfolio_limits": None}
        )
        result = MGXCore(build_risk_capabilities()).run_research(request(invalid))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)
        self.assertIn("portfolio_risk_veto", result.failed_capabilities)

    def test_mismatched_risk_percentage_and_usd_stop_risk_fail_closed(self):
        context = risk_context()
        invalid = RiskResearchContext(
            **{**context.__dict__,
               "trade_proposal": TradeProposal(0.5, 2.0, True, True, True, True)}
        )
        result = MGXCore(build_risk_capabilities()).run_research(request(invalid))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)
        self.assertEqual(len(result.failed_capabilities), 2)

    def test_boolean_portfolio_limit_is_rejected(self):
        context = risk_context()
        invalid_limits = PortfolioLimits(True, 1.0, 3.0, 35.0, 25.0, 5.0, 30.0)
        invalid = RiskResearchContext(
            **{**context.__dict__, "portfolio_limits": invalid_limits}
        )
        result = MGXCore(build_risk_capabilities()).run_research(request(invalid))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)
        self.assertIn("portfolio_risk_veto", result.failed_capabilities)


    def test_all_seven_capabilities_complete_one_central_dossier(self):
        market = market_context()
        risk = risk_context()
        req = ResearchRequest(
            "full-core-req", "EURUSD", "H01", ASOF,
            required_departments=("D01", "D03", "D05", "D06", "D07", "D10"),
            minimum_evidence_packets=7,
            market_context=market,
            risk_context=risk,
            fundamental_context=FundamentalResearchContext(**fundamental_context()),
        )
        core = MGXCore(tuple(
            binding for binding in build_mgx_capabilities()
            if binding.capability_id in {
                "behavior_risk_veto", "macro_fundamental_context", "market_data_quality",
                "market_structure_research", "news_context", "portfolio_risk_veto",
                "technical_indicator_research",
            }
        ))
        self.assertEqual(
            core.capability_ids,
            ("behavior_risk_veto", "macro_fundamental_context", "market_data_quality",
             "market_structure_research", "news_context",
             "portfolio_risk_veto", "technical_indicator_research"),
        )
        result = core.run_research(req)
        self.assertEqual(result.failed_capabilities, ())
        self.assertEqual(result.dossier.status, DossierStatus.READY_FOR_HUMAN_REVIEW)
        self.assertEqual(result.dossier.packet_count, 7)
        self.assertEqual(result.canonical_state, CanonicalState.WAIT_HUMAN_REVIEW)
        self.assertFalse(result.execution_allowed)
        self.assertIsNone(result.command)

    def test_full_core_risk_veto_overrides_valid_market_and_news(self):
        market = market_context()
        req = ResearchRequest(
            "full-core-veto-req", "EURUSD", "H01", ASOF,
            required_departments=("D01", "D03", "D05", "D06", "D07", "D10"),
            minimum_evidence_packets=7,
            market_context=market,
            risk_context=risk_context(veto=True),
            fundamental_context=__import__("mgx.fundamental_capability_adapters", fromlist=["FundamentalResearchContext"]).FundamentalResearchContext(**fundamental_context()),
        )
        result = MGXCore(tuple(
            binding for binding in build_mgx_capabilities()
            if binding.capability_id in {
                "behavior_risk_veto", "macro_fundamental_context", "market_data_quality",
                "market_structure_research", "news_context", "portfolio_risk_veto",
                "technical_indicator_research",
            }
        )).run_research(req)
        self.assertEqual(result.failed_capabilities, ())
        self.assertEqual(result.dossier.status, DossierStatus.BLOCKED_BY_RISK_OR_AUDIT)
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)
        self.assertFalse(result.execution_allowed)
        self.assertIsNone(result.command)

    def test_behavior_risk_veto_does_not_impersonate_independent_governance_department(self):
        core = MGXCore(build_mgx_capabilities())
        bindings = {item.capability_id: item.department_id for item in build_mgx_capabilities()}
        self.assertEqual(bindings["behavior_risk_veto"], "D10")
        self.assertNotIn("D12", bindings.values())

    def test_single_registry_contains_market_and_both_risk_capabilities(self):
        core = MGXCore(build_mgx_capabilities())
        self.assertEqual(
            core.capability_ids,
            ("behavior_risk_veto", "broker_due_diligence",
             "broker_execution_cost_research", "crypto_asset_identity_and_protocol_research",
             "macro_fundamental_context", "market_data_quality",
             "market_structure_research", "news_context", "portfolio_risk_veto",
             "quantitative_statistical_research", "strategy_walk_forward_validation",
             "technical_indicator_research"),
        )
        result = core.run_research(request())
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)
        self.assertEqual(
            result.failed_capabilities,
            ("behavior_risk_veto", "broker_due_diligence",
             "broker_execution_cost_research", "crypto_asset_identity_and_protocol_research",
             "macro_fundamental_context", "market_data_quality",
             "market_structure_research", "news_context", "portfolio_risk_veto",
             "quantitative_statistical_research", "strategy_walk_forward_validation",
             "technical_indicator_research"),
        )


if __name__ == "__main__":
    unittest.main()
