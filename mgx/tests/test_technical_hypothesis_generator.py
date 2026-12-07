import unittest

from mgx.gfimac import DataRecord, DataStatus, FusionResult
from mgx.persisted_evidence_intake import PersistedEvidenceSnapshot
from mgx.technical_hypothesis_generator import (
    HypothesisGenerationError,
    generate_structure_hypotheses,
)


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


def make_record(index, values=None, *, event_time=None, timeframe="M5"):
    opened, high, low, close = OHLC[index] if values is None else values
    stamp = event_time or TIMES[index]
    return DataRecord(
        record_id=f"ohlc-{index}", source_id="source-mt5", source_version="rev-1",
        symbol="EURUSD", asset_class="FX", category="ohlc_candles",
        event_time_utc=stamp, receive_time_utc="2026-12-05T10:40:00Z",
        processing_time_utc="2026-12-05T10:40:01Z", timezone_name="UTC",
        value={"open": opened, "high": high, "low": low, "close": close},
        unit="OHLC", quality_status=DataStatus.VALID,
        confidence_metadata={"timeframe": timeframe}, version="1",
        market_scope="SPOT", rights_basis="LICENSED",
    )


def make_snapshot(rows=None, *, as_of="2026-12-05T10:30:00Z", disposition="READY_FOR_ANALYST_ASSEMBLY",
                  fusion_status="VALID", accepted=None, warnings=(), rejected=(), conflicts=()):
    rows = tuple(make_record(i) for i in range(7)) if rows is None else tuple(rows)
    ids = tuple(sorted(row.record_id for row in rows))
    fusion = FusionResult(
        accepted_record_ids=tuple(ids if accepted is None else accepted),
        warning_record_ids=tuple(warnings), rejected_record_ids=tuple(rejected),
        conflicts=tuple(conflicts), status=fusion_status, evidence_hash="a" * 64,
    )
    return PersistedEvidenceSnapshot(
        symbol="EURUSD", asset_class="FX", market_scope="SPOT", as_of_utc=as_of,
        requested_categories=("ohlc_candles",), record_ids=ids, records=rows,
        source_ids=("source-mt5",), source_revisions=(("source-mt5", 1),),
        source_health_states=(("source-mt5", "RECENT_SUCCESS_REPORTED"),),
        fusion=fusion, disposition=disposition, reasons=(),
    )


class TechnicalHypothesisGeneratorTests(unittest.TestCase):
    def test_discovers_confirmed_bullish_swing_break_from_persisted_records(self):
        report = generate_structure_hypotheses(make_snapshot())
        self.assertEqual(report.status, "HYPOTHESES_FOR_HUMAN_REVIEW")
        self.assertEqual(len(report.hypotheses), 1)
        item = report.hypotheses[0]
        self.assertEqual(item.direction, "BUY")
        self.assertEqual(item.setup_type, "CONFIRMED_SWING_BREAK")
        self.assertEqual(item.supporting_record_ids, ("ohlc-2", "ohlc-4", "ohlc-6"))
        self.assertIsNone(item.score)
        self.assertIsNone(item.entry_map)
        self.assertFalse(item.is_trade_signal)
        self.assertFalse(item.execution_allowed)

    def test_deterministic_identity_for_same_snapshot(self):
        snapshot = make_snapshot()
        first = generate_structure_hypotheses(snapshot)
        second = generate_structure_hypotheses(snapshot)
        self.assertEqual(first.hypotheses, second.hypotheses)

    def test_unfused_or_warning_evidence_fails_closed(self):
        with self.assertRaises(HypothesisGenerationError):
            generate_structure_hypotheses(make_snapshot(warnings=("ohlc-0",)))
        with self.assertRaises(HypothesisGenerationError):
            generate_structure_hypotheses(make_snapshot(fusion_status="WAIT"))

    def test_future_record_is_rejected(self):
        rows = tuple(make_record(i) for i in range(6)) + (
            make_record(6, event_time="2026-12-05T10:35:00Z"),
        )
        with self.assertRaises(HypothesisGenerationError):
            generate_structure_hypotheses(make_snapshot(rows))

    def test_duplicate_candle_timestamps_are_rejected(self):
        rows = tuple(make_record(i) for i in range(6)) + (
            make_record(6, event_time=TIMES[5]),
        )
        with self.assertRaises(HypothesisGenerationError):
            generate_structure_hypotheses(make_snapshot(rows, as_of="2026-12-05T10:25:00Z"))

    def test_multiple_timeframes_are_rejected(self):
        rows = tuple(make_record(i, timeframe="M15" if i == 6 else "M5") for i in range(7))
        with self.assertRaises(HypothesisGenerationError):
            generate_structure_hypotheses(make_snapshot(rows))

    def test_snapshot_manifest_and_accepted_set_must_match(self):
        with self.assertRaises(HypothesisGenerationError):
            generate_structure_hypotheses(make_snapshot(accepted=("ohlc-0",)))

    def test_not_ready_snapshot_is_rejected(self):
        with self.assertRaises(HypothesisGenerationError):
            generate_structure_hypotheses(make_snapshot(disposition="WAIT_REVIEW_REQUIRED"))

    def test_no_break_returns_explicit_empty_report(self):
        rows = tuple(
            make_record(i, values=(9.5, 10.0 + (i % 2) * 0.2, 9.0, 9.5 + (i % 2) * 0.1))
            for i in range(7)
        )
        report = generate_structure_hypotheses(make_snapshot(rows))
        self.assertEqual(report.status, "NO_CONFIRMED_BREAK")
        self.assertEqual(report.hypotheses, ())


if __name__ == "__main__":
    unittest.main()
