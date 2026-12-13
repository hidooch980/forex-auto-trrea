import unittest

from mgx.prop_firm_identity import (
    IdentityStatus,
    PropFirmAliasRecord,
    RuleDocumentSnapshot,
    RuleUpdateStatus,
    TerminalBrokerMetadata,
    assess_rule_update,
    identify_prop_firm,
)


def alias_record():
    return PropFirmAliasRecord(
        firm_id="prop-example",
        canonical_name="Example Prop",
        company_aliases=("Example Prop Ltd",),
        server_aliases=("ExampleProp-MT5",),
        official_domains=("example-prop.test",),
        reviewed_by="owner-review-001",
        reviewed_at_utc="2026-12-09T10:00:00Z",
        evidence_ref="owner-confirmed-alias-record",
    )


def metadata(company="Example Prop Ltd", server="ExampleProp-MT5"):
    return TerminalBrokerMetadata(company, server, "2026-12-09T10:01:00Z")


def rules(*, version="2026.1", digest="a" * 64, phase="challenge", url="https://example-prop.test/rules"):
    return RuleDocumentSnapshot(
        firm_id="prop-example",
        product_id="evaluation-two-step",
        phase=phase,
        version=version,
        official_source_url=url,
        retrieved_at_utc="2026-12-09T10:00:00Z",
        effective_from_utc="2026-12-01T00:00:00Z",
        content_sha256=digest,
        source_document_ref="offline-import:rules.pdf",
        imported_by="operator-import",
    )


class PropFirmIdentityTests(unittest.TestCase):
    def test_exact_owner_reviewed_company_and_server_alias_match(self):
        result = identify_prop_firm(metadata(), (alias_record(),))
        self.assertEqual(result.status, IdentityStatus.OWNER_REVIEWED_MATCH)
        self.assertEqual(result.firm_id, "prop-example")
        self.assertEqual(result.matched_fields, ("company", "server"))

    def test_case_and_whitespace_normalization_is_exact_not_fuzzy(self):
        result = identify_prop_firm(
            metadata("  EXAMPLE   PROP LTD ", "exampleprop-mt5"),
            (alias_record(),),
        )
        self.assertEqual(result.status, IdentityStatus.OWNER_REVIEWED_MATCH)
        fuzzy = identify_prop_firm(
            metadata("Example Prop Ltd - New", "ExampleProp-MT5"),
            (alias_record(),),
        )
        self.assertEqual(fuzzy.status, IdentityStatus.OWNER_REVIEWED_MATCH)
        self.assertEqual(fuzzy.matched_fields, ("server",))

    def test_unmapped_broker_metadata_is_not_mislabelled_as_prop_firm(self):
        result = identify_prop_firm(
            metadata("Generic Broker PLC", "Broker-Live-02"),
        )
        self.assertEqual(result.status, IdentityStatus.BROKER_METADATA_ONLY)
        self.assertIsNone(result.firm_id)

    def test_conflicting_company_and_server_aliases_are_ambiguous(self):
        other = PropFirmAliasRecord(
            firm_id="other-prop", canonical_name="Other Prop",
            company_aliases=("Other Broker",), server_aliases=("ExampleProp-MT5",),
            official_domains=("other-prop.test",), reviewed_by="owner-review-2",
            reviewed_at_utc="2026-12-09T10:00:00Z", evidence_ref="owner-ref-2",
        )
        result = identify_prop_firm(
            metadata("Other Broker", "ExampleProp-MT5"),
            (alias_record(), other),
        )
        self.assertEqual(result.status, IdentityStatus.AMBIGUOUS)
        self.assertIsNone(result.firm_id)

    def test_invalid_or_unreviewed_alias_record_is_rejected(self):
        bad = PropFirmAliasRecord(
            firm_id="bad", canonical_name="Bad", company_aliases=("Broker",),
            server_aliases=(), official_domains=("example.test",),
            reviewed_by="", reviewed_at_utc="2026-12-09T10:00:00Z",
            evidence_ref="ref",
        )
        with self.assertRaises(ValueError):
            identify_prop_firm(metadata("Broker", ""), (bad,))

    def test_initial_rules_snapshot_is_detected_but_never_activated(self):
        record = alias_record()
        identity = identify_prop_firm(metadata(), (record,))
        result = assess_rule_update(
            identity, record, current=None, candidate=rules(),
        )
        self.assertEqual(result.status, RuleUpdateStatus.UPDATE_DETECTED)
        self.assertFalse(result.activate_candidate)
        self.assertFalse(result.execution_allowed)

    def test_changed_rule_hash_is_pending_owner_review_not_auto_applied(self):
        record = alias_record()
        identity = identify_prop_firm(metadata(), (record,))
        result = assess_rule_update(
            identity, record,
            current=rules(),
            candidate=rules(version="2026.2", digest="b" * 64),
        )
        self.assertEqual(result.status, RuleUpdateStatus.UPDATE_DETECTED)
        self.assertIn("pending_owner_review", result.reason)
        self.assertFalse(result.activate_candidate)
        self.assertFalse(result.execution_allowed)

    def test_identical_version_and_hash_is_current(self):
        record = alias_record()
        identity = identify_prop_firm(metadata(), (record,))
        result = assess_rule_update(
            identity, record, current=rules(), candidate=rules(),
        )
        self.assertEqual(result.status, RuleUpdateStatus.CURRENT)
        self.assertFalse(result.activate_candidate)
        self.assertFalse(result.execution_allowed)

    def test_rule_candidate_must_match_exact_product_and_phase(self):
        record = alias_record()
        identity = identify_prop_firm(metadata(), (record,))
        result = assess_rule_update(
            identity, record, current=rules(),
            candidate=rules(version="2026.2", digest="b" * 64, phase="funded"),
        )
        self.assertEqual(result.status, RuleUpdateStatus.RULE_UNVERIFIED)
        self.assertFalse(result.activate_candidate)

    def test_rule_url_must_belong_to_owner_reviewed_official_domain(self):
        record = alias_record()
        identity = identify_prop_firm(metadata(), (record,))
        result = assess_rule_update(
            identity, record, current=rules(),
            candidate=rules(version="2026.2", digest="b" * 64,
                            url="https://example-prop.test.attacker.invalid/rules"),
        )
        self.assertEqual(result.status, RuleUpdateStatus.RULE_UNVERIFIED)
        self.assertFalse(result.execution_allowed)

    def test_unknown_firm_identity_blocks_rule_update(self):
        record = alias_record()
        identity = identify_prop_firm(metadata("Generic Broker", "Live-Server"))
        result = assess_rule_update(
            identity, record, current=None, candidate=rules(),
        )
        self.assertEqual(result.status, RuleUpdateStatus.RULE_UNVERIFIED)
        self.assertFalse(result.activate_candidate)
        self.assertFalse(result.execution_allowed)


if __name__ == "__main__":
    unittest.main()
