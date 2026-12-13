import unittest

from mgx.orchestrator import CanonicalState, MGXCore, ResearchRequest
from mgx.strategy_validation import (
    StrategyTradeResult, ValidationPolicy, WalkForwardFold,
)
from mgx.think_tank import DossierStatus
from mgx.validation_capability_adapters import (
    StrategyValidationResearchContext, build_validation_capabilities,
)


ASOF = "2026-12-11T00:00:00Z"


def trade(trade_id, day, *, pnl=20.0):
    entry = f"2026-01-{day:02d}T10:00:00Z"
    exit_time = f"2026-01-{day:02d}T11:00:00Z"
    return StrategyTradeResult(
        trade_id=trade_id,
        strategy_id="strategy-v1",
        instrument_id="EURUSD",
        side="BUY",
        entry_time_utc=entry,
        exit_time_utc=exit_time,
        feature_as_of_utc=f"2026-01-{day:02d}T09:59:00Z",
        pnl_currency="USD",
        gross_pnl=pnl,
        spread_cost=0.5,
        commission_cost=0.5,
        swap_cost=0.2,
        funding_cost=0.2,
        slippage_cost=0.4,
        market_impact_cost=0.2,
        dataset_id="dataset-v1",
        dataset_hash="a" * 64,
        source_ids=("operator-import:mt5-history",),
        evidence_ids=("trade-evidence:" + trade_id,),
    )


def context(**overrides):
    values = dict(
        strategy_id="strategy-v1",
        strategy_version_hash="c" * 64,
        folds=(WalkForwardFold(
            "fold-1",
            (trade("train-1", 1), trade("train-2", 2)),
            (trade("validation-1", 3),),
            (trade("oos-1", 4), trade("oos-2", 5)),
        ),),
        frozen_holdout=(trade("holdout-1", 6), trade("holdout-2", 7)),
        holdout_frozen=True,
        policy=ValidationPolicy(
            minimum_folds=1,
            minimum_training_trades=2,
            minimum_validation_trades=1,
            minimum_oos_trades_per_fold=2,
            minimum_holdout_trades=2,
            base_currency="USD",
            initial_equity=10000,
            maximum_drawdown_pct=10,
            minimum_profit_factor=1,
            minimum_expectancy=0,
        ),
    )
    values.update(overrides)
    return StrategyValidationResearchContext(**values)


def request(validation_context=None):
    return ResearchRequest(
        request_id="d11-test",
        instrument_id="EURUSD",
        hall_id="H01",
        as_of_utc=ASOF,
        required_departments=("D11",),
        minimum_evidence_packets=1,
        strategy_validation_context=validation_context,
    )


class ValidationCapabilityAdapterTests(unittest.TestCase):
    def core(self):
        return MGXCore(build_validation_capabilities())

    def test_valid_walk_forward_and_holdout_enter_single_core(self):
        result = self.core().run_research(request(context()))
        self.assertEqual(result.failed_capabilities, ())
        self.assertEqual(result.dossier.status, DossierStatus.READY_FOR_HUMAN_REVIEW)
        self.assertEqual(result.canonical_state, CanonicalState.WAIT_HUMAN_REVIEW)
        self.assertFalse(result.execution_allowed)
        self.assertIsNone(result.command)
        self.assertIn("D11", result.dossier.departments_covered)

    def test_missing_context_fails_closed(self):
        result = self.core().run_research(request())
        self.assertEqual(result.failed_capabilities, ("strategy_walk_forward_validation",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_unfrozen_holdout_fails_closed(self):
        result = self.core().run_research(request(context(holdout_frozen=False)))
        self.assertEqual(result.failed_capabilities, ("strategy_walk_forward_validation",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_negative_oos_performance_fails_closed(self):
        bad = context(
            folds=(WalkForwardFold(
                "fold-1",
                (trade("train-1", 1), trade("train-2", 2)),
                (trade("validation-1", 3),),
                (trade("oos-1", 4, pnl=-20), trade("oos-2", 5, pnl=-20)),
            ),),
            frozen_holdout=(trade("holdout-1", 6, pnl=-20), trade("holdout-2", 7, pnl=-20)),
        )
        result = self.core().run_research(request(bad))
        self.assertEqual(result.failed_capabilities, ("strategy_walk_forward_validation",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_report_lineage_is_preserved_in_dossier(self):
        result = self.core().run_research(request(context()))
        lineage = result.dossier.packet_lineage[0]
        self.assertEqual(lineage.department_id, "D11")
        self.assertIn("operator-import:mt5-history", lineage.source_ids)
        self.assertTrue(any(item.startswith("report:") for item in lineage.evidence_ids))
        self.assertTrue(any(item.startswith("dataset-manifest:") for item in lineage.evidence_ids))

    def test_adapter_is_research_only(self):
        packet = build_validation_capabilities()[0].run(request(context()))
        self.assertEqual(packet.stance.value, "NO_VIEW")
        self.assertEqual(packet.quality_status, "PASS")
        self.assertIn("execution_authority_not_granted", packet.limitations)


if __name__ == "__main__":
    unittest.main()
