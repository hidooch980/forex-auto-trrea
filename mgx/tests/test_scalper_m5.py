import importlib.util
import json
import os
import unittest
from pathlib import Path

# The stdlib-only registry suite has no numpy; ci.yml runs this module with numpy
# installed and MGX_REQUIRE_NUMPY=1 so it can never be skipped silently there.
HAS_NUMPY = importlib.util.find_spec("numpy") is not None
if not HAS_NUMPY and os.environ.get("MGX_REQUIRE_NUMPY") == "1":
    raise ImportError("numpy required for scalper_m5 tests")
if HAS_NUMPY:
    import numpy as np

    from mgx.scalper_m5 import SHADOW_ONLY
    from mgx.scalper_m5.sim import Costs, Fill, Risk, Trade, lots_for, metrics, passes, run_portfolio, tick_fill
    from mgx.scalper_m5.strategy import Bars, Signal, atr, load_prereg, orb_signals

PKG = Path(__file__).resolve().parents[1] / "scalper_m5"


@unittest.skipUnless(HAS_NUMPY, "numpy not installed")
class TickFillTest(unittest.TestCase):
    def setUp(self):
        self.t = np.array([0, 1000, 2000, 3000, 4000], dtype=np.int64)

    def test_long_stop_resolved_by_tick_order_with_slippage(self):
        bid = np.array([100.0, 99.0, 98.9, 102.0, 102.0])
        ask = bid + 0.1
        f = tick_fill(self.t, bid, ask, 0, 1, 1.0, 1.0, 60, 5)
        self.assertEqual(f.reason, "SL")
        self.assertAlmostEqual(f.entry, 100.15)
        self.assertEqual(f.exit_time_ms, 1000)  # first tick at/below SL 99.15
        self.assertAlmostEqual(f.exit, 99.0 - 0.05)

    def test_short_target_uses_ask(self):
        bid = np.array([100.0, 99.5, 98.95, 98.0, 98.0])
        ask = bid + 0.1
        f = tick_fill(self.t, bid, ask, 0, -1, 2.0, 1.0, 60, 0)
        self.assertEqual(f.reason, "TP")
        self.assertEqual(f.exit_time_ms, 3000)  # ask 99.05 > TP 99.0, then 98.1
        self.assertAlmostEqual(f.exit, 98.1)

    def test_time_exit_and_no_data(self):
        bid = np.full(5, 100.0)
        f = tick_fill(self.t, bid, bid + 0.1, 0, 1, 5.0, 5.0, 2, 0)
        self.assertEqual(f.reason, "TIME")
        self.assertEqual(f.exit_time_ms, 2000)
        self.assertIsNone(tick_fill(self.t, bid, bid, 10**9, 1, 1, 1, 60, 0))


@unittest.skipUnless(HAS_NUMPY, "numpy not installed")
class RiskAndMetricsTest(unittest.TestCase):
    def test_commission_and_lots(self):
        self.assertAlmostEqual(Costs().commission(1.0, 4000.0), 8.0)
        self.assertAlmostEqual(lots_for(10000, 5.0, Risk()), 0.05)
        self.assertEqual(lots_for(10000, 0, Risk()), 0.0)

    def test_daily_loss_lock_blocks_rest_of_day(self):
        sigs = [Signal("x", i, 86400 + i * 600, 1, 1.0, 1.0, 60) for i in range(10)]
        fill = lambda s: Fill(s.signal_time * 1000, 100.0, s.signal_time * 1000 + 60000, 99.0, "SL")
        trades = run_portfolio(sigs, fill, Costs(0, 0), Risk())
        self.assertEqual(len(trades), 5)  # 0.25 lot then 0.24 lot losses (-25,-24,-24,-24=-97), 5th breaches -1% then lock

    def test_metrics_and_pass_rule(self):
        tr = [Trade("x", 1, 0, 0, 20000, 1, 1, 0.01, 30.0, "TP")] * 20 + [Trade("x", 1, 0, 0, 60000, 1, 1, 0.01, -20.0, "SL")] * 20
        m = metrics(tr)
        self.assertEqual(m["profit_factor"], 1.5)
        self.assertEqual(m["pct_hold_lt_30s"], 50.0)
        th = load_prereg()["pass_thresholds_per_window"]
        self.assertTrue(passes(m, th))
        self.assertFalse(passes(metrics(tr[:10] + tr[20:30]), th))


@unittest.skipUnless(HAS_NUMPY, "numpy not installed")
class SignalAndSafetyTest(unittest.TestCase):
    def test_orb_breakout_long(self):
        n = 40
        t = 10 * 3600 + np.arange(n) * 300 - 20 * 300 + 86400 * 10
        c = np.full(n, 100.0)
        c[25] = 103.0
        b = Bars(t.astype(np.int64), c.copy(), c + 0.5, c - 0.5, c, np.ones(n), np.full(n, 10.0))
        p = load_prereg()
        a = atr(b, 14)
        sig = orb_signals(b, p["strategies"]["orb"], p["filters"], a, np.ones(n))
        self.assertEqual(len(sig), 1)
        self.assertEqual(sig[0].side, 1)
        self.assertEqual(sig[0].bar_index, 25)

    def test_preregistration_thresholds(self):
        th = json.loads((PKG / "preregistration.json").read_text())["pass_thresholds_per_window"]
        self.assertEqual(th, {"profit_factor_min": 1.2, "expectancy_usd_min": 0.0, "max_dd_pct_max": 5.0, "trades_min": 30})

    def test_shadow_only_no_order_path(self):
        self.assertTrue(SHADOW_ONLY)
        for p in PKG.glob("*.py"):
            src = p.read_text()
            # shadow_live.py is the one module allowed to attach (read-only) to a running terminal; its own
            # test (test_scalper_m5_shadow_live) enforces the call allowlist and the absence of any order path.
            for bad in ("MetaTrader5", "order_send", "OrderSend", "https://"):
                if bad == "MetaTrader5" and p.name == "shadow_live.py":
                    continue
                self.assertNotIn(bad, src, p.name)


if __name__ == "__main__":
    unittest.main()
