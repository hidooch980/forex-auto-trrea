import csv
import tempfile
import unittest
from pathlib import Path

from mgx.phase3_runtime import IdempotencyConflict, Phase3Journal
from mgx.mt5_audit_ingest import audit_mt5_audit_csv, record_mt5_audit_csv


HEADER = ["time_server", "symbol", "magic", "event", "details"]


def write_audit(rows, *, header=True, encoding="utf-8"):
    handle = tempfile.NamedTemporaryFile("w", newline="", encoding=encoding, delete=False)
    path = Path(handle.name)
    writer = csv.writer(handle)
    if header:
        writer.writerow(HEADER)
    writer.writerows(rows)
    handle.close()
    return path


class Mt5AuditIngestTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            ["2026.12.11 10:30:01", "EURUSD", "63012026", "ORDER_ACCEPTED",
             'ticket=77, comment="manual review"'],
            ["2026.12.11 10:30:02", "EURUSD", "63012026", "RISK_LOCK",
             "daily loss guard active"],
        ]
        self.path = write_audit(self.rows)
        self.addCleanup(lambda: self.path.unlink(missing_ok=True))

    def test_header_and_csv_quoted_commas_are_parsed(self):
        result = audit_mt5_audit_csv(
            self.path, expected_symbol="EURUSD", expected_magic=63012026,
        )
        self.assertEqual(result.rows_seen, 2)
        self.assertEqual(result.raw_rows[0]["details"],
                         'ticket=77, comment="manual review"')
        self.assertEqual(result.status, "VALID_UNVERIFIED_AUDIT_LOG")
        self.assertFalse(result.execution_allowed)
        self.assertEqual(result.trade_signal, "NO_TRADE")

    def test_broker_wall_time_is_preserved_not_converted_to_utc(self):
        result = audit_mt5_audit_csv(self.path)
        self.assertEqual(result.raw_rows[0]["time_server"], "2026.12.11 10:30:01")

    def test_wrong_header_is_rejected(self):
        path = write_audit(self.rows, header=False)
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "header_mismatch"):
            audit_mt5_audit_csv(path)

    def test_invalid_calendar_date_is_rejected(self):
        path = write_audit([["2026.13.40 10:30:01", "EURUSD", "1", "E", "D"]])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "time_server_date_invalid"):
            audit_mt5_audit_csv(path)

    def test_symbol_magic_identity_change_is_rejected(self):
        rows = self.rows + [["2026.12.11 10:30:03", "GBPUSD", "63012026", "E", "D"]]
        path = write_audit(rows)
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "identity_changed"):
            audit_mt5_audit_csv(path)

    def test_expected_identity_mismatch_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "symbol_does_not_match"):
            audit_mt5_audit_csv(self.path, expected_symbol="GBPUSD")

    def test_ansi_non_ascii_requires_explicit_codepage(self):
        path = write_audit(
            [["2026.12.11 10:30:01", "EURUSD", "1", "EVENT", "café"]],
            encoding="cp1252",
        )
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "encoding_invalid"):
            audit_mt5_audit_csv(path)
        decoded = audit_mt5_audit_csv(path, encoding="cp1252")
        self.assertEqual(decoded.raw_rows[0]["details"], "café")

    def test_encoding_mismatch_fails_closed(self):
        path = write_audit(
            [["2026.12.11 10:30:01", "EURUSD", "1", "EVENT", "café"]],
            encoding="cp1252",
        )
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "encoding_invalid"):
            audit_mt5_audit_csv(path, encoding="utf-8")

    def test_phase3_exact_retry_deduplicates_even_if_import_time_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Phase3Journal.create_new(Path(directory) / "phase3.sqlite3")
            first = record_mt5_audit_csv(
                journal, self.path, actor_ref="operator:test",
                source_instance_ref="terminal-a",
                imported_at_utc="2026-12-11T12:00:00Z",
            )
            second = record_mt5_audit_csv(
                journal, self.path, actor_ref="operator:test",
                source_instance_ref="terminal-a",
                imported_at_utc="2026-12-11T12:05:00Z",
            )
            self.assertEqual(len(first), 2)
            self.assertEqual(journal.count, 2)
            self.assertEqual(first[0].event_hash, second[0].event_hash)
            self.assertTrue(all(e.payload["execution_allowed"] is False for e in first))
            self.assertTrue(all(e.payload["gfimac_ingestion"] is False for e in first))
            self.assertTrue(journal.verify())

    def test_changed_historical_line_conflicts(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Phase3Journal.create_new(Path(directory) / "phase3.sqlite3")
            one = write_audit([self.rows[0]])
            self.addCleanup(lambda: one.unlink(missing_ok=True))
            record_mt5_audit_csv(
                journal, one, actor_ref="operator:test",
                source_instance_ref="terminal-a",
                imported_at_utc="2026-12-11T12:00:00Z",
            )
            changed = write_audit([[
                "2026.12.11 10:30:01", "EURUSD", "63012026",
                "ORDER_ACCEPTED", "corrected details",
            ]])
            self.addCleanup(lambda: changed.unlink(missing_ok=True))
            with self.assertRaises(IdempotencyConflict):
                record_mt5_audit_csv(
                    journal, changed, actor_ref="operator:test",
                    source_instance_ref="terminal-a",
                    imported_at_utc="2026-12-11T12:01:00Z",
                )
            self.assertEqual(journal.count, 1)

    def test_invalid_file_is_rejected_before_phase3_append(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Phase3Journal.create_new(Path(directory) / "phase3.sqlite3")
            bad = write_audit([["bad date", "EURUSD", "1", "EVENT", "details"]])
            self.addCleanup(lambda: bad.unlink(missing_ok=True))
            with self.assertRaises(ValueError):
                record_mt5_audit_csv(
                    journal, bad, actor_ref="operator:test",
                    source_instance_ref="terminal-a",
                    imported_at_utc="2026-12-11T12:00:00Z",
                )
            self.assertEqual(journal.count, 0)


if __name__ == "__main__":
    unittest.main()
