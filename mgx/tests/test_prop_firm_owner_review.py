import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from mgx.prop_firm_offline_bridge import RULE_DOCUMENT_SCHEMA
from mgx.prop_firm_owner_review import (
    OwnerReviewPackageError,
    build_owner_review_package,
)
from mgx.prop_firm_rule_ledger import append_rule_snapshot
from mgx.prop_firm_source_evidence import archive_source_document


def identity_envelope():
    return {
        "schema_version": "mgx.mt5-broker-metadata.v1",
        "metadata": {
            "company": "Reviewed Broker Ltd",
            "server": "Reviewed-Demo",
            "observed_at_utc": "2026-12-09T10:05:00Z",
        },
        "aliases": [{
            "firm_id": "reviewed-firm",
            "canonical_name": "Reviewed Firm",
            "company_aliases": ["Reviewed Broker Ltd"],
            "server_aliases": ["Reviewed-Demo"],
            "official_domains": ["reviewed-firm.example"],
            "reviewed_by": "owner",
            "reviewed_at_utc": "2026-12-09T10:00:00Z",
            "evidence_ref": "owner-reviewed-evidence-001",
        }],
    }


def setup_evidence(base):
    imports = base / "imports"
    imports.mkdir(exist_ok=True)
    source = imports / "official-rules.pdf"
    source.write_bytes(b"synthetic test-only rules document")
    evidence_root = base / "evidence"
    archived = archive_source_document(source, evidence_root)
    candidate = {
        "schema_version": RULE_DOCUMENT_SCHEMA,
        "firm_id": "reviewed-firm",
        "product_id": "evaluation-two-step",
        "phase": "challenge",
        "version": "2026.1",
        "official_source_url": "https://reviewed-firm.example/rules",
        "retrieved_at_utc": "2026-12-09T10:00:00Z",
        "effective_from_utc": "2026-12-01T00:00:00Z",
        "content_sha256": archived["sha256"],
        "source_document_ref": archived["source_document_ref"],
        "imported_by": "operator",
    }
    ledger = base / "rules.jsonl"
    append_rule_snapshot(identity_envelope(), candidate, ledger, evidence_root=evidence_root)
    return evidence_root, candidate, ledger


class OwnerReviewPackageTests(unittest.TestCase):
    def test_pending_package_is_valid_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, candidate, ledger = setup_evidence(base)
            package = build_owner_review_package(identity_envelope(), candidate, ledger, evidence_root=root)
            self.assertEqual(package["schema_version"], "mgx.prop-firm-owner-review-package.v1")
            self.assertEqual(package["owner_review"]["decision"], "PENDING")
            self.assertEqual(package["package_status"], "READY_FOR_OWNER_REVIEW")
            self.assertTrue(package["source_evidence"]["valid"])
            self.assertTrue(package["ledger"]["valid"])
            self.assertFalse(package["activate_candidate"])
            self.assertFalse(package["execution_allowed"])
            self.assertFalse(package["owner_review"]["decision_is_authenticated"])

    def test_owner_accept_is_review_only_not_activation(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, candidate, ledger = setup_evidence(base)
            package = build_owner_review_package(
                identity_envelope(), candidate, ledger, evidence_root=root,
                owner_decision="ACCEPT_FOR_REVIEW", owner_actor="local-owner",
                decision_at_utc="2026-12-09T11:00:00Z",
            )
            self.assertEqual(package["owner_review"]["meaning"], "accepted_for_later_review_only")
            self.assertEqual(package["package_status"], "ACCEPTED_FOR_LATER_REVIEW")
            self.assertFalse(package["rules_activated"])
            self.assertFalse(package["execution_allowed"])

    def test_owner_reject_is_recorded_without_side_effects(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, candidate, ledger = setup_evidence(base)
            package = build_owner_review_package(
                identity_envelope(), candidate, ledger, evidence_root=root,
                owner_decision="REJECT", owner_actor="local-owner",
                decision_at_utc="2026-12-09T11:00:00Z",
            )
            self.assertEqual(package["owner_review"]["meaning"], "rejected_by_recorded_operator")
            self.assertEqual(package["package_status"], "REJECTED_BY_RECORDED_OPERATOR")
            self.assertFalse(package["activate_candidate"])

    def test_missing_source_evidence_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, candidate, ledger = setup_evidence(base)
            (root / candidate["source_document_ref"]).unlink()
            with self.assertRaises(OwnerReviewPackageError):
                build_owner_review_package(identity_envelope(), candidate, ledger, evidence_root=root)

    def test_changed_source_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, candidate, ledger = setup_evidence(base)
            (root / candidate["source_document_ref"]).write_bytes(b"changed")
            with self.assertRaises(OwnerReviewPackageError):
                build_owner_review_package(identity_envelope(), candidate, ledger, evidence_root=root)

    def test_invalid_ledger_chain_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, candidate, ledger = setup_evidence(base)
            event = json.loads(ledger.read_text().splitlines()[0])
            event["assessment_reason"] = "tampered"
            ledger.write_text(json.dumps(event) + "\n")
            with self.assertRaises(OwnerReviewPackageError):
                build_owner_review_package(identity_envelope(), candidate, ledger, evidence_root=root)

    def test_identity_mismatch_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, candidate, ledger = setup_evidence(base)
            other = identity_envelope()
            other["metadata"]["company"] = "Unrecognized Broker"
            other["metadata"]["server"] = "Unknown"
            with self.assertRaises(OwnerReviewPackageError):
                build_owner_review_package(other, candidate, ledger, evidence_root=root)

    def test_product_or_phase_scope_mismatch_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, candidate, ledger = setup_evidence(base)
            candidate["phase"] = "funded"
            with self.assertRaises(OwnerReviewPackageError):
                build_owner_review_package(identity_envelope(), candidate, ledger, evidence_root=root)

    def test_candidate_must_exist_in_verified_ledger(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, candidate, ledger = setup_evidence(base)
            candidate["version"] = "unledgered"
            with self.assertRaises(OwnerReviewPackageError):
                build_owner_review_package(identity_envelope(), candidate, ledger, evidence_root=root)

    def test_package_is_deterministic_for_same_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, candidate, ledger = setup_evidence(base)
            first = build_owner_review_package(identity_envelope(), candidate, ledger, evidence_root=root)
            second = build_owner_review_package(identity_envelope(), candidate, ledger, evidence_root=root)
            self.assertEqual(first, second)

    def test_package_contains_no_raw_account_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, candidate, ledger = setup_evidence(base)
            encoded = json.dumps(build_owner_review_package(
                identity_envelope(), candidate, ledger, evidence_root=root,
            ))
            self.assertNotIn("Reviewed Broker Ltd", encoded)
            self.assertNotIn("Reviewed-Demo", encoded)
            self.assertNotIn("account_number", encoded)


    def test_decision_timestamp_must_be_utc(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, candidate, ledger = setup_evidence(base)
            with self.assertRaisesRegex(OwnerReviewPackageError, "decision_timestamp_must_be_utc"):
                build_owner_review_package(
                    identity_envelope(), candidate, ledger, evidence_root=root,
                    owner_decision="ACCEPT_FOR_REVIEW", owner_actor="local-owner",
                    decision_at_utc="2026-12-09T12:00:00+01:00",
                )

    def test_non_pending_decision_requires_actor_and_timestamp(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, candidate, ledger = setup_evidence(base)
            with self.assertRaises(OwnerReviewPackageError):
                build_owner_review_package(
                    identity_envelope(), candidate, ledger, evidence_root=root,
                    owner_decision="ACCEPT_FOR_REVIEW",
                )


if __name__ == "__main__":
    unittest.main()
