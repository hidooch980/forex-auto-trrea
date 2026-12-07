import unittest
import hashlib
import json
import dataclasses

from mgx.gfimac import DataRecord, DataStatus, FusionResult
from mgx.market_structure import Candle
from mgx.persisted_evidence_intake import PersistedEvidenceSnapshot
from mgx.structural_hypothesis import (StructuralHypothesisError, generate_structural_hypotheses, generate_structural_hypotheses_from_snapshot)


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
        self.assertEqual(candidate.supporting_evidence_ids, ("record-2", "record-3", "record-4", "record-5"))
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
        candles = rows()
        manifest = list(tuple({
            "record_id": f"record-{i}", "source_id": "source-reviewed-1",
            "timestamp_utc": row.timestamp_utc, "open": row.open,
            "high": row.high, "low": row.low, "close": row.close,
            "volume": row.volume,
        } for i, row in enumerate(candles)))
        manifest[0] = dict(manifest[0], close=999.0)
        with self.assertRaises(StructuralHypothesisError):
            build(candle_evidence_manifest=tuple(manifest))

    def test_manifest_missing_or_duplicate_record_rejected(self):
        manifest = list(tuple({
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

    def test_normalized_duplicate_source_ids_rejected(self):
        with self.assertRaises(StructuralHypothesisError):
            build(source_ids=("source-reviewed-1", " source-reviewed-1 "))

    def test_cutoff_does_not_leak_future_source_ids(self):
        candles = rows()
        manifest = tuple({
            "record_id": f"record-{i}", "source_id": "source-future" if i == 7 else "source-reviewed-1",
            "timestamp_utc": row.timestamp_utc, "open": row.open,
            "high": row.high, "low": row.low, "close": row.close,
            "volume": row.volume,
        } for i, row in enumerate(candles))
        payload = {
            "dataset_id": "dataset-1", "instrument_id": "EURUSD", "timeframe": "M5",
            "candles": [{**item, "open": float(item["open"]), "high": float(item["high"]),
                         "low": float(item["low"]), "close": float(item["close"]),
                         "volume": float(item["volume"])} for item in manifest],
        }
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        report = build(source_ids=("source-reviewed-1", "source-future"), candle_evidence_manifest=manifest, dataset_hash=digest, as_of_index=5)
        self.assertTrue(all(item.supporting_source_ids == ("source-reviewed-1",) for item in report.hypotheses))

    def test_snapshot_adapter_uses_persisted_records_and_blocks_bad_scope(self):
        timestamps = [f"2026-01-01T00:{i:02d}:00Z" for i in range(8)]
        values = [(9,10,8,9.5),(11,12,9,11.5),(12,15,10,14),(12,13,9,11),
                  (11,12,8,9),(10,17,9,16),(14,16,10,15),(8,13,7,7.5)]
        records = tuple(DataRecord(
            record_id=f"persisted-{i}", source_id="source-reviewed-1", source_version="r1",
            symbol="EURUSD", asset_class="FX", category="ohlc_candles",
            event_time_utc=timestamps[i], receive_time_utc="2026-01-01T01:00:00Z",
            processing_time_utc="2026-01-01T01:00:01Z", timezone_name="UTC",
            value=dict(zip(("open","high","low","close"), values[i])), unit="OHLC",
            quality_status=DataStatus.VALID, confidence_metadata={"timeframe":"M5"},
            version="1", market_scope="SPOT", rights_basis="LICENSED"
        ) for i in range(8))
        fusion = FusionResult(accepted_record_ids=tuple(f"persisted-{i}" for i in range(8)),
            warning_record_ids=(), rejected_record_ids=(), conflicts=(), status="VALID", evidence_hash="a"*64)
        snapshot = PersistedEvidenceSnapshot(
            symbol="EURUSD", asset_class="FX", market_scope="SPOT",
            as_of_utc="2026-01-01T00:07:00Z", requested_categories=("ohlc_candles",),
            record_ids=tuple(f"persisted-{i}" for i in range(8)), records=records,
            source_ids=("source-reviewed-1",), source_revisions=(("source-reviewed-1",1),),
            source_health_states=(("source-reviewed-1","RECENT_SUCCESS_REPORTED"),),
            fusion=fusion, disposition="READY_FOR_ANALYST_ASSEMBLY", reasons=())
        report = generate_structural_hypotheses_from_snapshot(snapshot, pivot_left=1, pivot_right=1, lookback=3)
        self.assertEqual(report.as_of_index, 7)
        self.assertEqual(report.asset_class, "FX")
        self.assertEqual(report.market_scope, "SPOT")
        self.assertTrue(all(item.asset_class == "FX" and item.market_scope == "SPOT" for item in report.hypotheses))
        self.assertTrue(all(item.supporting_source_ids == ("source-reviewed-1",) for item in report.hypotheses))
        wrong_scope = dataclasses.replace(snapshot, market_scope="UNSPECIFIED")
        with self.assertRaises(StructuralHypothesisError):
            generate_structural_hypotheses_from_snapshot(wrong_scope)

    def test_snapshot_rejects_duplicate_source_revision_and_health_rows(self):
        timestamps = [f"2026-01-01T00:{i:02d}:00Z" for i in range(8)]
        values = [(9,10,8,9.5),(11,12,9,11.5),(12,15,10,14),(12,13,9,11),
                  (11,12,8,9),(10,17,9,16),(14,16,10,15),(8,13,7,7.5)]
        records = tuple(DataRecord(
            record_id=f"persisted-{i}", source_id="source-reviewed-1", source_version="r1",
            symbol="EURUSD", asset_class="FX", category="ohlc_candles",
            event_time_utc=timestamps[i], receive_time_utc="2026-01-01T00:06:00Z",
            processing_time_utc="2026-01-01T00:06:01Z", timezone_name="UTC",
            value=dict(zip(("open","high","low","close"), values[i])), unit="OHLC",
            quality_status=DataStatus.VALID, confidence_metadata={"timeframe":"M5"},
            version="1", market_scope="SPOT", rights_basis="LICENSED"
        ) for i in range(8))
        fusion = FusionResult(
            accepted_record_ids=tuple(f"persisted-{i}" for i in range(8)),
            warning_record_ids=(), rejected_record_ids=(), conflicts=(),
            status="VALID", evidence_hash="a"*64,
        )
        base = PersistedEvidenceSnapshot(
            symbol="EURUSD", asset_class="FX", market_scope="SPOT",
            as_of_utc="2026-01-01T00:07:00Z", requested_categories=("ohlc_candles",),
            record_ids=tuple(f"persisted-{i}" for i in range(8)), records=records,
            source_ids=("source-reviewed-1",),
            source_revisions=(("source-reviewed-1",1),),
            source_health_states=(("source-reviewed-1","RECENT_SUCCESS_REPORTED"),),
            fusion=fusion, disposition="READY_FOR_ANALYST_ASSEMBLY", reasons=(),
        )
        duplicate_revision = dataclasses.replace(
            base, source_revisions=(("source-reviewed-1",1),("source-reviewed-1",2))
        )
        with self.assertRaisesRegex(StructuralHypothesisError, "source_revisions_manifest_invalid"):
            generate_structural_hypotheses_from_snapshot(duplicate_revision)
        duplicate_health = dataclasses.replace(
            base, source_health_states=(
                ("source-reviewed-1","RECENT_SUCCESS_REPORTED"),
                ("source-reviewed-1","RECENT_SUCCESS_REPORTED"),
            )
        )
        with self.assertRaisesRegex(StructuralHypothesisError, "source_health_manifest_invalid"):
            generate_structural_hypotheses_from_snapshot(duplicate_health)
        duplicate_acceptance = dataclasses.replace(
            base, fusion=dataclasses.replace(
                fusion, accepted_record_ids=fusion.accepted_record_ids + ("persisted-0",)
            )
        )
        with self.assertRaisesRegex(StructuralHypothesisError, "all_snapshot_records_must_be_gfimac_accepted"):
            generate_structural_hypotheses_from_snapshot(duplicate_acceptance)
        extra_category = dataclasses.replace(
            base, requested_categories=("ohlc_candles","news_event")
        )
        with self.assertRaisesRegex(StructuralHypothesisError, "category_scope_mismatch"):
            generate_structural_hypotheses_from_snapshot(extra_category)

    def test_snapshot_rejects_records_processed_after_cutoff(self):
        timestamps = [f"2026-01-01T00:{i:02d}:00Z" for i in range(8)]
        values = [(9,10,8,9.5),(11,12,9,11.5),(12,15,10,14),(12,13,9,11),
                  (11,12,8,9),(10,17,9,16),(14,16,10,15),(8,13,7,7.5)]
        records = tuple(DataRecord(
            record_id=f"persisted-{i}", source_id="source-reviewed-1", source_version="r1",
            symbol="EURUSD", asset_class="FX", category="ohlc_candles",
            event_time_utc=timestamps[i], receive_time_utc="2026-01-01T00:06:00Z",
            processing_time_utc="2026-01-01T00:08:00Z", timezone_name="UTC",
            value=dict(zip(("open","high","low","close"), values[i])), unit="OHLC",
            quality_status=DataStatus.VALID, confidence_metadata={"timeframe":"M5"},
            version="1", market_scope="SPOT", rights_basis="LICENSED"
        ) for i in range(8))
        fusion = FusionResult(
            accepted_record_ids=tuple(f"persisted-{i}" for i in range(8)),
            warning_record_ids=(), rejected_record_ids=(), conflicts=(),
            status="VALID", evidence_hash="a"*64,
        )
        snapshot = PersistedEvidenceSnapshot(
            symbol="EURUSD", asset_class="FX", market_scope="SPOT",
            as_of_utc="2026-01-01T00:07:00Z", requested_categories=("ohlc_candles",),
            record_ids=tuple(f"persisted-{i}" for i in range(8)), records=records,
            source_ids=("source-reviewed-1",),
            source_revisions=(("source-reviewed-1",1),),
            source_health_states=(("source-reviewed-1","RECENT_SUCCESS_REPORTED"),),
            fusion=fusion, disposition="READY_FOR_ANALYST_ASSEMBLY", reasons=(),
        )
        with self.assertRaisesRegex(StructuralHypothesisError, "record_processed_after_snapshot_cutoff"):
            generate_structural_hypotheses_from_snapshot(snapshot)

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
