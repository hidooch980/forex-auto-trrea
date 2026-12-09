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


def snapshot(version="2026.1", digest="a" * 64):
    return {
        "schema_version": RULE_DOCUMENT_SCHEMA,
        "firm_id": "reviewed-firm",
        "product_id": "evaluation-two-step",
        "phase": "challenge",
        "version": version,
        "official_source_url": "https://reviewed-firm.example/rules",
        "retrieved_at_utc": "2026-12-09T10:00:00Z",
        "effective_from_utc": "2026-12-01T00:00:00Z",
        "content_sha256": digest,
        "source_document_ref": "offline-import:rules.pdf",
        "imported_by": "operator",
    }


class PropRuleLedgerTests(unittest.TestCase):
    def test_append_and_verify_hash_chain(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rules.jsonl"
            result = append_rule_snapshot(identity_envelope(), snapshot(), path)
            self.assertTrue(result["appended"])
            self.assertTrue(result["valid"])
            self.assertEqual(result["event_count"], 1)
            self.assertFalse(result["execution_allowed"])
            self.assertFalse(result["rules_activated"])

    def test_duplicate_snapshot_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rules.jsonl"
            first = append_rule_snapshot(identity_envelope(), snapshot(), path)
            second = append_rule_snapshot(identity_envelope(), snapshot(), path)
            self.assertTrue(first["appended"])
            self.assertFalse(second["appended"])
            self.assertTrue(second["duplicate"])
            self.assertEqual(second["event_count"], 1)

    def test_changed_snapshot_appends_second_linked_event(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rules.jsonl"
            append_rule_snapshot(identity_envelope(), snapshot(), path)
            result = append_rule_snapshot(
                identity_envelope(),
                snapshot("2026.2", "b" * 64),
                path,
                current_snapshot=snapshot(),
            )
            self.assertTrue(result["appended"])
            self.assertEqual(result["event_count"], 2)
            events = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual(events[1]["previous_event_hash"], events[0]["event_hash"])

    def test_tampering_is_detected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rules.jsonl"
            append_rule_snapshot(identity_envelope(), snapshot(), path)
            event = json.loads(path.read_text().strip())
            event["snapshot"]["version"] = "tampered"
            path.write_text(json.dumps(event) + "\n")
            with self.assertRaises(RuleLedgerError):
                verify_ledger(path)

    def test_unverified_candidate_is_not_appended(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rules.jsonl"
            candidate = snapshot()
            candidate["firm_id"] = "wrong-firm"
            with self.assertRaises(RuleLedgerError):
                append_rule_snapshot(identity_envelope(), candidate, path)
            self.assertFalse(path.exists())

    def test_phase_and_product_scope_remain_separate(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rules.jsonl"
            append_rule_snapshot(identity_envelope(), snapshot(), path)
            funded = snapshot("funded-v1", "c" * 64)
            funded["phase"] = "funded"
            with self.assertRaises(RuleLedgerError):
                append_rule_snapshot(identity_envelope(), funded, path,
                                     current_snapshot=snapshot())
            self.assertEqual(verify_ledger(path)["event_count"], 1)

    def test_missing_or_corrupt_ledger_is_not_treated_as_empty(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rules.jsonl"
            path.write_text("{broken json}\n")
            with self.assertRaises(RuleLedgerError):
                append_rule_snapshot(identity_envelope(), snapshot(), path)


if __name__ == "__main__":
    unittest.main()
