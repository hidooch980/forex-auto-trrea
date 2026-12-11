import tempfile
import unittest
from pathlib import Path

from mgx.mt5_audit_log_ingest import audit_mt5_audit_log_csv


HEADER = "time_server,symbol,magic,event,details\n"


class Mt5AuditLogIngestTests(unittest.TestCase):
    def write(self, text, name="MGX_Audit_63012026_EURUSD_PERIOD_M15.csv"):
        handle = tempfile.NamedTemporaryFile("w", encoding="cp1252", newline="", delete=False)
        handle.write(text)
        handle.close()
        original = Path(handle.name)
        target = original.with_name(name)
        original.rename(target)
        self.addCleanup(lambda: target.unlink(missing_ok=True))
        return target

    def test_valid_rows_preserve_server_time_and_quoted_commas(self):
        path = self.write(
            HEADER
            + '2026.12.11 14:30:05,EURUSD,63012026,RISK_LOCK,"daily loss, manual review"\n'
            .replace("RISK_LOCK", "RISK_LOCK")
        )
        result = audit_mt5_audit_log_csv(
            path, expected_magic_number=63012026,
            expected_symbol="EURUSD", expected_timeframe="PERIOD_M15",
        )
        self.assertEqual(result.status, "VALID_READ_ONLY_AUDIT")
        self.assertEqual(len(result.events), 1)
        self.assertEqual(result.events[0].details, "daily loss, manual review")
        self.assertEqual(result.events[0].time_server, "2026.12.11 14:30:05")
        self.assertFalse(result.execution_allowed)

    def test_header_only_log_is_valid_but_empty(self):
        path = self.write(HEADER)
        result = audit_mt5_audit_log_csv(path)
        self.assertEqual(result.status, "VALID_EMPTY_AUDIT_LOG")
        self.assertEqual(result.events, ())

    def test_rejects_wrong_header_or_row_width(self):
        wrong_header = self.write("time,symbol,magic,event,details\n")
        with self.assertRaisesRegex(ValueError, "header_mismatch"):
            audit_mt5_audit_log_csv(wrong_header)
        wrong_row = self.write(HEADER + "2026.12.11 14:30:05,EURUSD,63012026,RISK_LOCK\n")
        with self.assertRaisesRegex(ValueError, "field_count_mismatch"):
            audit_mt5_audit_log_csv(wrong_row)

    def test_rejects_invalid_time_magic_event_and_scope(self):
        bad_time = self.write(HEADER + "2026-12-11 14:30:05,EURUSD,63012026,RISK_LOCK,x\n")
        with self.assertRaisesRegex(ValueError, "server_time_invalid"):
            audit_mt5_audit_log_csv(bad_time)
        bad_magic = self.write(HEADER + "2026.12.11 14:30:05,EURUSD,abc,RISK_LOCK,x\n")
        with self.assertRaisesRegex(ValueError, "magic_invalid"):
            audit_mt5_audit_log_csv(bad_magic)
        bad_event = self.write(HEADER + "2026.12.11 14:30:05,EURUSD,63012026,risk_lock,x\n")
        with self.assertRaisesRegex(ValueError, "event_invalid"):
            audit_mt5_audit_log_csv(bad_event)
        mismatch = self.write(HEADER + "2026.12.11 14:30:05,GBPUSD,63012026,RISK_LOCK,x\n")
        with self.assertRaisesRegex(ValueError, "symbol_mismatch"):
            audit_mt5_audit_log_csv(mismatch, expected_symbol="EURUSD")

    def test_rejects_filename_identity_mismatch(self):
        path = self.write(HEADER, name="MGX_Audit_1_EURUSD_PERIOD_M15.csv")
        with self.assertRaisesRegex(ValueError, "filename_identity_mismatch"):
            audit_mt5_audit_log_csv(
                path, expected_magic_number=63012026,
                expected_symbol="EURUSD", expected_timeframe="PERIOD_M15",
            )

    def test_rejects_multiple_records_and_invalid_encoding(self):
        path = self.write(HEADER + "2026.12.11 14:30:05,EURUSD,63012026,RISK_LOCK,x,extra\n")
        with self.assertRaisesRegex(ValueError, "field_count_mismatch"):
            audit_mt5_audit_log_csv(path)
        bad = self.write(HEADER + "2026.12.11 14:30:05,EURUSD,63012026,RISK_LOCK,ok\n")
        with self.assertRaisesRegex(ValueError, "encoding_invalid"):
            audit_mt5_audit_log_csv(bad, encoding="unknown-codec-name")


if __name__ == "__main__":
    unittest.main()
