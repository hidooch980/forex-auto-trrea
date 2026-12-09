import unittest
from mgx.prop_firm_temporal_review_dossier import (
    TemporalReviewDossierError, build_temporal_rule_review_dossier,
)
from mgx.tests.test_prop_firm_rule_change_dossier import package, diff_report
from mgx.prop_firm_rule_temporal import TIMELINE_SCHEMA


def temporal(status="EFFECTIVE_SUCCESSOR_PENDING_REVIEW"):
    return {
        "schema_version": TIMELINE_SCHEMA, "assessment_time_utc": "2026-12-09T12:00:00Z",
        "status": status, "reason": "human_review_required",
        "scope": {"firm_id": "firm-a", "product_id": "two-step", "phase": "challenge"},
        "current_snapshot": {"version": "v1", "content_sha256": "a" * 64,
                             "retrieved_at_utc": "2026-12-01T00:00:00Z",
                             "effective_from_utc": "2026-12-01T00:00:00Z"},
        "candidate_snapshot": {"version": "v2", "content_sha256": "b" * 64,
                               "retrieved_at_utc": "2026-12-09T10:00:00Z",
                               "effective_from_utc": "2026-12-05T00:00:00Z"},
        "expiry_status": "NOT_DEFINED_BY_SOURCE_SCHEMA", "source_conflict_scan": "PAIRWISE_ONLY",
        "owner_review_required": True, "rules_activated": False,
        "execution_allowed": False, "network_access_used": False,
    }


def conflicts(status="NO_PAIRWISE_CONFLICT_DETECTED", rows=None):
    return {"schema_version": TIMELINE_SCHEMA, "conflict_status": status,
            "conflicts": rows or [], "snapshot_count": 2, "owner_review_required": True,
            "rules_activated": False, "execution_allowed": False}


class TemporalReviewDossierTests(unittest.TestCase):
    def build(self, t=None, c=None):
        return build_temporal_rule_review_dossier(package(), diff_report(), t or temporal(), c or conflicts())

    def test_builds_review_only_combined_dossier(self):
        result = self.build()
        self.assertEqual(result["dossier_status"], "READY_FOR_HUMAN_REVIEW")
        self.assertFalse(result["rules_activated"])
        self.assertFalse(result["execution_allowed"])

    def test_conflict_blocks_owner_review_progression(self):
        result = self.build(c=conflicts("CONFLICT_DETECTED", [{"conflict_type": "VERSION_REUSED_WITH_DIFFERENT_CONTENT"}]))
        self.assertEqual(result["dossier_status"], "BLOCKED_PENDING_SOURCE_REVIEW")

    def test_retroactive_date_conflict_blocks(self):
        self.assertEqual(self.build(t=temporal("RETROACTIVE_EFFECTIVE_DATE_CONFLICT"))["dossier_status"],
                         "BLOCKED_PENDING_SOURCE_REVIEW")

    def test_rejects_scope_mismatch(self):
        t = temporal()
        t["scope"]["phase"] = "funded"
        with self.assertRaisesRegex(TemporalReviewDossierError, "scope_mismatch"):
            self.build(t=t)

    def test_rejects_candidate_hash_mismatch(self):
        t = temporal()
        t["candidate_snapshot"]["content_sha256"] = "c" * 64
        with self.assertRaisesRegex(TemporalReviewDossierError, "temporal_candidate_hash_mismatch"):
            self.build(t=t)

    def test_rejects_activation_or_execution_flags(self):
        t = temporal()
        t["execution_allowed"] = True
        with self.assertRaisesRegex(TemporalReviewDossierError, "execution_allowed_invariant"):
            self.build(t=t)

    def test_conflict_status_requires_conflict_evidence(self):
        with self.assertRaisesRegex(TemporalReviewDossierError, "empty_conflict_list"):
            self.build(c=conflicts("CONFLICT_DETECTED"))

    def test_rejects_current_snapshot_hash_mismatch(self):
        t = temporal()
        t["current_snapshot"]["content_sha256"] = "f" * 64
        with self.assertRaisesRegex(TemporalReviewDossierError, "temporal_current_hash_mismatch"):
            self.build(t=t)

    def test_rejects_current_snapshot_version_mismatch(self):
        t = temporal()
        t["current_snapshot"]["version"] = "wrong-version"
        with self.assertRaisesRegex(TemporalReviewDossierError, "temporal_current_version_mismatch"):
            self.build(t=t)

    def test_rejects_non_string_candidate_hash_without_crashing(self):
        t = temporal()
        t["candidate_snapshot"]["content_sha256"] = None
        with self.assertRaisesRegex(TemporalReviewDossierError, "temporal_candidate_hash_invalid"):
            self.build(t=t)

    def test_future_effective_candidate_is_blocked(self):
        result = self.build(t=temporal("NOT_YET_EFFECTIVE"))
        self.assertEqual(result["dossier_status"], "BLOCKED_PENDING_SOURCE_REVIEW")

    def test_scheduled_successor_is_blocked(self):
        result = self.build(t=temporal("SCHEDULED_SUCCESSOR_NOT_YET_EFFECTIVE"))
        self.assertEqual(result["dossier_status"], "BLOCKED_PENDING_SOURCE_REVIEW")

    def test_rejects_naive_assessment_timestamp(self):
        t = temporal()
        t["assessment_time_utc"] = "2026-12-09T12:00:00"
        with self.assertRaisesRegex(TemporalReviewDossierError, "assessment_time_utc_must_be_utc"):
            self.build(t=t)

    def test_rejects_conflict_list_status_inconsistency(self):
        with self.assertRaisesRegex(TemporalReviewDossierError, "status_conflicts_with_evidence"):
            self.build(c=conflicts("NO_PAIRWISE_CONFLICT_DETECTED", [{"conflict_type": "fake"}]))


if __name__ == "__main__":
    unittest.main()
