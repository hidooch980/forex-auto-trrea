"""Tests for the tamper-evident MGX intelligence ledger."""
import json
import tempfile
import unittest
from pathlib import Path

from mgx.ledger import IntelligenceLedger, LedgerValidationError


NOW = "2026-12-04T07:00:00Z"


class LedgerTests(unittest.TestCase):
    def make_ledger(self):
        ledger = IntelligenceLedger()
        first = ledger.append(
            event_id="forecast-001", event_type="forecast", subject_id="EURUSD",
            recorded_at_utc=NOW,
            payload={"model_version": "m1", "probability": 0.62,
                     "source_ids": ["source-a"], "horizon": "4h"},
        )
        return ledger, first

    def test_append_and_verify_chain(self):
        ledger, first = self.make_ledger()
        second = ledger.append(
            event_id="review-001", event_type="review", subject_id="EURUSD",
            recorded_at_utc=NOW, payload={"reviewer": "independent", "result": "accepted"},
        )
        self.assertEqual(second.sequence, 2)
        self.assertEqual(second.previous_hash, first.event_hash)
        self.assertTrue(ledger.verify())

    def test_duplicate_event_id_rejected(self):
        ledger, _ = self.make_ledger()
        with self.assertRaises(LedgerValidationError):
            ledger.append(event_id="forecast-001", event_type="review",
                          subject_id="EURUSD", recorded_at_utc=NOW, payload={})

    def test_correction_is_new_event_linked_to_original(self):
        ledger, first = self.make_ledger()
        correction = ledger.append(
            event_id="forecast-002", event_type="forecast_correction",
            subject_id="EURUSD", recorded_at_utc=NOW,
            payload={"supersedes_event_id": first.event_id,
                     "reason": "source correction", "probability": 0.58},
        )
        self.assertEqual(len(ledger.events), 2)
        self.assertEqual(correction.payload["supersedes_event_id"], first.event_id)
        self.assertTrue(ledger.verify())

    def test_correction_requires_existing_forecast(self):
        ledger, _ = self.make_ledger()
        with self.assertRaises(LedgerValidationError):
            ledger.append(event_id="bad-correction", event_type="forecast_correction",
                          subject_id="EURUSD", recorded_at_utc=NOW,
                          payload={"supersedes_event_id": "missing"})

    def test_correction_cannot_change_subject(self):
        ledger, first = self.make_ledger()
        with self.assertRaises(LedgerValidationError):
            ledger.append(event_id="bad-correction", event_type="forecast_correction",
                          subject_id="GBPUSD", recorded_at_utc=NOW,
                          payload={"supersedes_event_id": first.event_id})

    def test_non_utc_timestamp_rejected(self):
        ledger = IntelligenceLedger()
        with self.assertRaises(LedgerValidationError):
            ledger.append(event_id="x", event_type="forecast", subject_id="EURUSD",
                          recorded_at_utc="2026-12-04T07:00:00",
                          payload={"source_ids": ["s"]})

    def test_nan_rejected(self):
        ledger = IntelligenceLedger()
        with self.assertRaises(LedgerValidationError):
            ledger.append(event_id="x", event_type="forecast", subject_id="EURUSD",
                          recorded_at_utc=NOW, payload={"probability": float("nan")})

    def test_round_trip_jsonl(self):
        ledger, _ = self.make_ledger()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            ledger.save_jsonl(path)
            restored = IntelligenceLedger.load_jsonl(path)
            self.assertTrue(restored.verify())
            self.assertEqual(restored.head_hash, ledger.head_hash)

    def test_modified_row_detected(self):
        ledger, _ = self.make_ledger()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            ledger.save_jsonl(path)
            row = json.loads(path.read_text(encoding="utf-8"))
            row["payload"]["probability"] = 0.99
            path.write_text(json.dumps(row) + "\n", encoding="utf-8")
            with self.assertRaises(LedgerValidationError):
                IntelligenceLedger.load_jsonl(path)

    def test_unknown_event_type_rejected(self):
        ledger = IntelligenceLedger()
        with self.assertRaises(LedgerValidationError):
            ledger.append(event_id="x", event_type="place_order", subject_id="EURUSD",
                          recorded_at_utc=NOW, payload={})


if __name__ == "__main__":
    unittest.main()
