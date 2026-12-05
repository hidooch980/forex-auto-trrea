import unittest

from mgx.market_structure import Candle, Pivot
from mgx.technical_indicators import (
    TechnicalIndicatorError, calculate_technical_indicators,
)


def candles(count=20, *, volume=10.0, trend=0.25):
    rows = []
    price = 100.0
    for index in range(count):
        opened = price
        close = price + (trend if index % 4 else -0.1)
        high = max(opened, close) + 0.5
        low = min(opened, close) - 0.5
        rows.append(Candle(
            f"2026-12-05T00:{index:02d}:00Z",
            opened, high, low, close, volume,
        ))
        price = close
    return tuple(rows)


class TechnicalIndicatorTests(unittest.TestCase):
    def test_atr_rsi_fibonacci_and_window_vwap_are_finite(self):
        rows = candles()
        pivots = (Pivot("low", 2, 4, rows[2].low), Pivot("high", 12, 14, rows[12].high))
        result = calculate_technical_indicators(rows, pivots)
        self.assertIsNotNone(result.atr)
        self.assertGreater(result.atr, 0)
        self.assertIsNotNone(result.rsi)
        self.assertGreaterEqual(result.rsi, 0)
        self.assertLessEqual(result.rsi, 100)
        self.assertEqual(len(result.fibonacci_levels), 5)
        self.assertIsNotNone(result.cumulative_vwap)
        self.assertEqual(result.volume_status, "CUMULATIVE_WINDOW_VWAP_NOT_SESSION_VWAP")
        self.assertFalse(result.is_trade_signal)

    def test_zero_volume_never_fabricates_vwap(self):
        result = calculate_technical_indicators(candles(volume=0), ())
        self.assertIsNone(result.cumulative_vwap)
        self.assertEqual(result.volume_status, "VOLUME_UNAVAILABLE_OR_ZERO")

    def test_insufficient_history_returns_none_not_fake_values(self):
        result = calculate_technical_indicators(candles(7), ())
        self.assertIsNone(result.atr)
        self.assertIsNone(result.rsi)
        self.assertIsNotNone(result.cumulative_vwap)
        self.assertEqual(result.indicator_status, "PARTIAL")

    def test_rejects_bool_and_out_of_range_periods(self):
        with self.assertRaises(TechnicalIndicatorError):
            calculate_technical_indicators(candles(), (), atr_period=True)
        with self.assertRaises(TechnicalIndicatorError):
            calculate_technical_indicators(candles(), (), rsi_period=501)

    def test_rejects_unconfirmed_or_out_of_range_pivot(self):
        with self.assertRaises(TechnicalIndicatorError):
            calculate_technical_indicators(candles(), (Pivot("high", 2, 30, 101),))

    def test_zero_swing_range_does_not_create_fibonacci_levels(self):
        rows = candles()
        pivots = (Pivot("low", 2, 4, 100), Pivot("high", 12, 14, 100))
        result = calculate_technical_indicators(rows, pivots)
        self.assertEqual(result.fibonacci_levels, ())


if __name__ == "__main__":
    unittest.main()
