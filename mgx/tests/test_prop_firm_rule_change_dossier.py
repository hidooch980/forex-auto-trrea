import hashlib
import json
import unittest

from mgx.prop_firm_rule_change_dossier import (
    RuleChangeDossierError,
    build_rule_change_review_dossier,
)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def package():
    value = {
        "schema_version": "mgx.prop-firm-owner-review-package.v1",
        "package_status": "READY_FOR_OWNER_REVIEW",
        "identity": {
            "identity_status": "MATCHED",
            "firm_id": "firm-a",
            "product_id": "two-step",
            "phase": "challenge",
            "matched_fields": ["company", "server"],
        },
        "rule_snapshot": {
            "version": "v2",
            "content_sha256": "b" * 64,
            "official_source_url": "https://firm.example/rules",
            "retrieved_at_utc": "2026-12-09T10:00:00Z",
            "effective_from_utc": "2026-12-01T00:00:00Z",
            "source_document_ref": "archive/b_rules.pdf",
            "imported_by": "operator",
        },
        "source_evidence": {"valid": True, "sha256": "b" * 64, "size_bytes": 100},
        "ledger": {
            "valid": True, "event_count": 1, "last_event_hash": "c" * 64,
            "candidate_event_id": "d" * 64, "candidate_event_hash": "e" * 64,
        },
        "owner_review": {
            "decision": "PENDING", "actor_label": None, "decided_at_utc": None,
            "decision_is_authenticated": False, "meaning": "awaiting_owner_decision",
        },
        "activate_candidate": False,
        "rules_activated": False,
        "execution_allowed": False,
        "account_data_included": False,
        "network_access_used": False,
    }
    value["package_sha256"] = hashlib.sha256(canonical(value)).hexdigest()
    return value


def diff_report():
    categories = []
    for name in (
        "daily_loss_limit", "max_total_drawdown", "news_trading",
        "weekend_holding", "position_size_leverage",
    ):
        changed = name == "daily_loss_limit"
        categories.append({
            "category": name,
            "label": name,
            "status": "CHANGED" if changed else "UNCHANGED",
            "previous_status": "STATED",
            "candidate_status": "STATED",
            "added_rule_ids": [],
            "added_rules": [],
            "removed_rule_ids": [],
            "removed_rules": [],
            "changed_rules": ([{
                "rule_id": "daily",
                "previous": {"value": "5", "unit": "% equity", "source_locator": "p.2"},
                "candidate": {"value": "4", "unit": "% equity", "source_locator": "p.2"},
            }] if changed else []),
            "unchanged_rule_ids": [],
        })
    return {
        "schema_version": "mgx.prop-rule-fact-diff-report.v1",
        "comparison_status": "RULE_FACTS_CHANGED",
        "identity_status": "MATCHED",
        "firm_id": "firm-a",
        "product_id": "two-step",
        "phase": "challenge",
        "current_version": "v1",
        "candidate_version": "v2",
        "current_document_sha256": "a" * 64,
        "candidate_document_sha256": "b" * 64,
        "document_changed": True,
        "snapshot_metadata_changes": {},
        "changed_categories": ["daily_loss_limit"],
        "categories": categories,
        "manual_extraction_warning": "Manual transcription; human verification required.",
        "full_document_review_required": True,
        "owner_review_required": True,
        "rules_activated": False,
        "execution_allowed": False,
    }


class PropFirmRuleChangeDossierTests(unittest.TestCase):
    def test_builds_package_bound_dossier_and_human_checklist(self):
        dossier = build_rule_change_review_dossier(package(), diff_report())
        self.assertEqual(dossier["dossier_status"], "READY_FOR_HUMAN_REVIEW")
        self.assertEqual(dossier["scope"]["phase"], "challenge")
        self.assertEqual(dossier["reviewer_disposition"], "PENDING")
        self.assertEqual(dossier["review_checklist"][0]["category"], "daily_loss_limit")
        self.assertEqual(dossier["review_checklist"][-1]["category"], "FULL_DOCUMENT")
        self.assertFalse(dossier["rules_activated"])
        self.assertFalse(dossier["execution_allowed"])
        self.assertEqual(len(dossier["dossier_sha256"]), 64)

    def test_rejects_owner_package_hash_mismatch(self):
        owner = package()
        owner["rule_snapshot"]["content_sha256"] = "f" * 64
        with self.assertRaisesRegex(RuleChangeDossierError, "audit_failed"):
            build_rule_change_review_dossier(owner, diff_report())

    def test_rejects_cross_firm_product_or_phase_scope(self):
        report = diff_report()
        report["phase"] = "funded"
        with self.assertRaisesRegex(RuleChangeDossierError, "phase_mismatch"):
            build_rule_change_review_dossier(package(), report)

    def test_rejects_candidate_version_or_hash_mismatch(self):
        report = diff_report()
        report["candidate_version"] = "v3"
        with self.assertRaisesRegex(RuleChangeDossierError, "candidate_version_mismatch"):
            build_rule_change_review_dossier(package(), report)

    def test_rejects_execution_enabled_diff_report(self):
        report = diff_report()
        report["execution_allowed"] = True
        with self.assertRaisesRegex(RuleChangeDossierError, "execution_allowed_must_be_false"):
            build_rule_change_review_dossier(package(), report)

    def test_rejects_incomplete_category_coverage(self):
        report = diff_report()
        report["categories"] = report["categories"][:-1]
        with self.assertRaisesRegex(RuleChangeDossierError, "categories_incomplete"):
            build_rule_change_review_dossier(package(), report)

    def test_rejects_changed_category_list_conflict(self):
        report = diff_report()
        report["changed_categories"] = []
        with self.assertRaisesRegex(RuleChangeDossierError, "changed_categories_do_not_match"):
            build_rule_change_review_dossier(package(), report)

    def test_document_only_change_still_requires_full_document_checklist(self):
        report = diff_report()
        report["comparison_status"] = "UNMAPPED_DOCUMENT_CHANGE"
        report["changed_categories"] = []
        for entry in report["categories"]:
            entry["status"] = "UNCHANGED"
            entry["changed_rules"] = []
        dossier = build_rule_change_review_dossier(package(), report)
        self.assertTrue(dossier["review_checklist"])
        self.assertEqual(dossier["review_checklist"][0]["category"], "FULL_DOCUMENT")

    def test_rejects_no_change_claim_when_document_changed(self):
        report = diff_report()
        report["comparison_status"] = "NO_CHANGE_DETECTED"
        report["changed_categories"] = []
        for entry in report["categories"]:
            entry["status"] = "UNCHANGED"
            entry["changed_rules"] = []
        with self.assertRaisesRegex(RuleChangeDossierError, "no_change_status_conflicts"):
            build_rule_change_review_dossier(package(), report)


if __name__ == "__main__":
    unittest.main()
