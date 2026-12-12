import csv
import hashlib
import tempfile
import unittest
from pathlib import Path

from mgx.mt5_deal_evidence_ingest import (
    audit_mt5_deal_evidence_csv,
    record_mt5_deal_evidence_csv,
)
from mgx.phase3_runtime import IdempotencyConflict, Phase3Journal


def make_row(sequence, *, previous_hash, deal="9001", order="8001",
             position="7001", entry="0", volume="0.10000000",
             symbol="EURUSD", magic="63012026", comment="entry, filled",
             intent="MGX-intent-001", time="1797000000"):
    fields = [
        str(sequence), deal, order, position, entry, volume, symbol, magic,
        comment, intent, time, previous_hash,
    ]
    digest = hashlib.sha256("|".join(fields).encode("utf-8")).hexdigest().upper()
    return fields + [digest], digest


def write_ledger(rows, *, encoding="cp1252"):
    handle = tempfile.NamedTemporaryFile("w", newline="", encoding=encoding, delete=False)
    path = Path(handle.name)
    csv.writer(handle).writerows(rows)
    handle.close()
    return path


class Mt5DealEvidenceIngestTests(unittest.TestCase):
    def setUp(self):
        first, first_hash = make_row(1, previous_hash="GENESIS")
        second, _ = make_row(
            2, previous_hash=first_hash, deal="9002", order="8001",
            entry="1", volume="0.05000000", comment="partial close",
        )
        self.rows = [first, second]
        self.path = write_ledger(self.rows)
        self.addCleanup(lambda: self.path.unlink(missing_ok=True))

    def test_hash_chain_and_csv_quoted_comma(self):
        result = audit_mt5_deal_evidence_csv(
            self.path, expected_account_login="123456",
            expected_magic_number=63012026, expected_symbol="EURUSD",
        )
        self.assertEqual(result.rows_seen, 2)
        self.assertEqual(result.unique_deal_tickets, 2)
        self.assertEqual(result.status, "VALID_HASH_CHAIN_SOURCE_UNVERIFIED")
        self.assertEqual(result.raw_rows[0]["deal_comment"], "entry, filled")
        self.assertFalse(result.execution_allowed)
        self.assertEqual(result.trade_signal, "NO_TRADE")

    def test_generated_lifecycle_intent_id_with_underscored_symbol_is_accepted(self):
        row, _ = make_row(
            1, previous_hash="GENESIS", symbol="EUR_USD",
            intent="123456-63012026-EUR_USD-5-1797000000-123456",
        )
        path = write_ledger([row])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        result = audit_mt5_deal_evidence_csv(
            path, expected_account_login="123456",
            expected_magic_number=63012026, expected_symbol="EUR_USD",
        )
        self.assertEqual(result.rows_seen, 1)

    def test_broker_server_epoch_not_claimed_as_utc(self):
        result = audit_mt5_deal_evidence_csv(
            self.path, expected_account_login="123456",
            expected_magic_number=63012026,
        )
        self.assertEqual(result.raw_rows[0]["time_server_epoch"], "1797000000")

    def test_hash_tampering_is_rejected(self):
        rows = [list(row) for row in self.rows]
        rows[1][9] = "MGX-intent-other"
        path = write_ledger(rows)
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "record_hash_mismatch"):
            audit_mt5_deal_evidence_csv(
                path, expected_account_login="123456",
                expected_magic_number=63012026,
            )

    def test_sequence_gap_and_previous_hash_mismatch_are_rejected(self):
        rows = [list(self.rows[0]), list(self.rows[1])]
        rows[1][0] = "3"
        path = write_ledger(rows)
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "sequence_not_contiguous"):
            audit_mt5_deal_evidence_csv(
                path, expected_account_login="123456",
                expected_magic_number=63012026,
            )

    def test_duplicate_deal_ticket_is_rejected(self):
        second, _ = make_row(2, previous_hash=self.rows[0][-1], deal="9001")
        path = write_ledger([self.rows[0], second])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "duplicate_deal_ticket"):
            audit_mt5_deal_evidence_csv(
                path, expected_account_login="123456",
                expected_magic_number=63012026,
            )

    def test_identity_change_and_expected_symbol_mismatch_are_rejected(self):
        second, _ = make_row(
            2, previous_hash=self.rows[0][-1], deal="9002", symbol="GBPUSD",
        )
        path = write_ledger([self.rows[0], second])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "identity_changed"):
            audit_mt5_deal_evidence_csv(
                path, expected_account_login="123456",
                expected_magic_number=63012026,
            )
        with self.assertRaisesRegex(ValueError, "symbol_mismatch"):
            audit_mt5_deal_evidence_csv(
                self.path, expected_account_login="123456",
                expected_magic_number=63012026, expected_symbol="GBPUSD",
            )

    def test_zero_tickets_invalid_entry_and_zero_volume_rejected(self):
        for index, value, error in [
            (1, "0", "deal_ticket_must_be_positive"),
            (4, "4", "entry_type_unsupported"),
            (5, "0.00000000", "volume_must_be_positive"),
        ]:
            rows = [list(self.rows[0])]
            rows[0][index] = value
            path = write_ledger(rows)
            self.addCleanup(lambda p=path: p.unlink(missing_ok=True))
            with self.assertRaisesRegex(ValueError, error):
                audit_mt5_deal_evidence_csv(
                    path, expected_account_login="123456",
                    expected_magic_number=63012026,
                )

    def test_ansi_non_ascii_requires_explicit_codepage(self):
        row, _ = make_row(1, previous_hash="GENESIS", comment="café")
        path = write_ledger([row], encoding="cp1252")
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "encoding_invalid"):
            audit_mt5_deal_evidence_csv(
                path, expected_account_login="123456", expected_magic_number=63012026,
            )
        result = audit_mt5_deal_evidence_csv(
            path, expected_account_login="123456", expected_magic_number=63012026,
            encoding="cp1252",
        )
        self.assertEqual(result.raw_rows[0]["deal_comment"], "café")

    def test_encoding_mismatch_fails_closed(self):
        row, _ = make_row(1, previous_hash="GENESIS", comment="café")
        path = write_ledger([row], encoding="cp1252")
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "encoding_invalid"):
            audit_mt5_deal_evidence_csv(
                path, expected_account_login="123456",
                expected_magic_number=63012026, encoding="utf-8",
            )

    def test_phase3_exact_retry_deduplicates_and_changed_row_conflicts(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Phase3Journal.create_new(Path(directory) / "phase3.sqlite3")
            first = record_mt5_deal_evidence_csv(
                journal, self.path, actor_ref="operator:test",
                source_instance_ref="terminal-a",
                imported_at_utc="2026-12-11T12:00:00Z",
                expected_account_login="123456", expected_magic_number=63012026,
            )
            retry = record_mt5_deal_evidence_csv(
                journal, self.path, actor_ref="operator:test",
                source_instance_ref="terminal-a",
                imported_at_utc="2026-12-11T12:05:00Z",
                expected_account_login="123456", expected_magic_number=63012026,
            )
            self.assertEqual(len(first), 2)
            self.assertEqual(journal.count, 2)
            self.assertEqual(first[0].event_hash, retry[0].event_hash)
            changed, _ = make_row(
                1, previous_hash="GENESIS", comment="corrected comment",
            )
            changed_path = write_ledger([changed])
            self.addCleanup(lambda: changed_path.unlink(missing_ok=True))
            with self.assertRaises(IdempotencyConflict):
                record_mt5_deal_evidence_csv(
                    journal, changed_path, actor_ref="operator:test",
                    source_instance_ref="terminal-a",
                    imported_at_utc="2026-12-11T12:06:00Z",
                    expected_account_login="123456", expected_magic_number=63012026,
                )
            self.assertEqual(journal.count, 2)
            self.assertTrue(all(event.event_type == "research_artifact" for event in journal.list_events()))
            self.assertTrue(journal.verify())

    def test_invalid_file_is_rejected_before_phase3_append(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Phase3Journal.create_new(Path(directory) / "phase3.sqlite3")
            rows = [list(self.rows[0])]
            rows[0][-1] = "A" * 64
            path = write_ledger(rows)
            self.addCleanup(lambda: path.unlink(missing_ok=True))
            with self.assertRaisesRegex(ValueError, "record_hash_mismatch"):
                record_mt5_deal_evidence_csv(
                    journal, path, actor_ref="operator:test",
                    source_instance_ref="terminal-a",
                    imported_at_utc="2026-12-11T12:00:00Z",
                    expected_account_login="123456", expected_magic_number=63012026,
                )
            self.assertEqual(journal.count, 0)


if __name__ == "__main__":
    unittest.main()
