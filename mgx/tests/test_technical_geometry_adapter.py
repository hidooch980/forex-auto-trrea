import unittest
from datetime import datetime, timedelta, timezone

from mgx.capability_adapters import MarketResearchContext
from mgx.market_structure import Candle
from mgx.orchestrator import ResearchRequest
from mgx.technical_capability_adapters import _build_chart_geometry


def make_candles():
    closes = (10, 11, 12, 11, 10, 9, 10, 11, 12, 11, 10, 9)
    start = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    return tuple(
        Candle(
            timestamp_utc=(start + timedelta(minutes=i)).isoformat().replace("+00:00", "Z"),
            open=float(close), high=float(close) + 0.5,
            low=float(close) - 0.5, close=float(close), volume=100.0 + i,
        )
        for i, close in enumerate(closes)
    )


def make_request(timeframe=None):
    context = MarketResearchContext(
        market_source_id="operator-import:mt5-closed-bars",
        market_dataset_id="geometry-fixture-v1",
        closed_bars=(),
        news_dataset_id="unused-news",
        news_articles=(),
        timeframe=timeframe,
    )
    return ResearchRequest(
        request_id="geometry-test", instrument_id="EURUSD",
        hall_id="H01", as_of_utc="2026-12-10T10:11:00Z",
        market_context=context,
    )


class TechnicalGeometryAdapterTests(unittest.TestCase):
    def test_geometry_is_not_inferred_without_explicit_timeframe(self):
        report = _build_chart_geometry(make_request(), make_candles())
        self.assertIsNone(report)

    def test_geometry_is_bound_to_operator_symbol_and_timeframe(self):
        report = _build_chart_geometry(make_request("M1"), make_candles())
        self.assertEqual(report.symbol, "EURUSD")
        self.assertEqual(report.timeframe, "M1")
        self.assertEqual(report.data_quality, "PASS")
        self.assertFalse(report.is_trade_signal)
        self.assertTrue(all(line.symbol == "EURUSD" and line.timeframe == "M1"
                            for line in report.lines))

    def test_blank_timeframe_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "technical_timeframe_invalid"):
            _build_chart_geometry(make_request("   "), make_candles())


if __name__ == "__main__":
    unittest.main()
