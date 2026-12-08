from __future__ import annotations

import hashlib
import unittest

from mgx.cftc_bpr_import import BPRImportError, import_bpr_table_text

NOW = "2026-12-08T12:00:00Z"
REPORT_DATE = "12/01/2026"
TABLE = """COMMODITY | BANK TYPE | BANK COUNT | LONG FUTURES | % | SHORT FUTURES | % | OPEN INTEREST
CBT TEST CONTRACT | U.S. | 4 | 100 | 10.0 | 50 | 5.0 | 1000
NON U.S. | 6 | 200 | 20.0 | 100 | 10.0 |
 | 10 | 300 | 30.0 | 150 | 15.0 |
"""


class CFTCBPRImportTests(unittest.TestCase):
    def test_imports_us_and_non_us_aggregates_and_omits_total_row(self):
        report = import_bpr_table_text(TABLE, report_date=REPORT_DATE, imported_at_utc=NOW)
        self.assertEqual(report.source_id, "CFTC_BPR_MONTHLY")
        self.assertEqual(report.report_date, "2026-12-01")
        self.assertEqual(report.row_count, 3)
        self.assertEqual(report.snapshot_count, 2)
        self.assertEqual(report.provenance_status, "UNVERIFIED_IMPORT")
        self.assertEqual(report.raw_sha256, hashlib.sha256(TABLE.encode()).hexdigest())
        us = next(x for x in report.positions if x.bank_type == "US_BANKS")
        non_us = next(x for x in report.positions if x.bank_type == "NON_US_BANKS")
        self.assertEqual(us.bank_count, 4)
        self.assertEqual(us.long_contracts, 100)
        self.assertEqual(us.open_interest, 1000)
        self.assertEqual(non_us.bank_count, 6)
        self.assertEqual(non_us.long_contracts, 200)
        self.assertEqual(non_us.open_interest, 1000)
        self.assertEqual(report.trade_signal, "NO_TRADE")
        self.assertFalse(report.execution_allowed)
        self.assertNotIn("bank_name", us.__dataclass_fields__)

    def test_accepts_hidden_bank_count_and_seven_cell_continuation_rows(self):
        text = """CBT TEST | U.S. | | 100 | 10.0 | 50 | 5.0 | 1000
NON U.S. | | 200 | 20.0 | 100 | 10.0 |
 |  | 300 | 30.0 | 150 | 15.0 |
"""
        report = import_bpr_table_text(text, report_date="2026-12-01", imported_at_utc=NOW)
        self.assertIsNone(report.positions[0].bank_count)
        self.assertEqual(report.snapshot_count, 2)

    def test_rejects_total_mismatch_and_incomplete_market_group(self):
        bad_total = TABLE.replace("| 10 | 300 |", "| 10 | 301 |")
        with self.assertRaisesRegex(BPRImportError, "total_long_mismatch"):
            import_bpr_table_text(bad_total, report_date=REPORT_DATE, imported_at_utc=NOW)
        with self.assertRaisesRegex(BPRImportError, "market_group_missing_total_row"):
            import_bpr_table_text(
                "CBT TEST | U.S. | 4 | 100 | 10.0 | 50 | 5.0 | 1000\n"
                "NON U.S. | 6 | 200 | 20.0 | 100 | 10.0 |\n",
                report_date=REPORT_DATE, imported_at_utc=NOW,
            )

    def test_rejects_invalid_date_timestamp_percent_and_position_bounds(self):
        with self.assertRaisesRegex(BPRImportError, "report_date_invalid"):
            import_bpr_table_text(TABLE, report_date="not-a-date", imported_at_utc=NOW)
        with self.assertRaisesRegex(BPRImportError, "imported_at_must_be_utc_iso8601"):
            import_bpr_table_text(TABLE, report_date=REPORT_DATE, imported_at_utc="2026-12-08T12:00:00")
        with self.assertRaisesRegex(BPRImportError, "long_percent_out_of_range"):
            import_bpr_table_text(TABLE.replace("10.0", "110.0", 1), report_date=REPORT_DATE, imported_at_utc=NOW)
        too_large = TABLE.replace("| 100 | 10.0 | 50 |", "| 1001 | 10.0 | 50 |", 1)
        with self.assertRaisesRegex(BPRImportError, "position_exceeds_open_interest"):
            import_bpr_table_text(too_large, report_date=REPORT_DATE, imported_at_utc=NOW)

    def test_rejects_duplicate_bank_type_and_ambiguous_rows(self):
        duplicate = TABLE.replace(
            "NON U.S. | 6 | 200 | 20.0 | 100 | 10.0 |",
            "U.S. | 6 | 200 | 20.0 | 100 | 10.0 |",
        )
        with self.assertRaisesRegex(BPRImportError, "duplicate_bank_type_for_market"):
            import_bpr_table_text(duplicate, report_date=REPORT_DATE, imported_at_utc=NOW)
        with self.assertRaisesRegex(BPRImportError, "table_row_must_have_eight_cells"):
            import_bpr_table_text("CBT TEST | U.S. | 4 | 100\n", report_date=REPORT_DATE, imported_at_utc=NOW)


if __name__ == "__main__":
    unittest.main()
