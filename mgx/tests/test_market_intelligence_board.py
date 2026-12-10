import unittest
from dataclasses import replace
from types import SimpleNamespace

from mgx.gfimac import DataRecord, DataStatus
from mgx.persisted_evidence_intake import PersistedEvidenceSnapshot
from mgx.market_intelligence_board import (
    MarketIntelligenceBoardError, analyze_symbol_snapshots, build_market_board,
)


AS_OF = "2026-12-05T10:40:00Z"
TIMES = tuple(f"2026-12-05T10:{minute:02d}:00Z" for minute in range(0, 35, 5))
OHLC = (
    (9.5, 10.0, 9.0, 9.5),
    (10.0, 11.0, 9.5, 10.5),
    (11.0, 12.0, 10.0, 11.5),
    (10.5, 11.0, 9.8, 10.0),
    (10.0, 10.8, 9.5, 10.5),
    (10.5, 11.5, 10.0, 11.0),
    (11.5, 13.0, 11.0, 12.8),
)


def snapshot(symbol, category, rows, *, categories=None, status="VALID"):
    categories = categories or (category,)
    ids = tuple(row.record_id for row in rows)
    fusion = SimpleNamespace(
        status=status, accepted_record_ids=ids, warning_record_ids=(),
        rejected_record_ids=(), conflicts=(),
    )
    return PersistedEvidenceSnapshot(
        symbol=symbol, asset_class="FX", market_scope="SPOT",
        as_of_utc=AS_OF, requested_categories=categories,
        record_ids=ids, records=tuple(rows),
        source_ids=tuple(sorted({row.source_id for row in rows})),
        source_revisions=(), source_health_states=(), fusion=fusion,
        disposition="READY_FOR_ANALYST_ASSEMBLY", reasons=(),
    )


def ohlc_records(symbol="EURUSD"):
    rows = []
    for i, (opened, high, low, close) in enumerate(OHLC):
        rows.append(DataRecord(
            record_id=f"{symbol}-ohlc-{i}", source_id="src-price",
            source_version="r1", symbol=symbol, asset_class="FX",
            category="ohlc_candles", event_time_utc=TIMES[i],
            receive_time_utc="2026-12-05T10:36:00Z",
            processing_time_utc="2026-12-05T10:37:00Z",
            timezone_name="UTC",
            value={"open": opened, "high": high, "low": low, "close": close},
            unit="OHLC", quality_status=DataStatus.VALID,
            confidence_metadata={"timeframe": "M5"}, version="1",
            market_scope="SPOT", rights_basis="LICENSED",
        ))
    return tuple(rows)


def news_record(symbol="EURUSD", *, impact="HIGH"):
    return DataRecord(
        record_id=f"{symbol}-news-1", source_id="src-news",
        source_version="r3", symbol=symbol, asset_class="FX",
        category="news_event", event_time_utc="2026-12-05T10:20:00Z",
        receive_time_utc="2026-12-05T10:21:00Z",
        processing_time_utc="2026-12-05T10:22:00Z",
        timezone_name="UTC",
        value={
            "headline": "Central bank policy statement",
            "publisher_id": "official-publisher",
            "event_type": "CENTRAL_BANK",
            "impact": impact,
            "published_at_utc": "2026-12-05T10:20:00Z",
            "affected_symbols": [symbol],
        },
        unit="NEWS_EVENT", quality_status=DataStatus.VALID,
        confidence_metadata={}, version="1",
        market_scope="SPOT", rights_basis="LICENSED",
    )


class MarketIntelligenceBoardTests(unittest.TestCase):
    def setUp(self):
        self.price = snapshot("EURUSD", "ohlc_candles", ohlc_records())
        self.news = snapshot(
            "EURUSD", "news_event", (news_record(),),
            categories=("news_event", "economic_event"),
        )

    def test_builds_confirmed_support_resistance_and_trendline_candidates(self):
        brief = analyze_symbol_snapshots(self.price)
        self.assertEqual(brief.technical_status, "TECHNICAL_LEVELS_AVAILABLE")
        self.assertEqual(brief.timeframe, "M5")
        self.assertGreater(brief.last_close, 0)
        self.assertTrue(brief.support_levels or brief.resistance_levels)
        self.assertFalse(brief.execution_allowed)
        self.assertTrue(brief.human_review_required)
        self.assertIsNotNone(brief.indicators)
        self.assertFalse(brief.indicators.is_trade_signal)
        for level in brief.support_levels + brief.resistance_levels:
            self.assertFalse(level.is_trade_signal)

    def test_news_is_source_bound_but_not_claimed_verified(self):
        brief = analyze_symbol_snapshots(self.price, news_snapshot=self.news)
        self.assertEqual(brief.news_status, "SOURCE_BOUND_NEWS_UNVERIFIED")
        self.assertIn("SOURCE_BOUND_NEWS_UNVERIFIED", brief.reasons)
        self.assertEqual(brief.latest_news[0].impact, "HIGH")
        self.assertEqual(brief.latest_news[0].source_id, "src-news")

    def test_missing_news_does_not_block_technical_levels(self):
        empty = PersistedEvidenceSnapshot(
            symbol="EURUSD", asset_class="FX", market_scope="SPOT",
            as_of_utc=AS_OF, requested_categories=("news_event", "economic_event"),
            record_ids=(), records=(), source_ids=(), source_revisions=(),
            source_health_states=(), fusion=None, disposition="INSUFFICIENT_DATA",
            reasons=("no_persisted_records_match_requested_scope",),
        )
        brief = analyze_symbol_snapshots(self.price, news_snapshot=empty)
        self.assertEqual(brief.technical_status, "TECHNICAL_LEVELS_AVAILABLE")
        self.assertEqual(brief.news_status, "NO_MATCHING_NEWS")

    def test_blocked_news_is_reported_without_erasing_technical_levels(self):
        blocked = PersistedEvidenceSnapshot(
            symbol="EURUSD", asset_class="FX", market_scope="SPOT",
            as_of_utc=AS_OF, requested_categories=("news_event", "economic_event"),
            record_ids=(), records=(), source_ids=(), source_revisions=(),
            source_health_states=(), fusion=None, disposition="BLOCKED",
            reasons=("source_not_reviewed:src-news",),
        )
        brief = analyze_symbol_snapshots(self.price, news_snapshot=blocked)
        self.assertEqual(brief.technical_status, "TECHNICAL_LEVELS_AVAILABLE")
        self.assertEqual(brief.news_status, "NEWS_BLOCKED")

    def test_news_record_scope_must_match_snapshot(self):
        mismatched = replace(news_record(), symbol="GBPUSD")
        news = snapshot(
            "EURUSD", "news_event", (mismatched,),
            categories=("news_event", "economic_event"),
        )
        with self.assertRaisesRegex(MarketIntelligenceBoardError, "news_record_scope_mismatch"):
            analyze_symbol_snapshots(self.price, news_snapshot=news)

    def test_future_or_unmapped_news_is_rejected(self):
        row = news_record()
        object.__setattr__(row, "event_time_utc", "2026-12-05T10:50:00Z")
        future = snapshot(
            "EURUSD", "news_event", (row,),
            categories=("news_event", "economic_event"),
        )
        with self.assertRaises(MarketIntelligenceBoardError):
            analyze_symbol_snapshots(self.price, news_snapshot=future)

    def test_news_without_explicit_affected_symbol_mapping_is_rejected(self):
        row = news_record()
        value = dict(row.value)
        value.pop("affected_symbols")
        object.__setattr__(row, "value", value)
        unmapped = snapshot(
            "EURUSD", "news_event", (row,),
            categories=("news_event", "economic_event"),
        )
        with self.assertRaisesRegex(MarketIntelligenceBoardError, "news_affected_symbols_invalid"):
            analyze_symbol_snapshots(self.price, news_snapshot=unmapped)

    def test_unhealthy_or_warned_snapshot_is_rejected(self):
        warned = PersistedEvidenceSnapshot(
            **{**self.price.__dict__, "fusion": SimpleNamespace(
                status="VALID", accepted_record_ids=self.price.record_ids,
                warning_record_ids=("EURUSD-ohlc-0",), rejected_record_ids=(), conflicts=(),
            )}
        )
        with self.assertRaises(MarketIntelligenceBoardError):
            analyze_symbol_snapshots(warned)

    def test_board_reports_requested_universe_and_blocks_bad_symbol(self):
        bad = PersistedEvidenceSnapshot(
            **{**self.price.__dict__, "symbol": "GBPUSD", "disposition": "BLOCKED"}
        )
        report = build_market_board((self.price, bad))
        self.assertEqual(report.requested_symbol_count, 2)
        self.assertEqual(report.analyzed_symbol_count, 1)
        self.assertEqual(report.blocked_symbol_count, 1)
        self.assertFalse(report.execution_allowed)

    def test_board_requires_common_point_in_time_cutoff(self):
        other = PersistedEvidenceSnapshot(
            **{**self.price.__dict__, "symbol": "GBPUSD", "as_of_utc": "2026-12-05T10:45:00Z"}
        )
        with self.assertRaises(MarketIntelligenceBoardError):
            build_market_board((self.price, other))


if __name__ == "__main__":
    unittest.main()
