import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
import sqlite3
from pathlib import Path

from mgx.phase3_runtime import (
    MonotonicSequenceConflict, Phase3Journal, Phase3StoreError,
    IdempotencyConflict, GENESIS_HASH,
)


class Phase3JournalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "mgx.sqlite3"
        self.store = Phase3Journal.create_new(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def add(self, **overrides):
        values = {
            "event_id": "evt-1", "event_type": "research_artifact",
            "subject_id": "EURUSD:H1", "actor_ref": "local-operator",
            "recorded_at_utc": "2026-12-04T10:00:00Z",
            "idempotency_key": "idem-1",
            "payload": {"source_ids": ["feed-a"], "claims": ["test"],
                        "limitations": ["offline fixture"]},
        }
        values.update(overrides)
        return self.store.append(**values)

    def test_append_persists_across_reopen_and_verifies(self):
        event = self.add()
        reopened = Phase3Journal(self.path)
        self.assertEqual(reopened.count, 1)
        self.assertEqual(reopened.list_events()[0], event)
        self.assertTrue(reopened.verify())
        self.assertEqual(reopened.head_hash, event.event_hash)

    def test_wal_checkpoint_and_sqlite_integrity_preserve_journal(self):
        first = self.add()
        conn = sqlite3.connect(self.path)
        try:
            integrity_before = conn.execute("PRAGMA integrity_check").fetchone()[0]
            checkpoint = conn.execute("PRAGMA wal_checkpoint(FULL)").fetchone()
            integrity_after = conn.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            conn.close()

        self.assertEqual(integrity_before, "ok")
        self.assertEqual(integrity_after, "ok")
        self.assertEqual(checkpoint[0], 0)
        reopened = Phase3Journal(self.path)
        self.assertEqual(reopened.get_event(first.event_id), first)
        self.assertTrue(reopened.verify())

    def test_synchronous_full_is_applied_to_every_connection(self):
        conn = sqlite3.connect(self.path)
        try:
            self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0], "wal")
        finally:
            conn.close()
        journal_conn = self.store._connect()
        try:
            self.assertEqual(journal_conn.execute("PRAGMA synchronous").fetchone()[0], 2)
        finally:
            journal_conn.close()

    def test_missing_journal_file_degrades_without_recreating_empty_database(self):
        self.add()
        self.path.unlink()

        status = self.store.readiness()

        self.assertFalse(status["journal_chain_valid"])
        self.assertEqual(status["local_journal"], "degraded")
        self.assertFalse(self.path.exists())
        self.assertFalse(status["live_trading"])

    def test_invalid_timeout_values_are_rejected(self):
        for value in (True, False, 0, -1, float("nan"), float("inf"), "10"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(Phase3StoreError, "timeout_seconds_must_be_positive_finite_number"):
                    Phase3Journal(self.path, timeout_seconds=value)

    def test_create_new_refuses_existing_file_without_modifying_it(self):
        self.path.write_bytes(b"preserve-existing-state")
        with self.assertRaisesRegex(Phase3StoreError, "journal_already_exists"):
            Phase3Journal.create_new(self.path)
        self.assertEqual(self.path.read_bytes(), b"preserve-existing-state")

    def test_new_process_open_after_journal_loss_fails_without_recreation(self):
        self.add()
        self.path.unlink()
        with self.assertRaisesRegex(Phase3StoreError, "journal_missing_or_invalid_schema"):
            Phase3Journal(self.path)
        self.assertFalse(self.path.exists())

    def test_empty_database_is_rejected_without_schema_bootstrap(self):
        self.path.write_bytes(b"")
        with self.assertRaisesRegex(Phase3StoreError, "journal_missing_or_invalid_schema"):
            Phase3Journal(self.path)
        self.assertEqual(self.path.stat().st_size, 0)

    def test_readiness_degrades_when_chain_is_tampered(self):
        self.add()
        conn = sqlite3.connect(self.path)
        try:
            conn.execute("DROP TRIGGER mgx_events_no_update")
            conn.execute("UPDATE mgx_events SET payload_json=? WHERE sequence=1",
                         ('{"tampered":true}',))
            conn.commit()
        finally:
            conn.close()
        self.assertFalse(self.store.verify())
        status = self.store.readiness()
        self.assertFalse(status["journal_chain_valid"])
        self.assertEqual(status["local_journal"], "degraded")
        self.assertFalse(status["live_trading"])

    def test_idempotent_retry_returns_original_event(self):
        first = self.add()
        second = self.add()
        self.assertEqual(first, second)
        self.assertEqual(self.store.count, 1)

    def test_concurrent_identical_idempotent_appends_create_one_event(self):
        with ThreadPoolExecutor(max_workers=8) as executor:
            events = list(executor.map(lambda _: self.add(), range(16)))
        self.assertTrue(all(event == events[0] for event in events))
        self.assertEqual(self.store.count, 1)
        self.assertTrue(self.store.verify())

    def test_concurrent_conflicting_payloads_across_journal_instances_fail_closed(self):
        journals = [Phase3Journal(self.path) for _ in range(8)]

        def attempt(index):
            journal = journals[index % len(journals)]
            try:
                event = journal.append(
                    event_id=f"evt-race-{index}",
                    event_type="research_artifact",
                    subject_id="EURUSD:H1",
                    actor_ref="local-operator",
                    recorded_at_utc="2026-12-04T10:00:00Z",
                    idempotency_key="shared-race-key",
                    payload={"candidate": index},
                )
                return ("created", event.event_id)
            except IdempotencyConflict:
                return ("conflict", None)

        with ThreadPoolExecutor(max_workers=8) as executor:
            outcomes = list(executor.map(attempt, range(16)))

        self.assertEqual(sum(kind == "created" for kind, _ in outcomes), 1)
        self.assertEqual(sum(kind == "conflict" for kind, _ in outcomes), 15)
        self.assertEqual(self.store.count, 1)
        self.assertTrue(self.store.verify())


    def test_account_snapshot_sequence_guard_is_atomic_across_writers(self):
        scope = "account-fingerprint:terminal-instance"
        def append_snapshot(sequence):
            journal = Phase3Journal(self.path)
            return journal.append(
                event_id=f"snapshot-{sequence}", event_type="account_twin_snapshot",
                subject_id=scope, actor_ref="test", recorded_at_utc="2026-12-11T12:00:00Z",
                idempotency_key=f"snapshot-sequence-{sequence}",
                payload={"sequence": str(sequence), "account_fingerprint": "account-fingerprint",
                         "terminal_instance_id": "terminal-instance"},
                monotonic_scope=scope, monotonic_sequence=sequence,
            )
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(append_snapshot, value) for value in (5, 6)]
            outcomes = []
            for future in futures:
                try:
                    outcomes.append(("accepted", future.result()))
                except MonotonicSequenceConflict:
                    outcomes.append(("rejected", None))
        events = [event for event in Phase3Journal(self.path).list_events(limit=20)
                  if event.event_type == "account_twin_snapshot"]
        stored = [int(event.payload["sequence"]) for event in events]
        self.assertTrue(stored)
        self.assertEqual(stored, sorted(stored))
        self.assertLessEqual(len(stored), 2)
        self.assertTrue(Phase3Journal(self.path).verify())


    def test_monotonic_guard_binds_scope_and_sequence_to_payload(self):
        scope = "account-fingerprint:terminal-instance"
        with self.assertRaisesRegex(Phase3StoreError, "monotonic_sequence_payload_mismatch"):
            self.store.append(
                event_id="snapshot-mismatch", event_type="account_twin_snapshot",
                subject_id=scope, actor_ref="test", recorded_at_utc="2026-12-11T12:00:00Z",
                idempotency_key="snapshot-mismatch-sequence",
                payload={"sequence": "4", "account_fingerprint": "account-fingerprint",
                         "terminal_instance_id": "terminal-instance"},
                monotonic_scope=scope, monotonic_sequence=5,
            )
        with self.assertRaisesRegex(Phase3StoreError, "monotonic_scope_payload_mismatch"):
            self.store.append(
                event_id="snapshot-wrong-scope", event_type="account_twin_snapshot",
                subject_id=scope, actor_ref="test", recorded_at_utc="2026-12-11T12:00:00Z",
                idempotency_key="snapshot-wrong-scope-sequence",
                payload={"sequence": "5", "account_fingerprint": "other-account",
                         "terminal_instance_id": "terminal-instance"},
                monotonic_scope=scope, monotonic_sequence=5,
            )
        self.assertEqual(self.store.count, 0)

    def test_monotonic_guard_preserves_exact_idempotent_retry(self):
        scope = "account-fingerprint:terminal-instance"
        journal = Phase3Journal(self.path)
        args = dict(
            event_id="snapshot-1", event_type="account_twin_snapshot",
            subject_id=scope, actor_ref="test", recorded_at_utc="2026-12-11T12:00:00Z",
            idempotency_key="snapshot-sequence-1",
            payload={"sequence": "1", "account_fingerprint": "account-fingerprint",
                     "terminal_instance_id": "terminal-instance"},
            monotonic_scope=scope, monotonic_sequence=1,
        )
        first = journal.append(**args)
        second = journal.append(**args)
        self.assertEqual(first.event_hash, second.event_hash)
        with self.assertRaises(MonotonicSequenceConflict):
            journal.append(**{**args, "event_id": "snapshot-1-conflict",
                              "idempotency_key": "snapshot-sequence-1-conflict"})

    def test_reused_idempotency_key_with_different_payload_is_rejected(self):
        self.add()
        with self.assertRaises(IdempotencyConflict):
            self.add(payload={"different": True})

    def test_duplicate_event_id_with_new_key_is_rejected(self):
        self.add()
        with self.assertRaises(sqlite3.IntegrityError):
            self.add(idempotency_key="idem-2")

    def test_event_types_that_could_execute_are_rejected(self):
        with self.assertRaises(Phase3StoreError):
            self.add(event_type="live_order")

    def test_non_finite_payload_is_rejected(self):
        with self.assertRaises(Phase3StoreError):
            self.add(payload={"bad": float("nan")})

    def test_non_utc_timestamp_is_rejected(self):
        with self.assertRaises(Phase3StoreError):
            self.add(recorded_at_utc="2026-12-04T10:00:00+02:00")

    def test_actor_attribution_is_required_but_not_authentication(self):
        with self.assertRaises(Phase3StoreError):
            self.add(actor_ref="")
        status = self.store.readiness()
        self.assertEqual(status["authentication_provider"], "not_integrated")
        self.assertFalse(status["live_trading"])

    def test_sql_update_and_delete_are_blocked(self):
        self.add()
        conn = sqlite3.connect(self.path)
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("UPDATE mgx_events SET subject_id='tampered' WHERE sequence=1")
        conn.rollback()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM mgx_events WHERE sequence=1")
        conn.rollback()
        conn.close()
        self.assertTrue(self.store.verify())

    def test_hash_chain_and_pagination(self):
        self.add()
        self.add(event_id="evt-2", idempotency_key="idem-2")
        self.assertEqual(len(self.store.list_events(limit=1)), 1)
        self.assertEqual(self.store.list_events(after_sequence=1)[0].sequence, 2)
        self.assertTrue(self.store.verify())
        self.assertEqual(self.store.head_hash != GENESIS_HASH, True)

    def test_invalid_page_bounds_fail_closed(self):
        with self.assertRaises(Phase3StoreError):
            self.store.list_events(limit=1001)
        with self.assertRaises(Phase3StoreError):
            self.store.list_events(after_sequence=-1)

    def test_phase2_service_output_is_recorded_with_service_identity(self):
        event = self.store.record_service_output(
            service="stress_testing", event_id="stress-1", subject_id="portfolio-1",
            actor_ref="local-operator", recorded_at_utc="2026-12-04T10:00:00Z",
            idempotency_key="stress-idem", result={"scenario": "rate_shock", "loss_pct": 2.5},
        )
        self.assertEqual(event.event_type, "stress_test")
        self.assertEqual(event.payload["service"], "stress_testing")
        self.assertTrue(self.store.verify())

    def test_tuple_payload_is_normalized_before_hashing(self):
        self.add(payload={"source_ids": ("feed-a", "feed-b"), "claims": ["test"],
                          "limitations": ["offline"]})
        self.assertTrue(self.store.verify())

    def test_memory_database_is_rejected_to_prevent_false_durability(self):
        with self.assertRaises(Phase3StoreError):
            Phase3Journal(":memory:")


if __name__ == "__main__":
    unittest.main()
