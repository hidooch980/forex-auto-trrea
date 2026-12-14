"""Tests for the forward shadow runner: no order path, and tick-for-tick equality with the offline simulator."""
import ast
import importlib.util
import os
import re
import unittest
from pathlib import Path

HAS_NUMPY = importlib.util.find_spec("numpy") is not None
if not HAS_NUMPY and os.environ.get("MGX_REQUIRE_NUMPY") == "1":
    raise ImportError("numpy required for scalper_m5 shadow_live tests")
if HAS_NUMPY:
    import numpy as np

    from mgx.scalper_m5 import shadow_live as sl
    from mgx.scalper_m5.sim import Costs, Risk, run_portfolio, tick_fill
    from mgx.scalper_m5.strategy import Bars, all_signals, load_prereg

SRC_PATH = Path(__file__).resolve().parents[1] / "scalper_m5" / "shadow_live.py"

FORBIDDEN = (
    "order_send", "order_check", "order_calc", "orders_get", "orders_total", "positions_get", "positions_total",
    "history_orders", "history_deals", "symbol_select", "market_book", "login(", "OrderSend", "OrderClose",
    "OrderModify", "PositionClose", "PositionModify", "TRADE_ACTION", "https://", "requests", "urllib", "socket",
)


class NoOrderPathTest(unittest.TestCase):
    """Source-level guard; runs without numpy or MetaTrader5 installed."""

    def setUp(self):
        self.src = SRC_PATH.read_text(encoding="utf-8")

    def test_no_trade_or_state_changing_names_anywhere_in_source(self):
        for bad in FORBIDDEN:
            self.assertNotIn(bad, self.src, bad)

    def test_only_allowlisted_terminal_attributes_are_used(self):
        tree = ast.parse(self.src)
        used = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "mt5":
                used.add(node.attr)
        allow = re.search(r"ALLOWED_MT5_CALLS = frozenset\(\{(.*?)\}\)", self.src, re.S).group(1)
        allowed = set(re.findall(r'"(\w+)"', allow))
        self.assertTrue(used, "no terminal calls found; parser broken?")
        self.assertLessEqual(used, allowed, sorted(used - allowed))
        for must_not in ("order_send", "order_check", "positions_get", "symbol_select", "login"):
            self.assertNotIn(must_not, allowed)

    def test_initialize_attaches_by_path_only(self):
        for node in ast.walk(ast.parse(self.src)):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "initialize":
                self.assertEqual([k.arg for k in node.keywords], ["path"])
                self.assertEqual(len(node.args), 0)

    def test_only_import_of_terminal_module_is_inside_run(self):
        top = [n for n in ast.parse(self.src).body if isinstance(n, (ast.Import, ast.ImportFrom))]
        for n in top:
            names = [a.name for a in n.names] + [getattr(n, "module", "") or ""]
            self.assertFalse(any("MetaTrader5" in x for x in names))


def synth(seed=2, days=16, step_s=4):
    rng = np.random.default_rng(seed)
    d0 = 1_800_000_000 // 86400
    while (d0 + 3) % 7 != 0:
        d0 += 1
    ts = [np.arange(d * 86400, (d + 1) * 86400, step_s) for d in range(d0, d0 + days) if (d + 3) % 7 not in (5, 6)]
    t = np.concatenate(ts).astype(np.int64)
    n = len(t)
    vol = np.repeat(rng.uniform(0.7, 1.5, n // 900 + 1), 900)[:n] * 0.025
    drift = np.zeros(n)
    i = 0
    while i < n:
        i += int(rng.integers(3000, 9000))
        ln, sg = int(rng.integers(120, 360)), rng.choice([-1, 1])
        drift[i:i + ln] = sg * 0.012
        drift[i + ln:i + ln + ln // 2] = -sg * 0.01
    px = 2000 + np.cumsum(rng.normal(0, 1, n) * vol + drift)
    bid = np.round(px, 2)
    ask = np.round(bid + np.round(rng.uniform(0.1, 0.3, n), 2), 2)
    return t * 1000, bid, ask


def bars_from_ticks(t_ms, bid, ask) -> "Bars":
    bt = t_ms // 300000
    u, idx = np.unique(bt, return_index=True)
    ends = np.append(idx[1:], len(bt))
    hi = np.array([bid[a:b].max() for a, b in zip(idx, ends)])
    lo = np.array([bid[a:b].min() for a, b in zip(idx, ends)])
    spread = np.round((ask[ends - 1] - bid[ends - 1]) / 0.01)
    return Bars((u * 300).astype(np.int64), bid[idx], hi, lo, bid[ends - 1], (ends - idx).astype(float), spread)


@unittest.skipUnless(HAS_NUMPY, "numpy not installed")
class ReplayMatchesOfflineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t, cls.bid, cls.ask = synth()
        cls.bars = bars_from_ticks(cls.t, cls.bid, cls.ask)
        cls.prereg = load_prereg()
        cls.sigs = all_signals(cls.bars, cls.prereg)["vwap_mr"]

    def test_synthetic_data_has_signals(self):
        self.assertGreaterEqual(len(self.sigs), 10)

    def _replay(self, slip):
        book = sl.Book("x", slip)
        eng = sl.Engine([book], list(self.sigs))
        for t, b, a in zip(self.t.tolist(), self.bid.tolist(), self.ask.tolist()):
            eng.on_tick(t, b, a)
        return book, eng

    def test_live_engine_equals_offline_tick_simulator(self):
        for slip in (5.0, 10.0):
            book, _ = self._replay(slip)
            fill = lambda s: tick_fill(self.t, self.bid, self.ask, s.signal_time * 1000, s.side, s.stop_dist,
                                       s.target_dist, s.max_hold_s, slip)
            off = run_portfolio(self.sigs, fill, Costs(20.0, slip), Risk())
            self.assertGreaterEqual(len(off), 5)
            n = len(book.trades)
            self.assertGreaterEqual(n, len(off) - 1)  # offline may close a final trade on the last tick of data
            for a, b in zip(book.trades, off):
                self.assertEqual((a.side, a.signal_time, a.entry_time_ms, a.exit_time_ms, a.reason),
                                 (b.side, b.signal_time, b.entry_time_ms, b.exit_time_ms, b.reason))
                self.assertAlmostEqual(a.entry, b.entry, 6)
                self.assertAlmostEqual(a.exit, b.exit, 6)
                self.assertAlmostEqual(a.lots, b.lots, 9)
                self.assertAlmostEqual(a.pnl, b.pnl, 6)

    def test_every_signal_is_logged_with_a_decision(self):
        _, eng = self._replay(5.0)
        sig_events = [e for e in eng.events if e["type"] == "signal"]
        self.assertEqual(len(sig_events), len(self.sigs))
        self.assertTrue(all(e["decisions"]["x"] for e in sig_events))

    def test_signals_are_causal_when_bars_arrive_one_at_a_time(self):
        b = self.bars
        full = {int(b.time[s.bar_index]): s for s in self.sigs}
        seen = 0
        for k in (1700, 2100, 2600, 3000, 3400):
            part = Bars(*(getattr(b, f)[:k] for f in ("time", "open", "high", "low", "close", "tick_volume", "spread_points")))
            got = sl.new_signals(part, self.prereg, int(b.time[k - 60]))
            want = [s for t, s in full.items() if int(b.time[k - 60]) < t <= int(b.time[k - 1])]
            self.assertEqual([(s.signal_time, s.side, round(s.stop_dist, 9)) for s in got],
                             [(s.signal_time, s.side, round(s.stop_dist, 9)) for s in want], k)
            seen += len(want)
        self.assertGreater(seen, 0)


@unittest.skipUnless(HAS_NUMPY, "numpy not installed")
class BookRulesTest(unittest.TestCase):
    def sig(self, t=86400 + 36000, side=1, stop=1.0, tgt=1.0, hold=2700):
        return sl.Signal("vwap_mr", 0, t, side, stop, tgt, hold)

    def test_open_position_blocks_second_signal_and_gap_skips_entry(self):
        b = sl.Book("x", 5.0)
        s = self.sig()
        self.assertEqual(b.decide(s, s.signal_time * 1000, 100.0, 100.2)[0], "TAKEN")
        self.assertEqual(b.decide(self.sig(t=s.signal_time + 300), s.signal_time * 1000 + 300000, 100.0, 100.2)[0], "SKIP_BUSY")
        b2 = sl.Book("y", 5.0)
        self.assertEqual(b2.decide(s, s.signal_time * 1000 + 700000, 100.0, 100.2)[0], "SKIP_NO_TICK_DATA")
        self.assertEqual(sl.Book("z", 5.0).decide(s, s.signal_time * 1000, 100.0, 100.2, allow_entries=False)[0], "SKIP_AFTER_END")

    def test_long_exit_on_bid_and_short_exit_on_ask_with_slippage(self):
        b = sl.Book("x", 5.0)
        s = self.sig()
        t0 = s.signal_time * 1000
        _, o = b.decide(s, t0, 100.0, 100.2)
        self.assertAlmostEqual(o["entry"], 100.25)
        self.assertIsNone(b.step_exit(t0 + 1000, 100.1, 100.3))
        tr = b.step_exit(t0 + 2000, 99.2, 99.4)  # bid <= SL 99.25
        self.assertEqual(tr.reason, "SL")
        self.assertAlmostEqual(tr.exit, 99.2 - 0.05)
        c = sl.Book("c", 5.0)
        _, o = c.decide(self.sig(side=-1), t0, 100.0, 100.2)
        self.assertAlmostEqual(o["entry"], 99.95)
        self.assertEqual(c.step_exit(t0 + 2000, 98.8, 98.9).reason, "TP")  # ask <= TP 98.95

    def test_forward_verdict_rule(self):
        base = {"trades": 40, "profit_factor": 1.25, "expectancy_usd": 1.0, "max_dd_pct": 3.0}
        self.assertEqual(sl.forward_verdict(base), "PASS")
        self.assertEqual(sl.forward_verdict({**base, "profit_factor": 1.1}), "FAIL")
        self.assertEqual(sl.forward_verdict({**base, "max_dd_pct": 5.1}), "FAIL")
        self.assertTrue(sl.forward_verdict({**base, "trades": 29}).startswith("INCONCLUSIVE"))

    def test_state_round_trip(self):
        b = sl.Book("x", 5.0)
        s = self.sig()
        b.decide(s, s.signal_time * 1000, 100.0, 100.2)
        b.step_exit(s.signal_time * 1000 + 1000, 98.0, 98.2)
        r = sl.Book.from_dict(b.to_dict())
        self.assertEqual(r.to_dict(), b.to_dict())


if __name__ == "__main__":
    unittest.main()
