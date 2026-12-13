import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from mgx.prop_firm_rule_ledger import (
    RuleLedgerError,
    append_rule_snapshot,
    verify_ledger,
)
from mgx.prop_firm_offline_bridge import RULE_DOCUMENT_SCHEMA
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


def archived_snapshot(base, content=b"official rules document", version="2026.1"):
    imports = base / "imports"
    imports.mkdir(exist_ok=True)
    source = imports / f"{version}.pdf"
    source.write_bytes(content)
    evidence_root = base / "evidence"
    archived = archive_source_document(source, evidence_root)
    return {
        "schema_version": RULE_DOCUMENT_SCHEMA,
        "firm_id": "reviewed-firm",
        "product_id": "evaluation-two-step",
        "phase": "challenge",
        "version": version,
        "official_source_url": "https://reviewed-firm.example/rules",
        "retrieved_at_utc": "2026-12-09T10:00:00Z",
        "effective_from_utc": "2026-12-01T00:00:00Z",
        "content_sha256": archived["sha256"],
        "source_document_ref": archived["source_document_ref"],
        "imported_by": "operator",
    }


class PropRuleLedgerTests(unittest.TestCase):
    def test_append_requires_real_archived_source_and_verifies_chain(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "evidence"
            candidate = archived_snapshot(base)
            result = append_rule_snapshot(
                identity_envelope(), candidate, base / "rules.jsonl", evidence_root=root,
            )
            self.assertTrue(result["appended"])
            self.assertTrue(result["valid"])
            self.assertEqual(result["event_count"], 1)
            self.assertFalse(result["execution_allowed"])
            self.assertFalse(result["rules_activated"])
            self.assertTrue(verify_ledger(base / "rules.jsonl", evidence_root=root)["valid"])

    def test_missing_source_is_not_appended(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            candidate = archived_snapshot(base)
            candidate["source_document_ref"] = "archive/missing.pdf"
            with self.assertRaisesRegex(RuleLedgerError, "candidate_source_evidence_invalid"):
                append_rule_snapshot(
                    identity_envelope(), candidate, base / "rules.jsonl",
                    evidence_root=base / "evidence",
                )
            self.assertFalse((base / "rules.jsonl").exists())

    def test_declared_hash_must_match_archived_file_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            candidate = archived_snapshot(base)
            candidate["content_sha256"] = "f" * 64
            with self.assertRaisesRegex(RuleLedgerError, "candidate_source_evidence_invalid"):
                append_rule_snapshot(
                    identity_envelope(), candidate, base / "rules.jsonl",
                    evidence_root=base / "evidence",
                )
            self.assertFalse((base / "rules.jsonl").exists())

    def test_archived_file_changed_after_append_fails_ledger_verification(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "evidence"
            candidate = archived_snapshot(base)
            append_rule_snapshot(
                identity_envelope(), candidate, base / "rules.jsonl", evidence_root=root,
            )
            (root / candidate["source_document_ref"]).write_bytes(b"tampered bytes")
            with self.assertRaisesRegex(RuleLedgerError, "source_evidence_invalid_at"):
                verify_ledger(base / "rules.jsonl", evidence_root=root)

    def test_duplicate_snapshot_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "evidence"
            candidate = archived_snapshot(base)
            path = base / "rules.jsonl"
            first = append_rule_snapshot(identity_envelope(), candidate, path, evidence_root=root)
            second = append_rule_snapshot(identity_envelope(), candidate, path, evidence_root=root)
            self.assertTrue(first["appended"])
            self.assertFalse(second["appended"])
            self.assertTrue(second["duplicate"])
            self.assertEqual(second["event_count"], 1)

    def test_changed_snapshot_appends_second_linked_event(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "evidence"
            first_snapshot = archived_snapshot(base, b"official rules v1", "2026.1")
            path = base / "rules.jsonl"
            append_rule_snapshot(identity_envelope(), first_snapshot, path, evidence_root=root)
            second_snapshot = archived_snapshot(base, b"official rules v2", "2026.2")
            result = append_rule_snapshot(
                identity_envelope(), second_snapshot, path, evidence_root=root,
                current_snapshot=first_snapshot,
            )
            self.assertTrue(result["appended"])
            self.assertEqual(result["event_count"], 2)
            events = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual(events[1]["previous_event_hash"], events[0]["event_hash"])

    def test_tampering_with_ledger_is_detected(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            candidate = archived_snapshot(base)
            path = base / "rules.jsonl"
            append_rule_snapshot(identity_envelope(), candidate, path, evidence_root=base / "evidence")
            event = json.loads(path.read_text().strip())
            event["snapshot"]["version"] = "tampered"
            path.write_text(json.dumps(event) + "\n")
            with self.assertRaises(RuleLedgerError):
                verify_ledger(path)

    def test_unverified_identity_candidate_is_not_appended(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            candidate = archived_snapshot(base)
            candidate["firm_id"] = "wrong-firm"
            with self.assertRaises(RuleLedgerError):
                append_rule_snapshot(
                    identity_envelope(), candidate, base / "rules.jsonl",
                    evidence_root=base / "evidence",
                )
            self.assertFalse((base / "rules.jsonl").exists())

    def test_phase_and_product_scope_remain_separate(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "evidence"
            first = archived_snapshot(base, b"challenge rules", "2026.1")
            path = base / "rules.jsonl"
            append_rule_snapshot(identity_envelope(), first, path, evidence_root=root)
            funded = archived_snapshot(base, b"funded rules", "funded-v1")
            funded["phase"] = "funded"
            with self.assertRaises(RuleLedgerError):
                append_rule_snapshot(
                    identity_envelope(), funded, path, evidence_root=root,
                    current_snapshot=first,
                )
            self.assertEqual(verify_ledger(path, evidence_root=root)["event_count"], 1)

    def test_missing_or_corrupt_ledger_is_not_treated_as_empty(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            path = base / "rules.jsonl"
            path.write_text("{broken json}\n")
            candidate = archived_snapshot(base)
            with self.assertRaises(RuleLedgerError):
                append_rule_snapshot(
                    identity_envelope(), candidate, path, evidence_root=base / "evidence",
                )


if __name__ == "__main__":
    unittest.main()
