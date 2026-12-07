from __future__ import annotations

import unittest
from unittest.mock import patch

from mgx.market_intelligence_board import SymbolMarketBrief, TechnicalLevel
from mgx.multi_timeframe_confluence import (
    MultiTimeframeError, _cluster, build_multi_timeframe_brief,
)
from mgx.persisted_evidence_intake import PersistedEvidenceSnapshot


AS_OF = "2026-12-07T10:00:00Z"


def snapshot(symbol="EURUSD", timeframe_category=("ohlc_candles",), as_of=AS_OF):
    return PersistedEvidenceSnapshot(
        symbol=symbol, asset_class="FX", market_scope="BROKER_A",
        as_of_utc=as_of, requested_categories=timeframe_category,
        record_ids=(), records=(), source_ids=(), source_revisions=(),
        source_health_states=(), fusion=None,
        disposition="READY_FOR_ANALYST_ASSEMBLY", reasons=(),
    )


def brief(timeframe, support=(), resistance=()):
    return SymbolMarketBrief(
        symbol="EURUSD", asset_class="FX", market_scope="BROKER_A",
        as_of_utc=AS_OF, timeframe=timeframe, last_close=1.1,
        support_levels=tuple(support), resistance_levels=tuple(resistance),
        trendlines=(), latest_news=(), news_status="NEWS_UNAVAILABLE",
        technical_status="TECHNICAL_LEVELS_AVAILABLE", reasons=(),
    )


class MultiTimeframeConfluenceTests(unittest.TestCase):
    def test_confluence_requires_distinct_timeframes_and_clusters_levels(self):
        levels = (
            TechnicalLevel("support", 1.1000, AS_OF, AS_OF, "m5-support", 0.001),
            TechnicalLevel("support", 1.1005, AS_OF, AS_OF, "m15-support", 0.001),
            TechnicalLevel("support", 1.1002, AS_OF, AS_OF, "m15-duplicate", 0.001),
        )
        result = _cluster((
            brief("M5", support=levels[:1]),
            brief("M15", support=levels[1:]),
        ), "support", 0.001)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].timeframes, ("M15", "M5"))
        self.assertEqual(
            result[0].source_record_ids,
            ("m15-duplicate", "m15-support", "m5-support"),
        )
        self.assertFalse(result[0].is_trade_signal)

    def test_same_timeframe_levels_do_not_create_confluence(self):
        result = _cluster((
            brief("M5", support=(
                TechnicalLevel("support", 1.1, AS_OF, AS_OF, "a", 0.0),
                TechnicalLevel("support", 1.1001, AS_OF, AS_OF, "b", 0.0),
            )),
        ), "support", 0.001)
        self.assertEqual(result, ())

    def test_build_requires_two_snapshots_and_valid_tolerance(self):
        with self.assertRaisesRegex(MultiTimeframeError, "at_least_two"):
            build_multi_timeframe_brief((snapshot(),))
        with self.assertRaisesRegex(MultiTimeframeError, "tolerance_fraction"):
            build_multi_timeframe_brief((snapshot(), snapshot()), tolerance_fraction=True)

    def test_build_rejects_mismatched_identity_and_cutoff(self):
        with patch(
            "mgx.multi_timeframe_confluence.analyze_symbol_snapshots",
            return_value=brief("M5"),
        ):
            with self.assertRaisesRegex(MultiTimeframeError, "symbol_asset_or_market_scope"):
                build_multi_timeframe_brief((snapshot(), snapshot(symbol="GBPUSD")))
        with patch(
            "mgx.multi_timeframe_confluence.analyze_symbol_snapshots",
            return_value=brief("M5"),
        ):
            with self.assertRaisesRegex(MultiTimeframeError, "mixed_point_in_time"):
                build_multi_timeframe_brief((snapshot(), snapshot(as_of="2026-12-07T10:01:00Z")))

    def test_build_rejects_duplicate_derived_timeframe_and_keeps_review_only(self):
        with patch(
            "mgx.multi_timeframe_confluence.analyze_symbol_snapshots",
            side_effect=(brief("M5"), brief("M5")),
        ):
            with self.assertRaisesRegex(MultiTimeframeError, "duplicate_timeframe"):
                build_multi_timeframe_brief((snapshot(), snapshot()))
        with patch(
            "mgx.multi_timeframe_confluence.analyze_symbol_snapshots",
            side_effect=(brief("M5"), brief("M15")),
        ):
            result = build_multi_timeframe_brief((snapshot(), snapshot()))
        self.assertEqual(result.analyzed_timeframe_count, 2)
        self.assertTrue(result.human_review_required)
        self.assertFalse(result.execution_allowed)


if __name__ == "__main__":
    unittest.main()
