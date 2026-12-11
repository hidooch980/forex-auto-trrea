from dataclasses import replace
import tempfile
import unittest
from pathlib import Path

from mgx.cftc_bpr_import import import_bpr_table_text
from mgx.cftc_bpr_journal import record_cftc_bpr_evidence
from mgx.phase3_runtime import IdempotencyConflict, Phase3Journal

NOW = "2026-12-08T12:00:00Z"
TABLE = """COMMODITY | BANK TYPE | BANK COUNT | LONG FUTURES | % | SHORT FUTURES | % | OPEN INTEREST
CBT TEST CONTRACT | U.S. | 4 | 100 | 10.0 | 50 | 5.0 | 1000
NON U.S. | 6 | 200 | 20.0 | 100 | 10.0 |
 | 10 | 300 | 30.0 | 150 | 15.0 |
"""


def sample_report():
    return import_bpr_table_text(TABLE, report_date="12/01/2026", imported_at_utc=NOW)


class CFTCBPRJournalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.journal = Phase3Journal.create_new(Path(self.temp.name) / "mgx.sqlite3")

    def append(self, report=None):
        return record_cftc_bpr_evidence(
            self.journal, report=report or sample_report(), actor_ref="operator:test"
        )

    def test_append_is_monthly_audit_only_and_not_weekly_tff(self):
        event = self.append()
        self.assertEqual(event.event_type, "research_artifact")
        self.assertEqual(event.payload["artifact_type"], "cftc_bpr_monthly_bank_aggregate_report")
        self.assertEqual(event.payload["report_frequency"], "MONTHLY")
        self.assertEqual(event.payload["evidence_status"], "UNVERIFIED_IMPORT")
        self.assertEqual(event.payload["evidence"]["scope"], "CFTC_BANK_AGGREGATES_ONLY")
        self.assertFalse(event.payload["gfimac_ingestion"])
        self.assertFalse(event.payload["mieds_eligible"])
        self.assertFalse(event.payload["trade_signal"])
        self.assertFalse(event.payload["execution_allowed"])
        self.assertEqual(self.journal.count, 1)

    def test_exact_retry_returns_original_without_duplicate(self):
        report = sample_report()
        first, second = self.append(report), self.append(report)
        self.assertEqual(first.event_id, second.event_id)
        self.assertEqual(first.event_hash, second.event_hash)
        self.assertEqual(self.journal.count, 1)

    def test_changed_raw_report_for_same_month_conflicts_not_overwrites(self):
        report = sample_report()
        self.append(report)
        with self.assertRaises(IdempotencyConflict):
            self.append(replace(report, raw_sha256="a" * 64))
        self.assertEqual(self.journal.count, 1)

    def test_different_months_are_distinct_events(self):
        first = sample_report()
        later = replace(first, report_date="2026-11-01", positions=tuple(replace(p, report_date="2026-11-01") for p in first.positions))
        a, b = self.append(first), self.append(later)
        self.assertNotEqual(a.event_id, b.event_id)
        self.assertEqual(self.journal.count, 2)

    def test_rejects_nonmonthly_or_trading_report(self):
        with self.assertRaisesRegex(ValueError, "must_remain_non_trading"):
            self.append(replace(sample_report(), execution_allowed=True))
        with self.assertRaisesRegex(ValueError, "must_remain_unverified"):
            self.append(replace(sample_report(), provenance_status="VERIFIED"))

    def test_rejects_actor_and_report_snapshot_mismatch(self):
        with self.assertRaisesRegex(ValueError, "actor_ref"):
            record_cftc_bpr_evidence(self.journal, report=sample_report(), actor_ref=" ")
        with self.assertRaisesRegex(ValueError, "snapshot_count_mismatch"):
            self.append(replace(sample_report(), snapshot_count=99))

    def test_monthly_report_does_not_collide_with_weekly_tff_event(self):
        from mgx.cftc_positioning import CFTCPositioningRecord, POSITION_FIELDS
        from mgx.cftc_positioning_journal import record_cftc_positioning_evidence
        row = {
            "market_and_exchange_names": "EURO FX - CHICAGO MERCANTILE EXCHANGE",
            "report_date_as_yyyy_mm_dd": "2026-12-01T00:00:00.000",
        }
        row.update({field: 123 for field in POSITION_FIELDS})
        weekly_record = CFTCPositioningRecord.from_tff_row(
            row, publication_time_utc="2026-12-04T15:30:00Z",
            retrieved_at_utc="2026-12-04T15:31:00Z",
            processed_at_utc="2026-12-04T15:31:01Z",
        )
        weekly = record_cftc_positioning_evidence(
            self.journal, record=weekly_record, actor_ref="operator:test"
        )
        monthly = self.append()
        self.assertNotEqual(weekly.event_id, monthly.event_id)
        self.assertEqual(self.journal.count, 2)


if __name__ == "__main__":
    unittest.main()
