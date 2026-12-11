import csv
import hashlib
import tempfile
import unittest
from pathlib import Path

from mgx.phase3_runtime import IdempotencyConflict, Phase3Journal
from mgx.mt5_order_lifecycle_ingest import (
    EXPECTED_FIELDS, GENESIS, audit_mt5_order_lifecycle_csv,
    record_mt5_order_lifecycle_csv,
)


def make_row(sequence, event, *, previous_hash, intent_id="intent-001",
             filled="0", account="123456", server="Broker Demo 01",
             symbol="EURUSD", timeframe="PERIOD_M15", magic="63012026",
             correlation="corr-001", order_ticket="", deal_ticket=""):
    values = {
        "sequence": str(sequence), "intent_id": intent_id, "event": event,
        "account_login": account, "server": server, "symbol": symbol,
        "timeframe": timeframe, "signal_bar_server_epoch": "1730000000",
        "magic_number": magic, "requested_volume": "0.10",
        "filled_volume": filled, "stop_loss": "1.08000",
        "take_profit": "1.12000", "order_ticket": order_ticket,
        "deal_ticket": deal_ticket, "retcode": "0",
        "correlation": correlation, "time_server_epoch": str(1730000100 + sequence),
        "previous_hash": previous_hash, "record_hash": "",
    }
    payload = "|".join(values[field] for field in EXPECTED_FIELDS[:-1])
    values["record_hash"] = hashlib.sha256(payload.encode("utf-8")).hexdigest().upper()
    return [values[field] for field in EXPECTED_FIELDS], values["record_hash"]


def write_journal(rows):
    handle = tempfile.NamedTemporaryFile("w", newline="", encoding="utf-8", delete=False)
    path = Path(handle.name)
    writer = csv.writer(handle)
    writer.writerows(rows)
    handle.close()
    return path


class Mt5OrderLifecycleIngestTests(unittest.TestCase):
    def setUp(self):
        self.rows = []
        first, head = make_row(1, "INTENT_RECORDED", previous_hash=GENESIS)
        second, head = make_row(2, "PARTIALLY_FILLED", previous_hash=head,
                                filled="0.04", order_ticket="77", deal_ticket="88")
        third, head = make_row(3, "PARTIALLY_FILLED", previous_hash=head,
                               filled="0.07", order_ticket="77", deal_ticket="89")
        fourth, head = make_row(4, "RECONCILIATION_NO_MATCH", previous_hash=head,
                                filled="0.07")
        self.rows = [first, second, third, fourth]
        self.path = write_journal(self.rows)
        self.addCleanup(lambda: self.path.unlink(missing_ok=True))

    def test_valid_hash_chain_and_incremental_partial_fills(self):
        result = audit_mt5_order_lifecycle_csv(
            self.path, expected_account_login="123456",
            expected_server="Broker Demo 01", expected_symbol="EURUSD",
            expected_timeframe="PERIOD_M15", expected_magic_number=63012026,
        )
        self.assertEqual(result.status, "VALID_READ_ONLY_AUDIT")
        self.assertEqual(result.rows_seen, 4)
        self.assertEqual(result.intents_seen, 1)
        self.assertEqual(result.final_states["intent-001"], "PARTIALLY_FILLED")
        self.assertEqual(result.unresolved_intents, ("intent-001",))
        self.assertFalse(result.execution_allowed)
        self.assertEqual(result.trade_signal, "NO_TRADE")

    def test_zero_order_and_deal_tickets_are_valid_empty_ticket_values(self):
        rows = [self.rows[0]]
        terminal, _ = make_row(2, "REJECTED_FINAL", previous_hash=self.rows[0][-1])
        path = write_journal(rows + [terminal])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        result = audit_mt5_order_lifecycle_csv(path)
        self.assertEqual(result.final_states["intent-001"], "REJECTED_FINAL")

    def test_journal_import_is_audit_only_and_exact_retry_deduplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Phase3Journal.create_new(Path(directory) / "phase3.sqlite3")
            first = record_mt5_order_lifecycle_csv(
                journal, self.path, actor_ref="operator:test",
                imported_at_utc="2026-12-11T12:00:00Z",
            )
            count = journal.count
            second = record_mt5_order_lifecycle_csv(
                journal, self.path, actor_ref="operator:test",
                imported_at_utc="2026-12-11T12:05:00Z",
            )
            self.assertEqual(len(first), 4)
            self.assertEqual(len(second), 4)
            self.assertEqual(journal.count, count)
            self.assertTrue(all(event.event_type == "research_artifact" for event in journal.list_events()))
            self.assertEqual(first[0].event_hash, second[0].event_hash)
            self.assertTrue(all(e.payload["execution_allowed"] is False for e in first))
            self.assertTrue(all(e.payload["gfimac_ingestion"] is False for e in first))
            self.assertTrue(all(e.payload["trade_signal"] == "NO_TRADE" for e in first))
            self.assertTrue(journal.verify())

    def test_changed_evidence_for_existing_sequence_conflicts(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Phase3Journal.create_new(Path(directory) / "phase3.sqlite3")
            one = write_journal([self.rows[0]])
            self.addCleanup(lambda: one.unlink(missing_ok=True))
            record_mt5_order_lifecycle_csv(
                journal, one, actor_ref="operator:test",
                imported_at_utc="2026-12-11T12:00:00Z",
            )
            changed, _ = make_row(
                1, "INTENT_RECORDED", previous_hash=GENESIS,
                correlation="corr-corrected",
            )
            changed_path = write_journal([changed])
            self.addCleanup(lambda: changed_path.unlink(missing_ok=True))
            with self.assertRaises(IdempotencyConflict):
                record_mt5_order_lifecycle_csv(
                    journal, changed_path, actor_ref="operator:test",
                    imported_at_utc="2026-12-11T12:01:00Z",
                )
            self.assertEqual(journal.count, 1)

    def test_invalid_file_is_rejected_before_any_journal_append(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Phase3Journal.create_new(Path(directory) / "phase3.sqlite3")
            bad = [list(row) for row in self.rows]
            bad[1][10] = "0.05"
            path = write_journal(bad)
            self.addCleanup(lambda: path.unlink(missing_ok=True))
            with self.assertRaisesRegex(ValueError, "record_hash_mismatch"):
                record_mt5_order_lifecycle_csv(
                    journal, path, actor_ref="operator:test",
                    imported_at_utc="2026-12-11T12:00:00Z",
                )
            self.assertEqual(journal.count, 0)

    def test_decreasing_cumulative_fill_is_rejected(self):
        rows = [self.rows[0], self.rows[1]]
        decreased, _ = make_row(
            3, "PARTIALLY_FILLED", previous_hash=self.rows[1][-1],
            filled="0.03", order_ticket="77", deal_ticket="90",
        )
        path = write_journal(rows + [decreased])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "filled_volume_decreased"):
            audit_mt5_order_lifecycle_csv(path)

    def test_read_only_reconciliation_cannot_change_intent_fields(self):
        changed, _ = make_row(
            2, "RECONCILIATION_NO_MATCH", previous_hash=self.rows[0][-1],
            correlation="other-correlation",
        )
        path = write_journal([self.rows[0], changed])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "intent_fields_changed"):
            audit_mt5_order_lifecycle_csv(path)

    def test_zero_magic_number_is_allowed_by_mql5_contract(self):
        first, _ = make_row(
            1, "INTENT_RECORDED", previous_hash=GENESIS, magic="0",
        )
        path = write_journal([first])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        result = audit_mt5_order_lifecycle_csv(path, expected_magic_number=0)
        self.assertEqual(result.magic_number, 0)

    def test_hash_tampering_is_rejected(self):
        rows = [list(row) for row in self.rows]
        rows[1][10] = "0.05"
        path = write_journal(rows)
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "record_hash_mismatch"):
            audit_mt5_order_lifecycle_csv(path)

    def test_sequence_gap_is_rejected(self):
        rows = [list(row) for row in self.rows]
        rows[1][0] = "3"
        path = write_journal(rows)
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "sequence_gap"):
            audit_mt5_order_lifecycle_csv(path)

    def test_identity_change_is_rejected(self):
        changed, _ = make_row(5, "RECONCILIATION_NO_MATCH",
                              previous_hash=self.rows[-1][-1], server="Other")
        path = write_journal(self.rows + [changed])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "identity_changed"):
            audit_mt5_order_lifecycle_csv(path)

    def test_illegal_transition_is_rejected(self):
        rows = [self.rows[0]]
        illegal, _ = make_row(2, "CLOSED", previous_hash=self.rows[0][-1])
        path = write_journal(rows + [illegal])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "illegal_transition"):
            audit_mt5_order_lifecycle_csv(path)

    def test_expected_account_identity_mismatch_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "account_login_does_not_match"):
            audit_mt5_order_lifecycle_csv(self.path, expected_account_login="999")

    def test_truncated_row_is_rejected(self):
        path = write_journal([self.rows[0], self.rows[1][:-1]])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "row_width_invalid"):
            audit_mt5_order_lifecycle_csv(path)

    def test_no_header_or_empty_file_is_not_accepted(self):
        path = write_journal([list(EXPECTED_FIELDS)])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "sequence_format_invalid"):
            audit_mt5_order_lifecycle_csv(path)


if __name__ == "__main__":
    unittest.main()
