import unittest

from mgx.prop_firm_offline_bridge import (
    RULE_DOCUMENT_SCHEMA,
    assess_rule_snapshot_update,
)


def alias():
    return {
        "firm_id": "reviewed-firm",
        "canonical_name": "Reviewed Firm",
        "company_aliases": ["Reviewed Broker Ltd"],
        "server_aliases": ["Reviewed-Demo"],
        "official_domains": ["reviewed-firm.example"],
        "reviewed_by": "owner",
        "reviewed_at_utc": "2026-12-09T10:00:00Z",
        "evidence_ref": "owner-reviewed-evidence-001",
    }


def identity_envelope(company="Reviewed Broker Ltd", server="Reviewed-Demo"):
    return {
        "schema_version": "mgx.mt5-broker-metadata.v1",
        "metadata": {
            "company": company,
            "server": server,
            "observed_at_utc": "2026-12-09T10:05:00Z",
        },
        "aliases": [alias()],
    }


def snapshot(*, version="2026.1", digest="a" * 64, phase="challenge",
             firm_id="reviewed-firm", product_id="evaluation-two-step",
             url="https://reviewed-firm.example/rules"):
    return {
        "schema_version": RULE_DOCUMENT_SCHEMA,
        "firm_id": firm_id,
        "product_id": product_id,
        "phase": phase,
        "version": version,
        "official_source_url": url,
        "retrieved_at_utc": "2026-12-09T10:00:00Z",
        "effective_from_utc": "2026-12-01T00:00:00Z",
        "content_sha256": digest,
        "source_document_ref": "offline-import:rules.pdf",
        "imported_by": "operator",
    }


class OfflinePropRuleSnapshotBridgeTests(unittest.TestCase):
    def assert_locked(self, result):
        self.assertFalse(result["activate_candidate"])
        self.assertFalse(result["execution_allowed"])
        self.assertTrue(result["owner_review_required"])

    def test_initial_snapshot_is_detected_pending_owner_review(self):
        result = assess_rule_snapshot_update(identity_envelope(), None, snapshot())
        self.assertEqual(result["rule_update_status"], "UPDATE_DETECTED")
        self.assertEqual(result["phase"], "challenge")
        self.assert_locked(result)

    def test_identical_version_and_hash_is_current(self):
        current = snapshot()
        result = assess_rule_snapshot_update(identity_envelope(), current, snapshot())
        self.assertEqual(result["rule_update_status"], "CURRENT")
        self.assert_locked(result)

    def test_changed_hash_is_detected_without_activation(self):
        result = assess_rule_snapshot_update(
            identity_envelope(), snapshot(),
            snapshot(version="2026.2", digest="b" * 64),
        )
        self.assertEqual(result["rule_update_status"], "UPDATE_DETECTED")
        self.assertIn("pending_owner_review", result["reason"])
        self.assert_locked(result)

    def test_same_hash_with_different_version_is_detected_for_review(self):
        result = assess_rule_snapshot_update(
            identity_envelope(), snapshot(),
            snapshot(version="2026.2"),
        )
        self.assertEqual(result["rule_update_status"], "UPDATE_DETECTED")
        self.assert_locked(result)

    def test_product_or_phase_scope_mismatch_is_unverified(self):
        result = assess_rule_snapshot_update(
            identity_envelope(), snapshot(),
            snapshot(version="2026.2", digest="b" * 64, phase="funded"),
        )
        self.assertEqual(result["rule_update_status"], "RULE_UNVERIFIED")
        self.assert_locked(result)

    def test_firm_mismatch_is_unverified(self):
        result = assess_rule_snapshot_update(
            identity_envelope(), snapshot(),
            snapshot(version="2026.2", digest="b" * 64, firm_id="other-firm"),
        )
        self.assertEqual(result["rule_update_status"], "RULE_UNVERIFIED")
        self.assert_locked(result)

    def test_untrusted_domain_is_unverified(self):
        result = assess_rule_snapshot_update(
            identity_envelope(), snapshot(),
            snapshot(version="2026.2", digest="b" * 64,
                     url="https://reviewed-firm.example.attacker.invalid/rules"),
        )
        self.assertEqual(result["rule_update_status"], "RULE_UNVERIFIED")
        self.assert_locked(result)

    def test_missing_source_evidence_fails_closed(self):
        candidate = snapshot(version="2026.2", digest="b" * 64)
        candidate["source_document_ref"] = ""
        result = assess_rule_snapshot_update(identity_envelope(), snapshot(), candidate)
        self.assertEqual(result["rule_update_status"], "RULE_UNVERIFIED")
        self.assert_locked(result)

    def test_wrong_schema_fails_closed(self):
        candidate = snapshot()
        candidate["schema_version"] = "unknown"
        result = assess_rule_snapshot_update(identity_envelope(), None, candidate)
        self.assertEqual(result["rule_update_status"], "RULE_UNVERIFIED")
        self.assert_locked(result)

    def test_unknown_broker_identity_cannot_update_rules(self):
        result = assess_rule_snapshot_update(
            identity_envelope("Unknown Broker", "Unknown-Server"),
            None,
            snapshot(),
        )
        self.assertEqual(result["rule_update_status"], "RULE_UNVERIFIED")
        self.assertEqual(result["identity_status"], "BROKER_METADATA_ONLY")
        self.assert_locked(result)


if __name__ == "__main__":
    unittest.main()
