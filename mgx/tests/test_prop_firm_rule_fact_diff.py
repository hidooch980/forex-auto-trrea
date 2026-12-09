import hashlib
import tempfile
import unittest
from pathlib import Path

from mgx.prop_firm_rule_fact_diff import RuleFactDiffError, compare_rule_facts
from mgx.prop_firm_source_evidence import archive_source_document

CATEGORIES = (
    "daily_loss_limit", "max_total_drawdown", "news_trading",
    "weekend_holding", "position_size_leverage",
)


def identity():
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


def snapshot(version, digest, source_ref):
    return {
        "schema_version": "mgx.prop-rule-document.v1",
        "firm_id": "reviewed-firm",
        "product_id": "evaluation-two-step",
        "phase": "challenge",
        "version": version,
        "official_source_url": "https://reviewed-firm.example/rules",
        "retrieved_at_utc": "2026-12-09T10:00:00Z",
        "effective_from_utc": "2026-12-01T00:00:00Z",
        "content_sha256": digest,
        "source_document_ref": source_ref,
        "imported_by": "operator",
    }


def facts(snap, daily="5", news_status="STATED"):
    categories = {}
    for category in CATEGORIES:
        if category == "daily_loss_limit":
            categories[category] = {
                "status": "STATED",
                "items": [{
                    "rule_id": "daily-limit",
                    "value": daily,
                    "unit": "% equity",
                    "source_locator": "PDF page 4 / Daily Loss",
                }],
            }
        elif category == "news_trading":
            categories[category] = {
                "status": news_status,
                "items": ([{
                    "rule_id": "news-window",
                    "value": "No trading 2 minutes before/after",
                    "unit": "minutes",
                    "source_locator": "PDF page 7 / News",
                }] if news_status == "STATED" else []),
            }
        else:
            categories[category] = {"status": "NOT_STATED", "items": []}
    return {
        "schema_version": "mgx.prop-rule-facts.v1",
        "firm_id": snap["firm_id"],
        "product_id": snap["product_id"],
        "phase": snap["phase"],
        "version": snap["version"],
        "source_document_ref": snap["source_document_ref"],
        "document_sha256": snap["content_sha256"],
        "extraction_method": "MANUAL",
        "categories": categories,
    }


class PropFirmRuleFactDiffTests(unittest.TestCase):
    def setup_sources(self, base):
        imports = base / "imports"
        imports.mkdir()
        evidence = base / "evidence"
        current_source = imports / "current.pdf"
        candidate_source = imports / "candidate.pdf"
        current_source.write_bytes(b"manually imported current official document")
        candidate_source.write_bytes(b"manually imported candidate official document")
        old_archive = archive_source_document(current_source, evidence)
        new_archive = archive_source_document(candidate_source, evidence)
        current = snapshot("2026.1", old_archive["sha256"], old_archive["source_document_ref"])
        candidate = snapshot("2026.2", new_archive["sha256"], new_archive["source_document_ref"])
        return evidence, current, candidate

    def test_detects_daily_limit_change_without_claiming_risk_direction(self):
        with tempfile.TemporaryDirectory() as directory:
            evidence, current, candidate = self.setup_sources(Path(directory))
            report = compare_rule_facts(
                identity(), current, candidate, facts(current), facts(candidate, daily="4"),
                evidence_root=evidence,
            )
            self.assertEqual(report["comparison_status"], "RULE_FACTS_CHANGED")
            self.assertEqual(report["changed_categories"], ["daily_loss_limit"])
            self.assertEqual(report["categories"][0]["changed_rules"][0]["candidate"]["value"], "4")
            self.assertTrue(report["full_document_review_required"])
            self.assertFalse(report["rules_activated"])
            self.assertFalse(report["execution_allowed"])

    def test_detects_news_restriction_removed_or_not_stated(self):
        with tempfile.TemporaryDirectory() as directory:
            evidence, current, candidate = self.setup_sources(Path(directory))
            report = compare_rule_facts(
                identity(), current, candidate, facts(current), facts(candidate, news_status="NOT_STATED"),
                evidence_root=evidence,
            )
            self.assertIn("news_trading", report["changed_categories"])

    def test_hash_change_without_mapped_fact_change_requires_full_document_review(self):
        with tempfile.TemporaryDirectory() as directory:
            evidence, current, candidate = self.setup_sources(Path(directory))
            report = compare_rule_facts(
                identity(), current, candidate, facts(current), facts(candidate),
                evidence_root=evidence,
            )
            self.assertEqual(report["comparison_status"], "UNMAPPED_DOCUMENT_CHANGE")
            self.assertTrue(report["full_document_review_required"])

    def test_same_document_and_facts_reports_no_change_detected(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            imports = base / "imports"
            imports.mkdir()
            source = imports / "same.pdf"
            source.write_bytes(b"same document bytes")
            archived = archive_source_document(source, base / "evidence")
            current = snapshot("2026.1", archived["sha256"], archived["source_document_ref"])
            candidate = dict(current)
            report = compare_rule_facts(
                identity(), current, candidate, facts(current), facts(candidate),
                evidence_root=base / "evidence",
            )
            self.assertEqual(report["comparison_status"], "NO_CHANGE_DETECTED")
            self.assertFalse(report["full_document_review_required"])

    def test_missing_source_evidence_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            evidence, current, candidate = self.setup_sources(Path(directory))
            (evidence / candidate["source_document_ref"]).unlink()
            with self.assertRaisesRegex(RuleFactDiffError, "source_document_evidence_invalid"):
                compare_rule_facts(identity(), current, candidate, facts(current), facts(candidate),
                                   evidence_root=evidence)

    def test_fact_payload_must_bind_to_document_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            evidence, current, candidate = self.setup_sources(Path(directory))
            bad = facts(candidate)
            bad["document_sha256"] = "0" * 64
            with self.assertRaisesRegex(RuleFactDiffError, "document_hash"):
                compare_rule_facts(identity(), current, candidate, facts(current), bad,
                                   evidence_root=evidence)

    def test_scope_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            evidence, current, candidate = self.setup_sources(Path(directory))
            candidate["phase"] = "funded"
            with self.assertRaisesRegex(RuleFactDiffError, "scope_or_identity_unverified"):
                compare_rule_facts(identity(), current, candidate, facts(current), facts(candidate),
                                   evidence_root=evidence)

    def test_all_five_categories_are_required(self):
        with tempfile.TemporaryDirectory() as directory:
            evidence, current, candidate = self.setup_sources(Path(directory))
            bad = facts(candidate)
            del bad["categories"]["news_trading"]
            with self.assertRaisesRegex(RuleFactDiffError, "five_rule_categories"):
                compare_rule_facts(identity(), current, candidate, facts(current), bad,
                                   evidence_root=evidence)

    def test_source_locator_is_required_for_each_stated_fact(self):
        with tempfile.TemporaryDirectory() as directory:
            evidence, current, candidate = self.setup_sources(Path(directory))
            bad = facts(candidate)
            bad["categories"]["daily_loss_limit"]["items"][0]["source_locator"] = ""
            with self.assertRaisesRegex(RuleFactDiffError, "source_locator_required"):
                compare_rule_facts(identity(), current, candidate, facts(current), bad,
                                   evidence_root=evidence)


if __name__ == "__main__":
    unittest.main()
