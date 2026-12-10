from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from mgx.mt5_snapshot_ingest import ingest_mt5_account_snapshots, validate_snapshot
from mgx.phase3_runtime import Phase3Journal


def snapshot(**overrides):
    data = {
        "contract_version": "1.0", "record_type": "MT5_ACCOUNT_SNAPSHOT",
        "snapshot_id": str(uuid4()), "sequence": "1",
        "observed_at_utc": "2026-12-10T12:00:00Z",
        "broker_server_id": "Broker-Demo-01", "terminal_instance_id": "terminal-12345678",
        "account_fingerprint": "a" * 64, "account_mode": "DEMO",
        "margin_mode": "HEDGING", "account_currency": "USD",
        "balance": 1000.0, "equity": 1010.0, "free_margin": 900.0,
        "margin_level_percent": 500.0, "positions_count": 1,
        "positions": [{
            "position_identifier": "12345", "symbol": "EURUSD", "side": "BUY",
            "volume": 0.1, "open_price": 1.1, "current_price": 1.101,
            "stop_loss": None, "take_profit": 1.12,
            "profit_account_currency": 10.0, "magic_number": "0",
        }],
        "data_quality": "VALID", "trust_status": "UNVERIFIED",
        "execution_authority": "MGX_CORE_ONLY",
    }
    data.update(overrides)
    return data


class Mt5SnapshotIngestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.journal = Phase3Journal.create_new(Path(self.temp.name) / "mgx.sqlite3")
        self.path = Path(self.temp.name) / "snapshots.jsonl"

    def write(self, rows):
        self.path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    def test_valid_snapshot_is_journaled_as_unverified_account_twin(self):
        item = snapshot()
        self.write([item])
        result = ingest_mt5_account_snapshots(
            self.path, self.journal, core_instance_id="mgx-core-12345678"
        )
        self.assertEqual((result.rows_accepted, result.rows_rejected), (1, 0))
        event = self.journal.list_events()[0]
        self.assertEqual(event.event_type, "account_twin_snapshot")
        self.assertEqual(event.payload["effective_trust_status"], "UNVERIFIED")
        self.assertEqual(event.payload["execution_authority"], "MGX_CORE_ONLY")
        self.assertEqual(result.receipt["status"], "ACCEPTED")
        self.assertTrue(self.journal.verify())

    def test_replay_is_idempotent(self):
        self.write([snapshot()])
        ingest_mt5_account_snapshots(self.path, self.journal, core_instance_id="mgx-core-12345678")
        ingest_mt5_account_snapshots(self.path, self.journal, core_instance_id="mgx-core-12345678")
        self.assertEqual(self.journal.count, 1)

    def test_sequence_must_increase_within_batch(self):
        first = snapshot(sequence="1")
        second = snapshot(sequence="1")
        self.write([first, second])
        result = ingest_mt5_account_snapshots(self.path, self.journal, core_instance_id="mgx-core-12345678")
        self.assertEqual((result.rows_accepted, result.rows_rejected), (1, 1))
        self.assertIn("sequence_not_strictly_increasing_in_batch", result.rejection_reasons[0])

    def test_older_sequence_is_rejected_across_import_invocations(self):
        first = snapshot(sequence="5")
        self.write([first])
        accepted = ingest_mt5_account_snapshots(
            self.path, self.journal, core_instance_id="mgx-core-12345678"
        )
        self.assertEqual(accepted.rows_accepted, 1)

        self.write([snapshot(sequence="4")])
        stale = ingest_mt5_account_snapshots(
            self.path, self.journal, core_instance_id="mgx-core-12345678"
        )
        self.assertEqual((stale.rows_accepted, stale.rows_rejected), (0, 1))
        self.assertIn("sequence_older_than_persisted_journal_head", stale.rejection_reasons[0])
        self.assertEqual(self.journal.count, 1)

    def test_latest_sequence_replay_remains_idempotent_after_restart(self):
        item = snapshot(sequence="5")
        self.write([item])
        ingest_mt5_account_snapshots(
            self.path, self.journal, core_instance_id="mgx-core-12345678"
        )
        self.write([item])
        replay = ingest_mt5_account_snapshots(
            self.path, self.journal, core_instance_id="mgx-core-12345678"
        )
        self.assertEqual((replay.rows_accepted, replay.rows_rejected), (1, 0))
        self.assertEqual(self.journal.count, 1)

    def test_account_identity_and_terminal_are_part_of_idempotency_scope(self):
        first = snapshot()
        second = snapshot(account_fingerprint="b" * 64)
        self.write([first, second])
        result = ingest_mt5_account_snapshots(self.path, self.journal, core_instance_id="mgx-core-12345678")
        self.assertEqual(result.rows_accepted, 2)
        self.assertEqual(result.receipt["checkpoint_sequence"], "0")
        self.assertNotEqual(
            result.receipt["source_snapshot_id"], "00000000-0000-0000-0000-000000000000"
        )

    def test_raw_login_and_unknown_fields_are_rejected(self):
        item = snapshot()
        item["login"] = "123456"
        with self.assertRaisesRegex(ValueError, "fields_must_match_v1_exactly"):
            validate_snapshot(item)

    def test_non_finite_numbers_and_bool_are_rejected(self):
        for value in (float("nan"), float("inf"), True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_snapshot(snapshot(balance=value))

    def test_positions_count_must_match_array(self):
        with self.assertRaisesRegex(ValueError, "positions_count_mismatch"):
            validate_snapshot(snapshot(positions_count=0))

    def test_invalid_authority_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "authority_fields_invalid"):
            validate_snapshot(snapshot(execution_authority="EA"))

    def test_empty_file_is_not_reported_as_success(self):
        self.write([])
        result = ingest_mt5_account_snapshots(
            self.path, self.journal, core_instance_id="mgx-core-12345678"
        )
        self.assertEqual(result.receipt["status"], "REJECTED")
        self.assertEqual(result.rows_seen, 0)

    def test_batch_over_max_rows_is_rejected_before_partial_ingest(self):
        self.write([snapshot(sequence="1"), snapshot(sequence="2")])
        with self.assertRaisesRegex(ValueError, "snapshot_batch_exceeds_max_rows"):
            ingest_mt5_account_snapshots(
                self.path, self.journal, core_instance_id="mgx-core-12345678", max_rows=1
            )
        self.assertEqual(self.journal.count, 0)

    def test_oversized_jsonl_line_is_quarantined(self):
        self.path.write_bytes(b'{"oversized":"' + b"x" * (1024 * 1024) + b'"}\\n')
        result = ingest_mt5_account_snapshots(
            self.path, self.journal, core_instance_id="mgx-core-12345678"
        )
        self.assertEqual(result.rows_rejected, 1)
        self.assertIn("snapshot_line_exceeds_1_mib_limit", result.rejection_reasons[0])

    def test_conflicting_replay_is_quarantined(self):
        first = snapshot()
        second = snapshot()
        second["sequence"] = "1"
        self.write([first, second])
        result = ingest_mt5_account_snapshots(self.path, self.journal, core_instance_id="mgx-core-12345678")
        self.assertEqual(result.rows_rejected, 1)
        self.assertEqual(result.receipt["status"], "QUARANTINED")


if __name__ == "__main__":
    unittest.main()
