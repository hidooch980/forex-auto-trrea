import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from mgx.mt5_export_diff_review_dossier import build_mt5_export_diff_review_dossier
from mgx.mt5_review_decision_ledger import (
    ReviewDecisionLedgerError, append_review_decision, verify_review_decision_ledger,
)


def make_dossier():
    report = {
        "schema": "mgx.mt5-independent-export-diff.v1",
        "status": "DEAL_SET_DIFFERENCES_FOUND",
        "earlier_deals": 0, "later_deals": 1, "unchanged_deals": 0,
        "added_in_later": ["2"], "removed_from_later": [],
        "changed_deals": [],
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



def rehash_dossier(dossier):
    unsigned = {key: value for key, value in dossier.items() if key != "dossier_sha256"}
    canonical = json.dumps(
        unsigned, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    dossier["dossier_sha256"] = hashlib.sha256(canonical).hexdigest()
    return dossier

class MT5ReviewDecisionLedgerTests(unittest.TestCase):
    def test_append_and_verify_one_decision(self):
        dossier = make_dossier()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "decisions.jsonl"
            result = append_review_decision(
                dossier, path, item_id="ADDED:2", decision="REQUIRES_MORE_EVIDENCE",
                reviewer_label="operator-1", rationale="Need original statement row.",
                evidence_refs=["archive/statement.csv#row-4"],
                decided_at_utc="2026-12-09T10:00:00Z",
            )
            self.assertTrue(result["valid"])
            self.assertEqual(result["event_count"], 1)
            self.assertEqual(result["pending_item_ids"], [])
            verified = verify_review_decision_ledger(path, dossier)
            self.assertFalse(verified["reviewer_identity_authenticated"])
            self.assertFalse(verified["execution_allowed"])
            self.assertTrue(verified["decision_is_reviewer_assertion"])
            self.assertFalse(verified["evidence_refs_verified"])
            self.assertEqual(verified["decision_effect"], "REVIEW_ONLY_NO_FINANCIAL_MUTATION")

    def test_duplicate_decision_for_item_rejected(self):
        dossier = make_dossier()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "decisions.jsonl"
            args = dict(item_id="ADDED:2", decision="NO_ACTION_REQUIRED",
                        reviewer_label="operator", rationale="Reviewed.",
                        evidence_refs=[], decided_at_utc="2026-12-09T10:00:00Z")
            append_review_decision(dossier, path, **args)
            with self.assertRaisesRegex(ReviewDecisionLedgerError, "already_has_decision"):
                append_review_decision(dossier, path, **args)

    def test_rejects_rehashed_dossier_that_enables_execution(self):
        dossier = make_dossier()
        dossier["execution_allowed"] = True
        unsigned = {key: value for key, value in dossier.items() if key != "dossier_sha256"}
        canonical = json.dumps(
            unsigned, ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
        dossier["dossier_sha256"] = hashlib.sha256(canonical).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ReviewDecisionLedgerError, "dossier_safety_invariant_failed:execution_allowed"):
                verify_review_decision_ledger(Path(tmp) / "ledger.jsonl", dossier)

    def test_rejects_dossier_hash_mismatch(self):
        dossier = make_dossier()
        dossier["scope"]["server"] = "tampered"
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ReviewDecisionLedgerError, "dossier_hash_mismatch"):
                verify_review_decision_ledger(Path(tmp) / "ledger.jsonl", dossier)

    def test_rejects_non_utc_timestamp(self):
        dossier = make_dossier()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ReviewDecisionLedgerError, "must_be_utc"):
                append_review_decision(
                    dossier, Path(tmp) / "ledger.jsonl", item_id="ADDED:2",
                    decision="NO_ACTION_REQUIRED", reviewer_label="operator",
                    rationale="Reviewed.", evidence_refs=[],
                    decided_at_utc="2026-12-09T10:00:00+02:00",
                )

    def test_rejects_rehashed_event_that_enables_execution(self):
        dossier = make_dossier()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "decisions.jsonl"
            append_review_decision(
                dossier, path, item_id="ADDED:2", decision="UNABLE_TO_DETERMINE",
                reviewer_label="operator", rationale="Insufficient source material.",
                evidence_refs=[], decided_at_utc="2026-12-09T10:00:00Z",
            )
            event = json.loads(path.read_text(encoding="utf-8"))
            event["execution_allowed"] = True
            unsigned = {key: value for key, value in event.items() if key != "event_hash"}
            canonical = json.dumps(
                unsigned, ensure_ascii=False, sort_keys=True,
                separators=(",", ":"), allow_nan=False,
            ).encode("utf-8")
            event["event_hash"] = hashlib.sha256(canonical).hexdigest()
            path.write_text(json.dumps(event, sort_keys=True) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ReviewDecisionLedgerError, "execution_safety_invariant_failed"):
                verify_review_decision_ledger(path, dossier)

    def test_rejects_rehashed_event_that_claims_evidence_refs_verified(self):
        dossier = make_dossier()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "decisions.jsonl"
            append_review_decision(
                dossier, path, item_id="ADDED:2", decision="CONFIRMED_SOURCE_DIFFERENCE",
                reviewer_label="operator", rationale="Reviewer assertion only.",
                evidence_refs=["not-checked.txt"], decided_at_utc="2026-12-09T10:00:00Z",
            )
            event = json.loads(path.read_text(encoding="utf-8"))
            event["evidence_refs_verified"] = True
            unsigned = {key: value for key, value in event.items() if key != "event_hash"}
            canonical = json.dumps(
                unsigned, ensure_ascii=False, sort_keys=True,
                separators=(",", ":"), allow_nan=False,
            ).encode("utf-8")
            event["event_hash"] = hashlib.sha256(canonical).hexdigest()
            path.write_text(json.dumps(event, sort_keys=True) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ReviewDecisionLedgerError, "evidence_reference_verification_claim_invalid"):
                verify_review_decision_ledger(path, dossier)


    def test_rejects_rehashed_dossier_with_naive_period(self):
        dossier = make_dossier()
        dossier["scope"]["period_start"] = "2026-12-01T00:00:00"
        rehash_dossier(dossier)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ReviewDecisionLedgerError, "period_must_be_timezone_aware"):
                verify_review_decision_ledger(Path(tmp) / "ledger.jsonl", dossier)

    def test_rejects_rehashed_dossier_with_inconsistent_deal_counts(self):
        dossier = make_dossier()
        dossier["comparison_summary"]["earlier_deals"] = 1
        rehash_dossier(dossier)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ReviewDecisionLedgerError, "earlier_count_inconsistent"):
                verify_review_decision_ledger(Path(tmp) / "ledger.jsonl", dossier)

    def test_rejects_rehashed_dossier_when_review_items_do_not_match_summary(self):
        dossier = make_dossier()
        dossier["review_items"] = []
        rehash_dossier(dossier)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ReviewDecisionLedgerError, "review_item_count_mismatch"):
                verify_review_decision_ledger(Path(tmp) / "ledger.jsonl", dossier)

    def test_detects_tampering(self):
        dossier = make_dossier()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.jsonl"
            append_review_decision(
                dossier, path, item_id="ADDED:2", decision="UNABLE_TO_DETERMINE",
                reviewer_label="operator", rationale="Insufficient source material.",
                evidence_refs=[], decided_at_utc="2026-12-09T10:00:00Z",
            )
            event = json.loads(path.read_text(encoding="utf-8"))
            event["rationale"] = "altered"
            path.write_text(json.dumps(event) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ReviewDecisionLedgerError, "event_hash_mismatch"):
                verify_review_decision_ledger(path, dossier)


if __name__ == "__main__":
    unittest.main()
