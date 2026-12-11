import unittest

from mgx.market_structure import Candle
from mgx.market_regime import MarketRegimeError, RegimePolicy, classify_market_regime


def series(mode, count=90):
    rows = []
    price = 100.0
    for i in range(count):
        if mode == "trend":
            price += 0.5
            high, low = price + 0.15, price - 0.15
        elif mode == "range":
            price = 100.0 + (0.8 if i % 2 else -0.8)
            high, low = price + 0.3, price - 0.3
        else:
            price += (2.0 if i % 2 else -2.0)
            high, low = price + 1.2, price - 1.2
        rows.append(Candle(f"2026-01-01T00:{i:02d}:00Z" if i < 60 else f"2026-01-02T00:{i-60:02d}:00Z",
                           price, high, low, price, 100))
    return tuple(rows)


class MarketRegimeTests(unittest.TestCase):
    def test_persistent_direction_is_trending(self):
        report = classify_market_regime(series("trend"))
        self.assertEqual(report.regime, "TRENDING_UP")
        self.assertFalse(report.execution_allowed)

    def test_compact_oscillation_is_range(self):
        report = classify_market_regime(series("range"))
        self.assertEqual(report.regime, "RANGE")

    def test_as_of_cutoff_excludes_later_bars(self):
        rows = series("trend")
        early = classify_market_regime(rows, as_of_index=59)
        later = classify_market_regime(rows, as_of_index=89)
        self.assertEqual(early.as_of_timestamp_utc, rows[59].timestamp_utc)
        self.assertEqual(later.as_of_timestamp_utc, rows[89].timestamp_utc)

    def test_invalid_policy_and_cutoff_rejected(self):
        with self.assertRaises(MarketRegimeError):
            classify_market_regime(series("trend"), policy=RegimePolicy(lookback=True))
        with self.assertRaises(MarketRegimeError):
            classify_market_regime(series("trend"), as_of_index=2)


if __name__ == "__main__":
    unittest.main()
