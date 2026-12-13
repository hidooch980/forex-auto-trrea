from __future__ import annotations

from dataclasses import replace
import unittest

from mgx.economic_event_gate import EconomicEventGateReport
from mgx.market_data_quality.quality import QualityReport
from mgx.market_regime import (
    MarketRegimeError, MarketRegimeReport, RegimePolicy, REGIME_TO_SMART_EXIT_REGIME,
    evaluate_regime_gate, to_smart_exit_regime,
)
from mgx.multi_timeframe_confluence import MultiTimeframeBrief
from mgx.smart_exit.src.smart_tpsl import ExitConfig, plan_trade


def regime(label="TRENDING_UP", stability="STABLE"):
    return MarketRegimeReport("CLASSIFIED", label, "UP", 0.7, 3.0, 0.001, 1.0, stability,
                              3, 3, "2026-12-13T12:00:00Z", RegimePolicy(), (), ())


def econ(disposition="PASS_RESEARCH_ONLY", instrument="EURUSD"):
    return EconomicEventGateReport(instrument, "EUR", "USD", "2026-12-13T12:00:00Z",
                                   disposition, (), (), (), None)


def quality(valid=True, stale=False):
    return QualityReport(valid, 100, 0, 0, 0, 0, 0, 0, stale, 0, 0,
                         "2026-12-13T12:00:00Z", 10.0, ())


def mtf(analyzed=2, requested=2, symbol="EURUSD"):
    return MultiTimeframeBrief(symbol, "FX", "SPOT", "2026-12-13T12:00:00Z", (), (), (),
                               requested, analyzed)


def gate(**changes):
    values = dict(economic_event_gate=econ(), data_quality=quality(), multi_timeframe=mtf(),
                  instrument_id="EURUSD")
    report = changes.pop("regime_report", regime())
    values.update(changes)
    return evaluate_regime_gate(report, **values)


class RegimeGateTests(unittest.TestCase):
    def test_clean_evidence_allows_research_only(self):
        decision = gate()
        self.assertEqual((decision.verdict, decision.risk_multiplier, decision.reasons), ("ALLOW", 1.0, ()))
        self.assertEqual(decision.smart_exit_regime, "TREND")
        self.assertEqual(decision.trade_signal, "NO_TRADE")
        self.assertIs(decision.execution_allowed, False)

    def test_economic_event_gate_is_mandatory_and_must_be_clear(self):
        self.assertEqual(gate(economic_event_gate=None).verdict, "BLOCK")
        self.assertIn("economic_event_gate_missing", gate(economic_event_gate=None).reasons)
        blocked = gate(economic_event_gate=econ("BLOCK_HIGH_IMPACT_EVENT"))
        self.assertEqual((blocked.verdict, blocked.risk_multiplier), ("BLOCK", 0.0))
        self.assertIn("economic_event_gate_instrument_mismatch",
                      gate(economic_event_gate=econ(instrument="GBPUSD")).reasons)

    def test_bad_data_quality_blocks(self):
        self.assertIn("data_quality_missing", gate(data_quality=None).reasons)
        self.assertEqual(gate(data_quality=quality(valid=False)).verdict, "BLOCK")
        self.assertEqual(gate(data_quality=quality(stale=True)).verdict, "BLOCK")

    def test_volatile_transition_unstable_or_missing_mtf_reduce(self):
        for kwargs, reason in (
            (dict(regime_report=regime("HIGH_VOLATILITY")), "regime_high_volatility"),
            (dict(regime_report=regime("TRANSITION")), "regime_transition"),
            (dict(regime_report=regime(stability="MIXED")), "regime_stability_mixed"),
            (dict(multi_timeframe=None), "multi_timeframe_missing"),
            (dict(multi_timeframe=mtf(analyzed=1)), "multi_timeframe_incomplete"),
        ):
            with self.subTest(reason=reason):
                decision = gate(**kwargs)
                self.assertEqual((decision.verdict, decision.risk_multiplier), ("REDUCE", 0.5))
                self.assertIn(reason, decision.reasons)

    def test_unclassified_or_authority_claiming_inputs_block(self):
        self.assertEqual(gate(regime_report=None).verdict, "BLOCK")
        self.assertEqual(gate(regime_report=replace(regime(), status="INSUFFICIENT")).verdict, "BLOCK")
        self.assertEqual(gate(regime_report=replace(regime(), execution_allowed=True)).verdict, "BLOCK")
        with self.assertRaises(MarketRegimeError):
            gate(reduce_multiplier=1.0)


class RegimeToSmartExitMappingTests(unittest.TestCase):
    def test_explicit_mapping(self):
        self.assertEqual(REGIME_TO_SMART_EXIT_REGIME, {
            "TRENDING_UP": "TREND", "TRENDING_DOWN": "TREND", "RANGE": "RANGE",
            "TRANSITION": "RANGE", "HIGH_VOLATILITY": "HIGH_VOLATILITY",
        })
        with self.assertRaises(MarketRegimeError):
            to_smart_exit_regime("UNKNOWN")

    def test_mapped_labels_select_smart_exit_take_profit_profiles(self):
        config = ExitConfig()
        expected = {"TREND": config.trend_tp_r, "RANGE": config.range_tp_r,
                    "HIGH_VOLATILITY": config.high_vol_tp_r}
        for label, exit_regime in REGIME_TO_SMART_EXIT_REGIME.items():
            with self.subTest(label=label):
                plan = plan_trade("EURUSD", "BUY", 1.1, 0.001, regime=to_smart_exit_regime(label))
                self.assertEqual(plan["tp_r_multiple"], expected[exit_regime])


if __name__ == "__main__":
    unittest.main()
