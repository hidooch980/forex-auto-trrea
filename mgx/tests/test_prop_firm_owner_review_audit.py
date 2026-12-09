import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from mgx.prop_firm_owner_review import build_owner_review_package
from mgx.prop_firm_owner_review_audit import audit_owner_review_package
from mgx.tests.test_prop_firm_owner_review import identity_envelope, setup_evidence


class OwnerReviewPackageAuditTests(unittest.TestCase):
    def make_package(self, base):
        root, candidate, ledger = setup_evidence(base)
        return build_owner_review_package(identity_envelope(), candidate, ledger, evidence_root=root)

    def resign(self, package):
        package.pop("package_sha256", None)
        canonical = json.dumps(package, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        package["package_sha256"] = hashlib.sha256(canonical).hexdigest()

    def test_valid_package_passes_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            report = audit_owner_review_package(self.make_package(Path(directory)))
            self.assertEqual(report["audit_status"], "PASS")
            self.assertEqual(report["errors"], [])
            self.assertFalse(report["execution_allowed"])

    def test_package_tampering_without_rehash_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            package = self.make_package(Path(directory))
            package["identity"]["firm_id"] = "altered"
            report = audit_owner_review_package(package)
            self.assertEqual(report["audit_status"], "FAIL")
            self.assertIn("package_sha256_mismatch", report["errors"])

    def test_execution_flag_fails_even_if_package_is_rehashed(self):
        with tempfile.TemporaryDirectory() as directory:
            package = self.make_package(Path(directory))
            package["execution_allowed"] = True
            self.resign(package)
            report = audit_owner_review_package(package)
            self.assertIn("execution_allowed_must_be_false", report["errors"])

    def test_activation_flag_fails_even_if_package_is_rehashed(self):
        with tempfile.TemporaryDirectory() as directory:
            package = self.make_package(Path(directory))
            package["rules_activated"] = True
            self.resign(package)
            report = audit_owner_review_package(package)
            self.assertIn("rules_activated_must_be_false", report["errors"])

    def test_decision_status_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            package = self.make_package(Path(directory))
            package["package_status"] = "ACCEPTED_FOR_LATER_REVIEW"
            self.resign(package)
            report = audit_owner_review_package(package)
            self.assertIn("package_status_decision_mismatch", report["errors"])

    def test_claimed_owner_authentication_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            package = self.make_package(Path(directory))
            package["owner_review"]["decision_is_authenticated"] = True
            self.resign(package)
            report = audit_owner_review_package(package)
            self.assertIn("owner_decision_must_not_claim_authentication", report["errors"])

    def test_non_utc_owner_timestamp_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            package = self.make_package(Path(directory))
            package["owner_review"].update({
                "decision": "ACCEPT_FOR_REVIEW",
                "actor_label": "local-owner",
                "decided_at_utc": "2026-12-09T12:00:00+01:00",
                "meaning": "accepted_for_later_review_only",
            })
            package["package_status"] = "ACCEPTED_FOR_LATER_REVIEW"
            self.resign(package)
            report = audit_owner_review_package(package)
            self.assertIn("owner_decision_timestamp_not_utc", report["errors"])

    def test_unknown_top_level_fields_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            package = self.make_package(Path(directory))
            package["account_number"] = "synthetic-secret"
            self.resign(package)
            report = audit_owner_review_package(package)
            self.assertIn("top_level_fields_mismatch", report["errors"])

    def test_invalid_source_or_ledger_evidence_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            package = self.make_package(Path(directory))
            package["source_evidence"]["valid"] = False
            package["ledger"]["valid"] = False
            self.resign(package)
            report = audit_owner_review_package(package)
            self.assertIn("source_evidence_not_valid", report["errors"])
            self.assertIn("ledger_not_valid", report["errors"])


    def test_malformed_nested_section_fails_without_crashing(self):
        with tempfile.TemporaryDirectory() as directory:
            package = self.make_package(Path(directory))
            package["rule_snapshot"] = ["malformed"]
            self.resign(package)
            report = audit_owner_review_package(package)
            self.assertEqual(report["audit_status"], "FAIL")
            self.assertIn("rule_snapshot_fields_invalid", report["errors"])

    def test_boolean_counters_are_not_accepted_as_integers(self):
        with tempfile.TemporaryDirectory() as directory:
            package = self.make_package(Path(directory))
            package["ledger"]["event_count"] = True
            self.resign(package)
            report = audit_owner_review_package(package)
            self.assertIn("ledger_event_count_invalid", report["errors"])

    def test_non_object_package_fails(self):
        report = audit_owner_review_package(["not", "an", "object"])
        self.assertEqual(report["audit_status"], "FAIL")
        self.assertIn("package_must_be_object", report["errors"])


if __name__ == "__main__":
    unittest.main()
