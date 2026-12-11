from dataclasses import replace
import tempfile
import unittest
from pathlib import Path

from mgx.cftc_positioning import CFTCPositioningRecord, POSITION_FIELDS
from mgx.cftc_positioning_journal import record_cftc_positioning_evidence
from mgx.phase3_runtime import IdempotencyConflict, Phase3Journal


def sample_record():
    row = {
        "market_and_exchange_names": "EURO FX - CHICAGO MERCANTILE EXCHANGE",
        "report_date_as_yyyy_mm_dd": "2026-12-01T00:00:00.000",
    }
    row.update({field: 123 for field in POSITION_FIELDS})
    return CFTCPositioningRecord.from_tff_row(
        row,
        publication_time_utc="2026-12-04T15:30:00Z",
        retrieved_at_utc="2026-12-04T15:31:00Z",
        processed_at_utc="2026-12-04T15:31:01Z",
    )


class CFTCPositioningJournalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.journal = Phase3Journal.create_new(Path(self.temp.name) / "mgx.sqlite3")

    def test_append_is_audit_only_and_preserves_explicit_limitations(self):
        event = record_cftc_positioning_evidence(
            self.journal, record=sample_record(), actor_ref="operator:test"
        )
        self.assertEqual(event.event_type, "research_artifact")
        self.assertEqual(event.payload["disposition"], "AUDIT_EVIDENCE_ONLY")
        self.assertEqual(event.payload["evidence_status"], "UNVERIFIED")
        self.assertFalse(event.payload["gfimac_ingestion"])
        self.assertFalse(event.payload["mieds_eligible"])
        self.assertFalse(event.payload["trade_signal"])
        self.assertFalse(event.payload["execution_allowed"])
        self.assertEqual(self.journal.count, 1)

    def test_exact_retry_returns_original_event_without_duplicate(self):
        record = sample_record()
        first = record_cftc_positioning_evidence(
            self.journal, record=record, actor_ref="operator:test"
        )
        second = record_cftc_positioning_evidence(
            self.journal, record=record, actor_ref="operator:test"
        )
        self.assertEqual(first.event_id, second.event_id)
        self.assertEqual(first.event_hash, second.event_hash)
        self.assertEqual(self.journal.count, 1)

    def test_changed_report_row_for_same_identity_is_conflict_not_overwrite(self):
        record = sample_record()
        changed_positions = dict(record.positions)
        changed_positions["open_interest_all"] += 1
        corrected = replace(record, positions=changed_positions)
        record_cftc_positioning_evidence(
            self.journal, record=record, actor_ref="operator:test"
        )
        with self.assertRaises(IdempotencyConflict):
            record_cftc_positioning_evidence(
                self.journal, record=corrected, actor_ref="operator:test"
            )
        self.assertEqual(self.journal.count, 1)

    def test_different_report_periods_are_distinct_events(self):
        first = sample_record()
        row = {
            "market_and_exchange_names": first.market_name,
            "report_date_as_yyyy_mm_dd": "2026-12-02T00:00:00.000",
        }
        row.update(first.positions)
        later = CFTCPositioningRecord.from_tff_row(
            row,
            publication_time_utc="2026-12-04T15:30:00Z",
            retrieved_at_utc="2026-12-04T15:31:00Z",
            processed_at_utc="2026-12-04T15:31:01Z",
        )
        a = record_cftc_positioning_evidence(
            self.journal, record=first, actor_ref="operator:test"
        )
        b = record_cftc_positioning_evidence(
            self.journal, record=later, actor_ref="operator:test"
        )
        self.assertNotEqual(a.event_id, b.event_id)
        self.assertEqual(self.journal.count, 2)

    def test_rejects_untrusted_actor_attribution(self):
        with self.assertRaisesRegex(ValueError, "actor_ref"):
            record_cftc_positioning_evidence(
                self.journal, record=sample_record(), actor_ref=" "
            )


if __name__ == "__main__":
    unittest.main()
