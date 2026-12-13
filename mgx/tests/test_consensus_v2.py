from dataclasses import replace
from datetime import datetime, timedelta, timezone
import unittest

from mgx.consensus import ConsensusEngine, FinalAction, ReferenceRiskGate, Side, Stance
from mgx.consensus.execution import ExecutionParams, XAUUSD_REFERENCE_SPEC
from mgx.consensus.model import ConsensusError
from mgx.consensus.v2 import (
    VARIANTS, FilteredConsensusEngine, V2Filters, asia_breakout, filter_reason, h4_trend_state, variant,
)
from mgx.g3_engine_v2 import MIN_TRADES_PER_WINDOW, VARIANTS_TRIED, metrics, split, window_ok
from mgx.tests.test_consensus_engine import real_view, stub_panel

UTC = timezone.utc
SPEC = XAUUSD_REFERENCE_SPEC


class V2VariantsTests(unittest.TestCase):
    def test_three_frozen_variants_counted(self):
        self.assertEqual(len(VARIANTS), 3)
        self.assertEqual(VARIANTS_TRIED, 3)
        self.assertEqual([v.execution.reward_risk for v in VARIANTS], [3.0, 3.0, 2.0])
        self.assertEqual(variant("v2b_rr3_trail_h4_liq_agree7").filters.min_agree, 7)
        for v in VARIANTS:
            v.execution.validate()
            v.filters.validate()
            self.assertEqual((v.execution.breakeven_at_r, v.execution.trail_start_r), (1.0, 1.0))
            self.assertEqual(v.execution.sl_atr_mult, ExecutionParams().sl_atr_mult)

    def test_ladder_allows_equal_breakeven_and_trail_but_not_inverted(self):
        ExecutionParams(breakeven_at_r=1.0, trail_start_r=1.0, reward_risk=3.0).validate()
        with self.assertRaises(ConsensusError):
            ExecutionParams(breakeven_at_r=2.0, trail_start_r=1.5).validate()
        with self.assertRaises(ConsensusError):
            ExecutionParams(breakeven_at_r=1.0, trail_start_r=2.0, reward_risk=2.0).validate()

    def test_unknown_variant_and_bad_filters_rejected(self):
        with self.assertRaises(ConsensusError):
            variant("tuned_after_holdout")
        with self.assertRaises(ConsensusError):
            V2Filters(skip_utc_hours=(24,)).validate()


class V2FilterTests(unittest.TestCase):
    def test_low_liquidity_hour_vetoes(self):
        _, view = real_view(decision=datetime(2026, 3, 10, 22, 0, tzinfo=UTC))
        self.assertEqual(filter_reason(view, Side.LONG, None, V2Filters()), "V2_LOW_LIQUIDITY_HOUR")

    def test_h4_trend_must_match_side(self):
        _, view = real_view()
        state = h4_trend_state(view)
        self.assertIn(state, ("UP", "DOWN", "FLAT"))
        against = Side.SHORT if state == "UP" else Side.LONG
        reason = filter_reason(view, against, None, replace(V2Filters(), skip_utc_hours=(), asia_utc_hours=()))
        self.assertEqual(reason, "V2_AGAINST_OR_FLAT_H4_TREND")

    def test_asia_requires_breakout(self):
        _, view = real_view(decision=datetime(2026, 3, 10, 3, 0, tzinfo=UTC))
        f = replace(V2Filters(), require_h4_trend=False)
        for side in (Side.LONG, Side.SHORT):
            expected = None if asia_breakout(view, side, f.asia_breakout_lookback) else "V2_ASIA_NO_BREAKOUT"
            self.assertEqual(filter_reason(view, side, None, f), expected)
        self.assertFalse(asia_breakout(view, Side.LONG, 10_000))

    def test_agree_threshold_needs_a_consensus(self):
        _, view = real_view()
        self.assertEqual(filter_reason(view, Side.LONG, None, V2Filters(min_agree=7)),
                         "V2_AGREE_BELOW_THRESHOLD")


class FilteredEngineTests(unittest.TestCase):
    def test_v2_only_removes_entries_and_stays_shadow_only(self):
        _, view = real_view()
        for directional, context in ((Stance.LONG, Stance.ENDORSE), (Stance.LONG, Stance.BLOCK)):
            base = ConsensusEngine(ReferenceRiskGate(), stub_panel(directional, context))
            b = base.decide(view, SPEC, 10000.0)
            for v in VARIANTS:
                d = FilteredConsensusEngine(base, v).decide(view, SPEC, 10000.0)
                self.assertFalse(d.execution_allowed)
                self.assertTrue(d.shadow_only)
                if b.action is not FinalAction.SHADOW_WOULD_ENTER:
                    self.assertEqual(d.action, b.action)
                elif d.action is FinalAction.SHADOW_WOULD_ENTER:
                    self.assertEqual(d.plan.side, b.plan.side)
                    stop = d.plan.stop_distance
                    tp = abs(d.plan.exit.take_profit - d.plan.entry_price)
                    self.assertAlmostEqual(tp / stop, v.execution.reward_risk, delta=0.05)
                else:
                    self.assertTrue(d.reason.startswith("V2_") or d.reason.startswith("PLAN_"))


class HarnessTests(unittest.TestCase):
    def _t(self, when, net):
        return {"entry_time_utc": when, "exit_time_utc": when, "net_pnl": net, "exit_reason": "SL"}

    def test_window_criteria(self):
        few = metrics([self._t("2024-01-01T00:00:00Z", 5.0)])
        self.assertIn("trades<%d" % MIN_TRADES_PER_WINDOW, window_ok(few))
        good = metrics([self._t("2024-01-01T00:00:00Z", v) for v in [10.0, -5.0] * 20])
        self.assertEqual(window_ok(good), [])
        bad = metrics([self._t("2024-01-01T00:00:00Z", v) for v in [5.0, -6.0] * 20])
        self.assertIn("pf<1.2", window_ok(bad))
        self.assertIn("expectancy<0", window_ok(bad))

    def test_split_is_by_entry_time_and_exclusive(self):
        parts = split([self._t("2025-05-31T23:45:00Z", 1.0), self._t("2025-06-01T00:00:00Z", 1.0)],
                      ["2025-01-01T00:00:00Z", "2025-06-01T00:00:00Z", "2026-02-06T00:00:00Z"])
        self.assertEqual([len(p) for p in parts], [1, 1])


if __name__ == "__main__":
    unittest.main()
