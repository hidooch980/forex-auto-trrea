from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
import sqlite3
from uuid import uuid4
from datetime import datetime, timezone, timedelta
import hashlib

from mgx.contracts.mt5_snapshot_attestation import canonical_snapshot_bytes, compute_attestation_mac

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

    def _attestation(self, item, nonce="b" * 64):
        key = bytes(range(32))
        now = datetime.now(timezone.utc).replace(microsecond=0)
        value = {
            "contract_family": "MGX_MT5_SNAPSHOT_ATTESTATION",
            "contract_version": "1.0", "algorithm": "HMAC-SHA-256",
            "attestation_id": "attestation-0001", "device_id": "device-local-0001",
            "identity_epoch": "identity-epoch-01", "key_id": "key-id-local-0001",
            "terminal_instance_id": item["terminal_instance_id"],
            "account_fingerprint": item["account_fingerprint"],
            "sequence": int(item["sequence"]), "nonce": nonce,
            "issued_at_utc": now.isoformat(),
            "expires_at_utc": (now + timedelta(seconds=60)).isoformat(),
            "snapshot_sha256": hashlib.sha256(canonical_snapshot_bytes(item)).hexdigest(),
            "mac": "0" * 64,
        }
        value["mac"] = compute_attestation_mac(key, value)
        return value, key

    def _ingest_attested(self, item, att, key):
        self.write([item])
        return ingest_mt5_account_snapshots(
            self.path, self.journal, core_instance_id="mgx-core-12345678",
            attestations_by_snapshot_id={item["snapshot_id"]: att},
            attestation_key_resolver=lambda key_id, device_id, epoch: key,
            expected_device_id="device-local-0001",
            expected_identity_epoch="identity-epoch-01",
        )

    def test_attestation_is_verified_and_nonce_consumed_durably(self):
        item = snapshot()
        att, key = self._attestation(item)
        result = self._ingest_attested(item, att, key)
        self.assertEqual((result.rows_accepted, result.rows_rejected), (1, 0))
        events = self.journal.list_events(limit=10)
        self.assertEqual(events[0].event_type, "security_event")
        self.assertEqual(events[0].payload["event"], "MT5_SNAPSHOT_ATTESTATION_NONCE_CONSUMED")
        self.assertEqual(events[1].event_type, "account_twin_snapshot")
        self.assertEqual(events[1].payload["attestation"]["verification_status"], "MAC_VERIFIED")
        self.assertEqual(events[1].payload["effective_trust_status"], "UNVERIFIED")
        self.assertFalse(events[1].payload["attestation"]["execution_allowed"])
        self.assertTrue(self.journal.verify())

    def test_attested_exact_retry_is_idempotent_after_journal_reopen(self):
        item = snapshot(sequence="7")
        att, key = self._attestation(item)
        first = self._ingest_attested(item, att, key)
        self.assertEqual((first.rows_accepted, first.rows_rejected), (1, 0))
        original_events = self.journal.list_events(limit=10)
        original_hashes = tuple(event.event_hash for event in original_events)
        self.assertEqual(len(original_events), 2)

        # Simulate a fresh importer process reopening the same durable SQLite journal.
        self.journal = Phase3Journal(self.journal.path)
        replay = self._ingest_attested(item, att, key)

        self.assertEqual((replay.rows_accepted, replay.rows_rejected), (1, 0))
        replay_events = self.journal.list_events(limit=10)
        self.assertEqual(len(replay_events), 2)
        self.assertEqual(tuple(event.event_hash for event in replay_events), original_hashes)
        self.assertTrue(self.journal.verify())

    def test_nonce_reuse_for_different_snapshot_is_rejected(self):
        first = snapshot(sequence="1")
        att, key = self._attestation(first)
        self.assertEqual(self._ingest_attested(first, att, key).rows_accepted, 1)
        second = snapshot(sequence="2", snapshot_id=str(uuid4()), equity=777.0)
        now = datetime.now(timezone.utc).replace(microsecond=0)
        reused = dict(att)
        reused.update({
            "attestation_id": "attestation-0002", "sequence": 2,
            "snapshot_sha256": hashlib.sha256(canonical_snapshot_bytes(second)).hexdigest(),
            "issued_at_utc": now.isoformat(),
            "expires_at_utc": (now + timedelta(seconds=60)).isoformat(),
        })
        reused["mac"] = compute_attestation_mac(key, reused)
        result = self._ingest_attested(second, reused, key)
        self.assertEqual((result.rows_accepted, result.rows_rejected), (0, 1))
        self.assertIn("idempotency key was already used", result.rejection_reasons[0])
        self.assertEqual(self.journal.count, 2)

    def test_attestation_missing_or_incomplete_configuration_fails_closed(self):
        item = snapshot()
        self.write([item])
        with self.assertRaisesRegex(ValueError, "attestation_configuration_incomplete"):
            ingest_mt5_account_snapshots(
                self.path, self.journal, core_instance_id="mgx-core-12345678",
                attestations_by_snapshot_id={},
            )
        att, _ = self._attestation(item)
        result = ingest_mt5_account_snapshots(
            self.path, self.journal, core_instance_id="mgx-core-12345678",
            attestations_by_snapshot_id={item["snapshot_id"]: att},
            attestation_key_resolver=lambda *args: None,
            expected_device_id="device-local-0001",
            expected_identity_epoch="identity-epoch-01",
        )
        self.assertEqual(result.rows_rejected, 1)
        self.assertIn("attestation_trust_key_unavailable", result.rejection_reasons[0])


    def test_tampered_phase3_journal_blocks_snapshot_ingestion(self):
        first = snapshot(sequence="1")
        self.write([first])
        accepted = ingest_mt5_account_snapshots(
            self.path, self.journal, core_instance_id="mgx-core-12345678"
        )
        self.assertEqual(accepted.rows_accepted, 1)
        connection = sqlite3.connect(self.journal.path)
        try:
            connection.execute("DROP TRIGGER mgx_events_no_update")
            connection.execute("UPDATE mgx_events SET payload_json='{}' WHERE sequence=1")
            connection.commit()
        finally:
            connection.close()
        self.write([snapshot(sequence="2")])
        with self.assertRaisesRegex(ValueError, "phase3_journal_chain_invalid"):
            ingest_mt5_account_snapshots(
                self.path, self.journal, core_instance_id="mgx-core-12345678"
            )
        self.assertEqual(self.journal.count, 1)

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



    def test_snapshot_symlink_is_rejected_before_read(self):
        target = Path(self.temp.name) / "actual.jsonl"
        target.write_text(json.dumps(snapshot()) + "\\n", encoding="utf-8")
        link = Path(self.temp.name) / "linked.jsonl"
        try:
            link.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable on this runner")
        with self.assertRaisesRegex(ValueError, "snapshot_file_symlink_not_allowed"):
            ingest_mt5_account_snapshots(
                link, self.journal, core_instance_id="mgx-core-12345678"
            )
        self.assertEqual(self.journal.count, 0)

    def test_duplicate_json_keys_are_rejected_including_nested_objects(self):
        item = snapshot()
        encoded = json.dumps(item)
        # Duplicate a top-level key with a conflicting value.
        duplicate_top = encoded[:-1] + ',"equity":999999}'
        self.path.write_text(duplicate_top + "\\n", encoding="utf-8")
        result = ingest_mt5_account_snapshots(
            self.path, self.journal, core_instance_id="mgx-core-12345678"
        )
        self.assertEqual((result.rows_accepted, result.rows_rejected), (0, 1))
        self.assertIn("json_duplicate_object_key", result.rejection_reasons[0])
        self.assertEqual(self.journal.count, 0)

        item = snapshot()
        item["positions"] = [{
            "position_identifier": "12345", "symbol": "EURUSD", "side": "BUY",
            "volume": 0.1, "open_price": 1.1, "current_price": 1.101,
            "stop_loss": None, "take_profit": 1.12,
            "profit_account_currency": 10.0, "magic_number": "0",
        }]
        nested = json.dumps(item).replace(
            '"symbol": "EURUSD"', '"symbol": "EURUSD", "symbol": "GBPUSD"'
        )
        self.path.write_text(nested + "\\n", encoding="utf-8")
        result = ingest_mt5_account_snapshots(
            self.path, self.journal, core_instance_id="mgx-core-12345678"
        )
        self.assertEqual((result.rows_accepted, result.rows_rejected), (0, 1))
        self.assertIn("json_duplicate_object_key", result.rejection_reasons[0])
        self.assertEqual(self.journal.count, 0)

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
