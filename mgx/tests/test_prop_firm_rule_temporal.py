import unittest
from mgx.prop_firm_rule_temporal import RuleTemporalError, assess_rule_snapshot_timeline, assess_snapshot_set_conflicts

def snap(version="v1", digest="a", retrieved="2026-12-01T00:00:00Z", effective="2026-12-01T00:00:00Z", phase="challenge"):
    return {"schema_version":"mgx.prop-rule-document.v1","firm_id":"firm-a","product_id":"two-step","phase":phase,"version":version,"official_source_url":"https://firm.example/rules","retrieved_at_utc":retrieved,"effective_from_utc":effective,"content_sha256":digest*64,"source_document_ref":f"archive/{version}.pdf","imported_by":"operator"}

class TemporalTests(unittest.TestCase):
    def test_initial_snapshot_review(self):
        self.assertEqual(assess_rule_snapshot_timeline(snap(),as_of_utc="2026-12-09T12:00:00Z")["status"],"INITIAL_SNAPSHOT_REQUIRES_REVIEW")
    def test_future_effective(self):
        self.assertEqual(assess_rule_snapshot_timeline(snap(effective="2027-01-01T00:00:00Z"),as_of_utc="2026-12-09T12:00:00Z")["status"],"NOT_YET_EFFECTIVE")
    def test_future_retrieval_rejected(self):
        self.assertEqual(assess_rule_snapshot_timeline(snap(retrieved="2026-12-10T00:00:00Z"),as_of_utc="2026-12-09T12:00:00Z")["status"],"INVALID_FUTURE_RETRIEVAL")
    def test_scheduled_successor(self):
        r=assess_rule_snapshot_timeline(snap("v2","b","2026-12-08T00:00:00Z","2026-12-15T00:00:00Z"),current_snapshot=snap(),as_of_utc="2026-12-09T12:00:00Z")
        self.assertEqual(r["status"],"SCHEDULED_SUCCESSOR_NOT_YET_EFFECTIVE")
    def test_effective_successor_still_review_only(self):
        r=assess_rule_snapshot_timeline(snap("v2","b","2026-12-08T00:00:00Z","2026-12-05T00:00:00Z"),current_snapshot=snap(),as_of_utc="2026-12-09T12:00:00Z")
        self.assertEqual(r["status"],"EFFECTIVE_SUCCESSOR_PENDING_REVIEW"); self.assertFalse(r["execution_allowed"])
    def test_retroactive_conflict(self):
        self.assertEqual(assess_rule_snapshot_timeline(snap("v2","b","2026-12-08T00:00:00Z","2026-11-30T00:00:00Z"),current_snapshot=snap(),as_of_utc="2026-12-09T12:00:00Z")["status"],"RETROACTIVE_EFFECTIVE_DATE_CONFLICT")
    def test_same_date_conflict(self):
        self.assertEqual(assess_rule_snapshot_timeline(snap("v2","b"),current_snapshot=snap(),as_of_utc="2026-12-09T12:00:00Z")["status"],"SAME_EFFECTIVE_DATE_CONFLICT")
    def test_phase_mismatch_rejected(self):
        with self.assertRaisesRegex(RuleTemporalError,"scope_mismatch"):
            assess_rule_snapshot_timeline(snap("v2","b",phase="funded"),current_snapshot=snap(),as_of_utc="2026-12-09T12:00:00Z")
    def test_timezone_required(self):
        with self.assertRaisesRegex(RuleTemporalError,"must_be_utc"):
            assess_rule_snapshot_timeline(snap(),as_of_utc="2026-12-09T12:00:00")
    def test_expiry_not_invented(self):
        self.assertEqual(assess_rule_snapshot_timeline(snap(),as_of_utc="2026-12-09T12:00:00Z")["expiry_status"],"NOT_DEFINED_BY_SOURCE_SCHEMA")
    def test_version_reuse_conflict(self):
        r=assess_snapshot_set_conflicts([snap("v1","a"),snap("v1","b",effective="2026-12-02T00:00:00Z")])
        self.assertEqual(r["conflict_status"],"CONFLICT_DETECTED")
        self.assertEqual(r["conflicts"][0]["conflict_type"],"VERSION_REUSED_WITH_DIFFERENT_CONTENT")
    def test_same_effective_date_conflict_scan(self):
        self.assertEqual(assess_snapshot_set_conflicts([snap(),snap("v2","b")])["conflict_status"],"CONFLICT_DETECTED")
    def test_other_phase_not_compared(self):
        self.assertEqual(assess_snapshot_set_conflicts([snap(),snap("v1","b",phase="funded")])["conflict_status"],"NO_PAIRWISE_CONFLICT_DETECTED")
    def test_unknown_field_rejected(self):
        x=snap(); x["expires_at_utc"]="2027-01-01T00:00:00Z"
        with self.assertRaisesRegex(RuleTemporalError,"fields_invalid"):
            assess_rule_snapshot_timeline(x,as_of_utc="2026-12-09T12:00:00Z")

if __name__=="__main__": unittest.main()
