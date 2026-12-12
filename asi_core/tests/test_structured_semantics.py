import unittest
from datetime import datetime, timezone

from asi_core.evidence import EvidenceLabel, EvidenceRecord
from asi_core.structured_semantics import (
    SemanticAssertion, assess_structured_semantics,
)


class StructuredSemanticTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)
        self.evidence = {
            "e1": EvidenceRecord(
                "e1", "source-A", EvidenceLabel.OBSERVED,
                "2026-12-12T07:59:00+00:00", "observation one",
            ),
            "e2": EvidenceRecord(
                "e2", "source-B", EvidenceLabel.DERIVED,
                "2026-12-12T07:58:00+00:00", "observation two",
            ),
            "stale": EvidenceRecord(
                "stale", "old-source", EvidenceLabel.OBSERVED,
                "2026-12-12T06:00:00+00:00", "old observation",
            ),
        }

    def assertion(self, assertion_id, operator, value, evidence_ids=("e1",),
                  valid_from="2026-12-12T07:00:00+00:00",
                  valid_until=None, exclusive=True, subject="EURUSD",
                  predicate="trend"):
        return SemanticAssertion(
            assertion_id, subject, predicate, operator, value, "source",
            evidence_ids, valid_from, valid_until, exclusive,
        )

    def test_conflicting_exclusive_values_are_preserved_with_evidence(self):
        report = assess_structured_semantics((
            self.assertion("bull", "EQ", "BULLISH", ("e1",)),
            self.assertion("bear", "EQ", "BEARISH", ("e2",)),
        ), self.evidence, as_of=self.now, max_age_seconds=900)
        self.assertEqual(len(report.conflicts), 1)
        self.assertEqual(report.conflicts[0].reason, "CONFLICTING_EXCLUSIVE_VALUES")
        self.assertEqual(report.conflicts[0].evidence_ids, ("e1", "e2"))
        self.assertIn("not proof", report.limitations[1])

    def test_numeric_interval_contradictions_are_detected(self):
        report = assess_structured_semantics((
            self.assertion("above", "GT", "1.12", predicate="price"),
            self.assertion("below", "LT", "1.10", ("e2",), predicate="price"),
        ), self.evidence, as_of=self.now, max_age_seconds=900)
        self.assertEqual(len(report.conflicts), 1)
        self.assertEqual(report.conflicts[0].reason, "EMPTY_NUMERIC_INTERVAL")

    def test_non_overlapping_validity_windows_do_not_conflict(self):
        report = assess_structured_semantics((
            self.assertion("old", "EQ", "BULLISH", valid_from="2026-12-12T07:00:00+00:00",
                           valid_until="2026-12-12T07:30:00+00:00"),
            self.assertion("new", "EQ", "BEARISH", valid_from="2026-12-12T07:30:00+00:00"),
        ), self.evidence, as_of=self.now, max_age_seconds=900)
        self.assertEqual(report.conflicts, ())

    def test_stale_evidence_is_not_used_for_conflict_claim(self):
        report = assess_structured_semantics((
            self.assertion("fresh", "EQ", "BULLISH", ("e1",)),
            self.assertion("stale", "EQ", "BEARISH", ("stale",)),
        ), self.evidence, as_of=self.now, max_age_seconds=900)
        self.assertEqual(report.conflicts, ())
        self.assertEqual(report.assessments[1].status, "INSUFFICIENT_EVIDENCE")

    def test_assertions_outside_as_of_window_are_excluded(self):
        report = assess_structured_semantics((
            self.assertion("future", "EQ", "BEARISH",
                           valid_from="2026-12-12T09:00:00+00:00"),
        ), self.evidence, as_of=self.now, max_age_seconds=900)
        self.assertEqual(report.assessments[0].status, "OUTSIDE_VALIDITY_WINDOW")


if __name__ == "__main__":
    unittest.main()
