import tempfile
import unittest
from pathlib import Path

from mgx.mt5_export_diff_review_dossier import build_mt5_export_diff_review_dossier
from mgx.mt5_review_decision_ledger import append_review_decision
from mgx.mt5_review_status_report import build_review_status_report


def dossier_fixture():
    report = {
        "schema": "mgx.mt5-independent-export-diff.v1",
        "status": "DEAL_SET_DIFFERENCES_FOUND",
        "earlier_deals": 1, "later_deals": 2, "unchanged_deals": 1,
        "added_in_later": ["22"], "removed_from_later": [],
        "changed_deals": [{"deal": "11", "fields": ["profit"]}],
        "completeness": "NOT_VERIFIED", "difference_cause": "NOT_INFERRED",
        "scope": {"account": "123", "server": "Demo", "currency": "USD",
                  "period_start": "2026-12-01T00:00:00Z",
                  "period_end": "2026-12-09T00:00:00Z", "timezone": "UTC"},
        "earlier_evidence": {"manifest_ref": "old.json", "normalized_sha256": "a"*64,
                             "raw_sha256": "b"*64, "mapping_version": "v1"},
        "later_evidence": {"manifest_ref": "new.json", "normalized_sha256": "c"*64,
                           "raw_sha256": "d"*64, "mapping_version": "v1"},
        "execution_allowed": False, "limitations": ["synthetic"],
    }
    return build_mt5_export_diff_review_dossier(report)


class MT5ReviewStatusReportTests(unittest.TestCase):
    def test_empty_ledger_reports_all_items_pending(self):
        dossier = dossier_fixture()
        with tempfile.TemporaryDirectory() as tmp:
            report = build_review_status_report(dossier, Path(tmp) / "missing.jsonl")
        self.assertEqual(report["review_status"], "REVIEW_INCOMPLETE")
        self.assertEqual(report["summary"]["pending_items"], 2)
        self.assertEqual(report["summary"]["decided_items"], 0)

    def test_partial_decisions_report_pending_and_decided(self):
        dossier = dossier_fixture()
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "decisions.jsonl"
            append_review_decision(
                dossier, ledger, item_id="ADDED:22", decision="REQUIRES_MORE_EVIDENCE",
                reviewer_label="operator", rationale="Need source statement.",
                evidence_refs=["archive/raw.csv#row-3"],
                decided_at_utc="2026-12-09T10:00:00Z",
            )
            report = build_review_status_report(dossier, ledger)
        self.assertEqual(report["summary"]["decided_items"], 1)
        self.assertEqual(report["summary"]["pending_items"], 1)
        self.assertEqual(report["items"][0]["status"], "DECISION_RECORDED")
        self.assertEqual(report["items"][1]["status"], "PENDING_REVIEW")

    def test_all_decisions_does_not_claim_source_validity(self):
        dossier = dossier_fixture()
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "decisions.jsonl"
            for item_id in ("ADDED:22", "CHANGED:11"):
                append_review_decision(
                    dossier, ledger, item_id=item_id, decision="UNABLE_TO_DETERMINE",
                    reviewer_label="operator", rationale="Evidence insufficient.",
                    evidence_refs=[], decided_at_utc="2026-12-09T10:00:00Z",
                )
            report = build_review_status_report(dossier, ledger)
        self.assertEqual(report["review_status"], "ALL_ITEMS_HAVE_RECORDED_DECISIONS")
        self.assertEqual(report["source_authenticity"], "NOT_VERIFIED")
        self.assertEqual(report["scope"], dossier["scope"])
        self.assertEqual(report["evidence"], dossier["evidence"])
        self.assertEqual(report["source_diff_sha256"], dossier["source_diff_sha256"])
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["financial_ledger_mutation_allowed"])
        self.assertTrue(report["decision_is_reviewer_assertion"])
        self.assertFalse(report["evidence_refs_verified"])
        self.assertEqual(report["decision_effect"], "REVIEW_ONLY_NO_FINANCIAL_MUTATION")
        self.assertFalse(report["items"][0]["evidence_refs_verified"])

    def test_tampered_ledger_blocks_report(self):
        dossier = dossier_fixture()
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "decisions.jsonl"
            append_review_decision(
                dossier, ledger, item_id="ADDED:22", decision="NO_ACTION_REQUIRED",
                reviewer_label="operator", rationale="Checked.",
                evidence_refs=[], decided_at_utc="2026-12-09T10:00:00Z",
            )
            ledger.write_text(ledger.read_text(encoding="utf-8").replace("Checked.", "Tampered."), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "event_hash_mismatch"):
                build_review_status_report(dossier, ledger)


if __name__ == "__main__":
    unittest.main()
