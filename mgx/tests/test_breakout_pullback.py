import unittest

from mgx.market_structure import Candle, MarketStructureError
from mgx.breakout_pullback import detect_breakouts, detect_pullbacks, detect_ranges


def candles(highs, lows, closes):
    return tuple(
        Candle(f"2026-01-01T00:{i:02d}:00Z", min(closes[i], (highs[i]+lows[i])/2),
               highs[i], lows[i], closes[i], 100)
        for i in range(len(highs))
    )


class BreakoutPullbackTests(unittest.TestCase):
    def test_fake_breakout_requires_close_back_inside(self):
        rows = candles(
            [10, 10.2, 10.1, 10.3, 10.2, 10.8, 10.4],
            [9.8, 9.9, 9.85, 9.9, 9.8, 10.0, 9.9],
            [10, 10.1, 10.0, 10.2, 10.1, 10.7, 10.2],
        )
        result = detect_breakouts(rows, lookback=5, fake_breakout_window=2)
        event = next(x for x in result if x["index"] == 5)
        self.assertEqual(event["status"], "fake_breakout")
        self.assertFalse(event["is_trade_signal"])

    def test_breakout_then_retest_is_distinguished(self):
        rows = candles(
            [10, 10.2, 10.1, 10.3, 10.2, 10.8, 10.5, 10.7],
            [9.8, 9.9, 9.85, 9.9, 9.8, 10.1, 10.15, 10.2],
            [10, 10.1, 10.0, 10.2, 10.1, 10.7, 10.3, 10.6],
        )
        result = detect_breakouts(rows, lookback=5)
        event = next(x for x in result if x["index"] == 5)
        self.assertEqual(event["status"], "breakout_retest_confirmed")
        pullbacks = detect_pullbacks(rows, lookback=5)
        self.assertTrue(any(x["breakout_index"] == 5 and x["retest_index"] == 6 for x in pullbacks))

    def test_range_requires_compact_width_and_boundary_touches(self):
        rows = candles(
            [10, 10.2, 10.1, 10.3, 10.2, 10.1],
            [9.8, 9.9, 9.85, 9.9, 9.8, 9.9],
            [10, 10.1, 10.0, 10.2, 10.1, 10.0],
        )
        result = detect_ranges(rows, lookback=6, max_width_fraction=0.06, min_touches=2, tolerance_fraction=0.02)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["status"], "inside")
        self.assertFalse(result[0]["is_trade_signal"])

    def test_as_of_cutoff_prevents_future_classification(self):
        rows = candles(
            [10, 10.2, 10.1, 10.3, 10.2, 10.8, 10.4],
            [9.8, 9.9, 9.85, 9.9, 9.8, 10.0, 9.9],
            [10, 10.1, 10.0, 10.2, 10.1, 10.7, 10.2],
        )
        early = detect_breakouts(rows, lookback=5, as_of_index=5, fake_breakout_window=2)
        event = next(x for x in early if x["index"] == 5)
        self.assertEqual(event["status"], "breakout_provisional")
        late = detect_breakouts(rows, lookback=5, fake_breakout_window=2)
        event = next(x for x in late if x["index"] == 5)
        self.assertEqual(event["status"], "fake_breakout")

    def test_invalid_parameters_rejected(self):
        rows = candles([10, 11, 12, 13, 14], [8, 9, 10, 11, 12], [9, 10, 11, 12, 13])
        with self.assertRaises(MarketStructureError):
            detect_ranges(rows, lookback=True)
        with self.assertRaises(MarketStructureError):
            detect_breakouts(rows, fake_breakout_window=0)
        with self.assertRaises(MarketStructureError):
            detect_pullbacks(rows, tolerance_fraction=float("nan"))


if __name__ == "__main__":
    unittest.main()
