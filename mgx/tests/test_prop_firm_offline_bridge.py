import unittest

from mgx.prop_firm_offline_bridge import (
    OfflineBridgeError,
    assess_exported_metadata,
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


def envelope(company="Reviewed Broker Ltd", server="Reviewed-Demo", aliases=None):
    return {
        "schema_version": "mgx.mt5-broker-metadata.v1",
        "metadata": {
            "company": company,
            "server": server,
            "observed_at_utc": "2026-12-09T10:05:00Z",
        },
        "aliases": [alias()] if aliases is None else aliases,
    }


class OfflinePropIdentityBridgeTests(unittest.TestCase):
    def test_exact_owner_reviewed_match_never_activates_rules(self):
        result = assess_exported_metadata(envelope())
        self.assertEqual(result["identity_status"], "OWNER_REVIEWED_MATCH")
        self.assertEqual(result["firm_id"], "reviewed-firm")
        self.assertIsNone(result["product_id"])
        self.assertIsNone(result["account_phase"])
        self.assertEqual(result["rule_update_status"], "RULE_UNVERIFIED")
        self.assertTrue(result["owner_review_required"])
        self.assertFalse(result["execution_allowed"])

    def test_unmatched_broker_is_not_guessed_as_prop_firm(self):
        result = assess_exported_metadata(envelope("Unknown Broker", "Unknown-Server"))
        self.assertEqual(result["identity_status"], "BROKER_METADATA_ONLY")
        self.assertIsNone(result["firm_id"])
        self.assertFalse(result["execution_allowed"])

    def test_conflicting_aliases_are_ambiguous(self):
        other = dict(alias(), firm_id="other-firm", canonical_name="Other Firm",
                     company_aliases=["Different Broker"],
                     server_aliases=["Reviewed-Demo"],
                     official_domains=["other-firm.example"])
        result = assess_exported_metadata(envelope("Different Broker", "Reviewed-Demo",
                                                    [alias(), other]))
        self.assertEqual(result["identity_status"], "AMBIGUOUS")
        self.assertIsNone(result["firm_id"])

    def test_wrong_schema_fails_closed(self):
        data = envelope()
        data["schema_version"] = "unknown"
        with self.assertRaises(OfflineBridgeError):
            assess_exported_metadata(data)

    def test_empty_alias_registry_does_not_infer_identity(self):
        result = assess_exported_metadata(envelope(aliases=[]))
        self.assertEqual(result["identity_status"], "BROKER_METADATA_ONLY")
        self.assertFalse(result["execution_allowed"])


if __name__ == "__main__":
    unittest.main()
