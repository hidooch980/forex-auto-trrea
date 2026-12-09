import unittest
from mgx.mt5_export_diff_review_dossier import ExportDiffDossierError, build_mt5_export_diff_review_dossier
def evidence(label): return {"manifest_ref":f"evidence/{label}.json","normalized_sha256":"a"*64,"raw_sha256":"b"*64,"mapping_version":"v1"}
def report(**overrides):
    value={"schema":"mgx.mt5-independent-export-diff.v1","status":"DEAL_SET_DIFFERENCES_FOUND","earlier_deals":2,"later_deals":2,"unchanged_deals":0,"added_in_later":["2"],"removed_from_later":["1"],"changed_deals":[{"deal":"3","fields":["commission","profit"]}],"completeness":"NOT_VERIFIED","difference_cause":"NOT_INFERRED","scope":{"account":"123456","server":"Demo","currency":"USD","period_start":"2026-12-01T00:00:00Z","period_end":"2026-12-09T00:00:00Z","timezone":"UTC"},"earlier_evidence":evidence("earlier"),"later_evidence":evidence("later"),"execution_allowed":False,"limitations":["synthetic fixture"]}
    value.update(overrides); return value
class MT5ExportDiffReviewDossierTests(unittest.TestCase):
    def test_builds_pending_itemized_review_dossier(self):
        d=build_mt5_export_diff_review_dossier(report()); self.assertEqual(d["dossier_status"],"READY_FOR_HUMAN_REVIEW"); self.assertEqual([x["item_id"] for x in d["review_items"]],["ADDED:2","REMOVED:1","CHANGED:3"]); self.assertTrue(all(x["review_status"]=="PENDING" for x in d["review_items"])); self.assertFalse(d["execution_allowed"]); self.assertFalse(d["financial_ledger_mutation_allowed"]); self.assertEqual(d["overall_disposition"],"PENDING")
    def test_identical_exports_require_scope_acknowledgement(self):
        r=report(status="IDENTICAL_DEAL_SETS",earlier_deals=1,later_deals=1,unchanged_deals=1,added_in_later=[],removed_from_later=[],changed_deals=[]); d=build_mt5_export_diff_review_dossier(r); self.assertEqual(d["dossier_status"],"IDENTICAL_EXPORTS_REQUIRE_SCOPE_ACK"); self.assertEqual(d["review_items"],[])
    def test_rejects_claimed_completeness_or_inferred_cause(self):
        with self.assertRaisesRegex(ExportDiffDossierError,"safety_invariant"): build_mt5_export_diff_review_dossier(report(completeness="VERIFIED"))
    def test_rejects_status_conflicting_with_details(self):
        with self.assertRaisesRegex(ExportDiffDossierError,"status_conflicts"): build_mt5_export_diff_review_dossier(report(status="IDENTICAL_DEAL_SETS"))
    def test_rejects_invalid_hash(self):
        r=report(); r["earlier_evidence"]["raw_sha256"]="bad"
        with self.assertRaisesRegex(ExportDiffDossierError,"raw_sha256_invalid"): build_mt5_export_diff_review_dossier(r)
    def test_rejects_duplicate_changed_fields(self):
        with self.assertRaisesRegex(ExportDiffDossierError,"changed_deal_fields_invalid"): build_mt5_export_diff_review_dossier(report(changed_deals=[{"deal":"3","fields":["profit","profit"]}]))
    def test_dossier_hash_is_deterministic(self):
        self.assertEqual(build_mt5_export_diff_review_dossier(report())["dossier_sha256"],build_mt5_export_diff_review_dossier(report())["dossier_sha256"])
if __name__=="__main__": unittest.main()