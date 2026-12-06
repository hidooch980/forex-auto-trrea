import unittest
import hashlib
import json

from mgx.market_structure import Candle
from mgx.structural_hypothesis import StructuralHypothesisError, generate_structural_hypotheses


def rows():
    highs = [10, 12, 15, 13, 12, 17, 16, 13]
    lows = [8, 9, 10, 9, 8, 9, 10, 7]
    opens = [9, 11, 12, 12, 11, 10, 14, 8]
    closes = [9.5, 11.5, 14, 11, 9, 16, 15, 7.5]
    return tuple(Candle(
        f"2026-01-01T00:{i:02d}:00Z", opens[i], highs[i], lows[i], closes[i], 100
    ) for i in range(len(highs)))


def build(**overrides):
    candles = rows()
    manifest = tuple({
        "record_id": f"record-{i}", "source_id": "source-reviewed-1",
        "timestamp_utc": row.timestamp_utc, "open": row.open,
        "high": row.high, "low": row.low, "close": row.close,
        "volume": row.volume,
    } for i, row in enumerate(candles))
    payload = {
        "dataset_id": "dataset-1", "instrument_id": "EURUSD",
        "timeframe": "M5", "candles": [{
            "record_id": item["record_id"], "source_id": item["source_id"],
            "timestamp_utc": item["timestamp_utc"], "open": float(item["open"]),
            "high": float(item["high"]), "low": float(item["low"]),
            "close": float(item["close"]), "volume": float(item["volume"]),
        } for item in manifest],
    }
    digest = hashlib.sha256(json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()).hexdigest()
    args = dict(
        candles=candles, instrument_id="EURUSD", timeframe="M5",
        dataset_id="dataset-1", dataset_hash=digest,
        source_ids=("source-reviewed-1",),
        evidence_ids=tuple(item["record_id"] for item in manifest),
        candle_evidence_manifest=manifest,
        pivot_left=1, pivot_right=1, lookback=3,
    )
    args.update(overrides)
    return generate_structural_hypotheses(**args)


class StructuralHypothesisTests(unittest.TestCase):
    def test_confirmed_structure_produces_research_hypothesis_only(self):
        report = build(as_of_index=5)
        candidates = [x for x in report.hypotheses if x.displacement_time_utc == rows()[5].timestamp_utc]
        self.assertEqual(len(candidates), 1)
        candidate = candidates[0]
        self.assertEqual(candidate.side_bias, "BUY")
        self.assertEqual(candidate.status, "RESEARCH_CANDIDATE")
        self.assertEqual(candidate.supporting_evidence_ids, tuple(f"record-{i}" for i in range(6)))
        self.assertIsNone(candidate.score)
        self.assertIsNone(candidate.entry_map)
        self.assertFalse(candidate.is_trade_signal)
        self.assertFalse(candidate.execution_allowed)
        self.assertTrue(candidate.human_review_required)

    def test_as_of_cutoff_prevents_future_invalidation_leakage(self):
        historical = build(as_of_index=5)
        latest = build()
        old = next(x for x in historical.hypotheses if x.displacement_time_utc == rows()[5].timestamp_utc)
        new = next(x for x in latest.hypotheses if x.displacement_time_utc == rows()[5].timestamp_utc)
        self.assertEqual(old.status, "RESEARCH_CANDIDATE")
        self.assertEqual(new.status, "INVALIDATED")
        self.assertEqual(historical.as_of_index, 5)

    def test_deterministic_identity(self):
        self.assertEqual(build().hypotheses, build().hypotheses)

    def test_missing_provenance_rejected(self):
        with self.assertRaises(StructuralHypothesisError):
            build(evidence_ids=())
        with self.assertRaises(StructuralHypothesisError):
            build(source_ids=())

    def test_invalid_dataset_hash_rejected(self):
        with self.assertRaises(StructuralHypothesisError):
            build(dataset_hash="not-a-hash")

    def test_manifest_ohlcv_tampering_rejected(self):
        report_args = None
        candles = rows()
        manifest = list(build().hypotheses and tuple({
            "record_id": f"record-{i}", "source_id": "source-reviewed-1",
            "timestamp_utc": row.timestamp_utc, "open": row.open,
            "high": row.high, "low": row.low, "close": row.close,
            "volume": row.volume,
        } for i, row in enumerate(candles)))
        manifest[0] = dict(manifest[0], close=999.0)
        with self.assertRaises(StructuralHypothesisError):
            build(candle_evidence_manifest=tuple(manifest))

    def test_manifest_missing_or_duplicate_record_rejected(self):
        manifest = list(build() and tuple({
            "record_id": f"record-{i}", "source_id": "source-reviewed-1",
            "timestamp_utc": row.timestamp_utc, "open": row.open,
            "high": row.high, "low": row.low, "close": row.close,
            "volume": row.volume,
        } for i, row in enumerate(rows())))
        with self.assertRaises(StructuralHypothesisError):
            build(candle_evidence_manifest=tuple(manifest[:-1]))
        manifest[1] = dict(manifest[1], record_id=manifest[0]["record_id"])
        with self.assertRaises(StructuralHypothesisError):
            build(candle_evidence_manifest=tuple(manifest))

    def test_manifest_evidence_id_mismatch_rejected(self):
        with self.assertRaises(StructuralHypothesisError):
            build(evidence_ids=("unrelated-record",))

    def test_boolean_cutoff_rejected(self):
        with self.assertRaises(StructuralHypothesisError):
            build(as_of_index=True)

    def test_instrument_and_timeframe_required(self):
        with self.assertRaises(StructuralHypothesisError):
            build(instrument_id=" ")
        with self.assertRaises(StructuralHypothesisError):
            build(timeframe="")

    def test_opposing_structure_is_explicit_counter_evidence_reference(self):
        report = build()
        for candidate in report.hypotheses:
            self.assertIsInstance(candidate.counter_structure_refs, tuple)

    def test_every_result_preserves_no_execution_invariant(self):
        report = build()
        self.assertFalse(report.execution_allowed)
        self.assertTrue(all(not item.execution_allowed and not item.is_trade_signal
                            for item in report.hypotheses))


if __name__ == "__main__":
    unittest.main()
