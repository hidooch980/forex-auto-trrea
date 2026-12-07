import unittest
from types import SimpleNamespace

from mgx.gfimac import DataRecord, DataStatus
from mgx.persisted_evidence_intake import PersistedEvidenceSnapshot
from mgx.multi_timeframe_confluence import MultiTimeframeError, build_multi_timeframe_brief


AS_OF = "2026-12-05T10:40:00Z"


def make_snapshot(timeframe, symbol="EURUSD", scope="SPOT", cutoff=AS_OF):
    rows = []
    for index in range(7):
        minute = index * 5
        timestamp = f"2026-12-05T10:{minute:02d}:00Z"
        opened = 100.0 + index
        rows.append(DataRecord(
            record_id=f"{symbol}-{timeframe}-{index}", source_id="src-price",
            source_version="r1", symbol=symbol, asset_class="FX",
            category="ohlc_candles", event_time_utc=timestamp,
            receive_time_utc="2026-12-05T10:36:00Z",
            processing_time_utc="2026-12-05T10:37:00Z",
            timezone_name="UTC",
            value={"open": opened, "high": opened + 1.0, "low": opened - 1.0,
                   "close": opened + 0.5},
            unit="OHLC", quality_status=DataStatus.VALID,
            confidence_metadata={"timeframe": timeframe}, version="1",
            market_scope=scope, rights_basis="LICENSED",
        ))
    ids = tuple(row.record_id for row in rows)
    fusion = SimpleNamespace(
        status="VALID", accepted_record_ids=ids, warning_record_ids=(),
        rejected_record_ids=(), conflicts=(),
    )
    return PersistedEvidenceSnapshot(
        symbol=symbol, asset_class="FX", market_scope=scope, as_of_utc=cutoff,
        requested_categories=("ohlc_candles",), record_ids=ids,
        records=tuple(rows), source_ids=("src-price",), source_revisions=(),
        source_health_states=(), fusion=fusion,
        disposition="READY_FOR_ANALYST_ASSEMBLY", reasons=(),
    )


class MultiTimeframeTests(unittest.TestCase):
    def test_builds_two_timeframe_brief_at_same_cutoff(self):
        report = build_multi_timeframe_brief((
            make_snapshot("M5"), make_snapshot("M15"),
        ))
        self.assertEqual(report.requested_timeframe_count, 2)
        self.assertEqual(report.analyzed_timeframe_count, 2)
        self.assertEqual({item.timeframe for item in report.timeframe_briefs}, {"M5", "M15"})
        self.assertFalse(report.execution_allowed)
        self.assertTrue(report.human_review_required)

    def test_rejects_mixed_symbols(self):
        with self.assertRaises(MultiTimeframeError):
            build_multi_timeframe_brief((
                make_snapshot("M5"), make_snapshot("M15", symbol="GBPUSD"),
            ))

    def test_rejects_mixed_cutoffs(self):
        with self.assertRaises(MultiTimeframeError):
            build_multi_timeframe_brief((
                make_snapshot("M5"),
                make_snapshot("M15", cutoff="2026-12-05T10:45:00Z"),
            ))

    def test_rejects_duplicate_timeframe(self):
        with self.assertRaises(MultiTimeframeError):
            build_multi_timeframe_brief((
                make_snapshot("M5"), make_snapshot("M5"),
            ))

    def test_requires_two_timeframes(self):
        with self.assertRaises(MultiTimeframeError):
            build_multi_timeframe_brief((make_snapshot("M5"),))


if __name__ == "__main__":
    unittest.main()
