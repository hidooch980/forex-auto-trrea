import unittest

from mgx.capability_adapters import MarketResearchContext, build_market_capabilities, build_mgx_capabilities
from mgx.orchestrator import CanonicalState, MGXCore, ResearchRequest
from mgx.portfolio_risk_guard import PortfolioLimits, PortfolioSnapshot, Position, TradeIntent
from mgx.risk_behavior_guard import AccountRisk, BehaviorMetrics, RiskLimits, TradeProposal
from mgx.risk_capability_adapters import RiskResearchContext, build_risk_capabilities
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


def request(context=None):
    return ResearchRequest(
        "risk-req", "EURUSD", "H01", ASOF,
        required_departments=("D10", "D12"),
        minimum_evidence_packets=2,
        risk_context=context,
    )


class RiskCapabilityAdapterTests(unittest.TestCase):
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

    def test_single_registry_contains_market_and_both_risk_capabilities(self):
        core = MGXCore(build_mgx_capabilities())
        self.assertEqual(
            core.capability_ids,
            ("behavior_risk_veto", "market_data_quality",
             "news_context", "portfolio_risk_veto"),
        )
        result = core.run_research(request())
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)
        self.assertEqual(
            result.failed_capabilities,
            ("behavior_risk_veto", "market_data_quality",
             "news_context", "portfolio_risk_veto"),
        )


if __name__ == "__main__":
    unittest.main()
