import tempfile
import unittest
from pathlib import Path

from mgx.prop_firm_rule_temporal_audit import TemporalRuleAuditError, audit_rule_timeline
from mgx.prop_firm_source_evidence import archive_source_document


def identity():
    return {"schema_version": "mgx.mt5-broker-metadata.v1",
            "metadata": {"company": "Reviewed Broker Ltd", "server": "Reviewed-Demo",
                         "observed_at_utc": "2026-12-09T10:05:00Z"},
            "aliases": [{"firm_id": "reviewed-firm", "canonical_name": "Reviewed Firm",
                         "company_aliases": ["Reviewed Broker Ltd"], "server_aliases": ["Reviewed-Demo"],
                         "official_domains": ["reviewed-firm.example"], "reviewed_by": "owner",
                         "reviewed_at_utc": "2026-12-09T10:00:00Z", "evidence_ref": "owner-review-1"}]}


def make_snapshot(version, effective, source):
    return {"schema_version": "mgx.prop-rule-document.v1", "firm_id": "reviewed-firm",
            "product_id": "two-step", "phase": "challenge", "version": version,
            "official_source_url": "https://reviewed-firm.example/rules",
            "retrieved_at_utc": "2026-12-09T10:00:00Z", "effective_from_utc": effective,
            "content_sha256": source["sha256"], "source_document_ref": source["source_document_ref"],
            "imported_by": "operator"}


class TemporalAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        imports = self.root / "imports"
        imports.mkdir()
        self.evidence = self.root / "evidence"
        self.sources = []
        for name, content in (("a.pdf", b"official rules A"), ("b.pdf", b"official rules B")):
            path = imports / name
            path.write_bytes(content)
            self.sources.append(archive_source_document(path, self.evidence))

    def tearDown(self):
        self.temp.cleanup()

    def audit(self, snapshots, when="2026-12-09T12:00:00Z"):
        return audit_rule_timeline(identity(), snapshots, evidence_root=self.evidence, as_of_utc=when)

    def test_detects_stale_candidate(self):
        old = make_snapshot("v1", "2026-12-01T00:00:00Z", self.sources[0])
        new = make_snapshot("v2", "2026-12-05T00:00:00Z", self.sources[1])
        self.assertEqual(self.audit([old, new])["audit_status"], "STALE_CANDIDATE_PRESENT")

    def test_detects_conflicting_same_version_hashes(self):
        a = make_snapshot("v1", "2026-12-01T00:00:00Z", self.sources[0])
        b = make_snapshot("v1", "2026-12-02T00:00:00Z", self.sources[1])
        result = self.audit([a, b])
        self.assertEqual(result["audit_status"], "CONFLICTED")
        self.assertFalse(result["rules_activated"])

    def test_future_effective_rule_is_scheduled(self):
        future = make_snapshot("v2", "2026-12-15T00:00:00Z", self.sources[0])
        self.assertEqual(self.audit([future])["audit_status"], "SCHEDULED_ONLY")

    def test_rejects_non_utc_timestamp(self):
        snap = make_snapshot("v1", "2026-12-01T00:00:00Z", self.sources[0])
        snap["effective_from_utc"] = "2026-12-01T00:00:00+03:30"
        with self.assertRaisesRegex(TemporalRuleAuditError, "must_be_utc"):
            self.audit([snap])

    def test_rejects_mixed_phase(self):
        a = make_snapshot("v1", "2026-12-01T00:00:00Z", self.sources[0])
        b = make_snapshot("v2", "2026-12-02T00:00:00Z", self.sources[1])
        b["phase"] = "funded"
        with self.assertRaisesRegex(TemporalRuleAuditError, "mixed_firm_product_or_phase"):
            self.audit([a, b])

    def test_rejects_missing_archived_source(self):
        snap = make_snapshot("v1", "2026-12-01T00:00:00Z", self.sources[0])
        (self.evidence / snap["source_document_ref"]).unlink()
        with self.assertRaisesRegex(TemporalRuleAuditError, "invalid_or_unverified"):
            self.audit([snap])


if __name__ == "__main__":
    unittest.main()
