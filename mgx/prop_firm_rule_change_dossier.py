"""Build a read-only, package-bound dossier for human review of prop-rule changes."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from mgx.prop_firm_owner_review_audit import audit_owner_review_package

DIFF_SCHEMA = "mgx.prop-rule-fact-diff-report.v1"
DOSSIER_SCHEMA = "mgx.prop-rule-change-review-dossier.v1"
CATEGORIES = (
    "daily_loss_limit", "max_total_drawdown", "news_trading",
    "weekend_holding", "position_size_leverage",
)
STATUSES = {
    "RULE_FACTS_CHANGED", "UNMAPPED_DOCUMENT_CHANGE",
    "SNAPSHOT_METADATA_CHANGED", "NO_CHANGE_DETECTED",
}


class RuleChangeDossierError(ValueError):
    """Invalid owner package or rule comparison report."""


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _validate_diff(report: Any) -> dict[str, Any]:
    required = {
        "schema_version", "comparison_status", "identity_status", "firm_id",
        "product_id", "phase", "current_version", "candidate_version",
        "current_document_sha256", "candidate_document_sha256", "document_changed",
        "snapshot_metadata_changes", "changed_categories", "categories",
        "manual_extraction_warning", "full_document_review_required",
        "owner_review_required", "rules_activated", "execution_allowed",
    }
    if not isinstance(report, dict) or set(report) != required:
        raise RuleChangeDossierError("diff_report_fields_invalid")
    if report["schema_version"] != DIFF_SCHEMA or report["comparison_status"] not in STATUSES:
        raise RuleChangeDossierError("diff_report_schema_or_status_invalid")
    for flag in ("rules_activated", "execution_allowed"):
        if report[flag] is not False:
            raise RuleChangeDossierError(f"diff_report_{flag}_must_be_false")
    if report["owner_review_required"] is not True:
        raise RuleChangeDossierError("diff_report_owner_review_must_be_required")
    if not isinstance(report["full_document_review_required"], bool):
        raise RuleChangeDossierError("full_document_review_flag_invalid")
    for field in ("firm_id", "product_id", "phase", "current_version", "candidate_version", "identity_status"):
        if not isinstance(report[field], str) or not report[field].strip():
            raise RuleChangeDossierError(f"diff_report_{field}_invalid")
    for field in ("current_document_sha256", "candidate_document_sha256"):
        value = report[field]
        if not isinstance(value, str) or len(value) != 64:
            raise RuleChangeDossierError(f"diff_report_{field}_invalid")
        try:
            int(value, 16)
        except ValueError as exc:
            raise RuleChangeDossierError(f"diff_report_{field}_invalid") from exc
    if not isinstance(report["document_changed"], bool):
        raise RuleChangeDossierError("document_changed_flag_invalid")
    if not isinstance(report["snapshot_metadata_changes"], dict):
        raise RuleChangeDossierError("snapshot_metadata_changes_invalid")
    if not isinstance(report["manual_extraction_warning"], str) or not report["manual_extraction_warning"].strip():
        raise RuleChangeDossierError("manual_extraction_warning_required")
    changed = report["changed_categories"]
    if not isinstance(changed, list) or any(x not in CATEGORIES for x in changed) or len(set(changed)) != len(changed):
        raise RuleChangeDossierError("changed_categories_invalid")
    categories = report["categories"]
    if not isinstance(categories, list) or len(categories) != len(CATEGORIES):
        raise RuleChangeDossierError("diff_categories_incomplete")
    by_name = {}
    for entry in categories:
        if not isinstance(entry, dict) or entry.get("category") not in CATEGORIES or entry["category"] in by_name:
            raise RuleChangeDossierError("diff_category_entry_invalid")
        if entry.get("status") not in {"CHANGED", "UNCHANGED"}:
            raise RuleChangeDossierError("diff_category_status_invalid")
        for field in ("added_rule_ids", "removed_rule_ids", "added_rules", "removed_rules", "changed_rules", "unchanged_rule_ids"):
            if not isinstance(entry.get(field), list):
                raise RuleChangeDossierError(f"diff_category_{field}_invalid")
        by_name[entry["category"]] = entry
    if set(by_name) != set(CATEGORIES):
        raise RuleChangeDossierError("diff_categories_missing_or_extra")
    actual_changed = [name for name in CATEGORIES if by_name[name]["status"] == "CHANGED"]
    if actual_changed != [name for name in CATEGORIES if name in changed]:
        raise RuleChangeDossierError("changed_categories_do_not_match_detail")
    if report["comparison_status"] == "RULE_FACTS_CHANGED" and not changed:
        raise RuleChangeDossierError("comparison_status_requires_changed_categories")
    if report["comparison_status"] == "NO_CHANGE_DETECTED" and (changed or report["document_changed"] or report["snapshot_metadata_changes"]):
        raise RuleChangeDossierError("no_change_status_conflicts_with_report")
    if report["comparison_status"] != "NO_CHANGE_DETECTED" and report["full_document_review_required"] is not True:
        raise RuleChangeDossierError("changed_report_requires_full_document_review")
    return report


def build_rule_change_review_dossier(owner_package: Any, diff_report: Any) -> dict[str, Any]:
    """Bind a structurally audited owner package to a structurally validated diff report."""
    audit = audit_owner_review_package(owner_package)
    if audit.get("audit_status") != "PASS":
        raise RuleChangeDossierError("owner_review_package_audit_failed:" + ",".join(audit.get("errors", [])))
    report = _validate_diff(diff_report)
    identity = owner_package["identity"]
    snapshot = owner_package["rule_snapshot"]
    for field in ("firm_id", "product_id", "phase"):
        if identity[field] != report[field]:
            raise RuleChangeDossierError(f"owner_package_diff_{field}_mismatch")
    if snapshot["version"] != report["candidate_version"]:
        raise RuleChangeDossierError("owner_package_candidate_version_mismatch")
    if snapshot["content_sha256"].lower() != report["candidate_document_sha256"].lower():
        raise RuleChangeDossierError("owner_package_candidate_document_hash_mismatch")

    checklist = []
    for category in report["categories"]:
        if category["status"] == "CHANGED":
            checklist.append({
                "category": category["category"],
                "review_required": True,
                "review_prompts": [
                    "Open both original archived documents and verify the cited page/section.",
                    "Confirm the transcription, unit, calculation basis, and applicable time zone.",
                    "Record whether additions, removals, and changed wording are complete.",
                    "Do not infer legal meaning or trading permission from this comparison.",
                ],
            })
    if report["full_document_review_required"]:
        checklist.append({
            "category": "FULL_DOCUMENT",
            "review_required": True,
            "review_prompts": [
                "Review the complete candidate document against the complete previous document.",
                "Check appendices, definitions, examples, footnotes, effective dates, and linked policies.",
                "Record unresolved ambiguities for qualified human/legal review.",
            ],
        })
    dossier = {
        "schema_version": DOSSIER_SCHEMA,
        "dossier_status": "READY_FOR_HUMAN_REVIEW" if checklist else "NO_MAPPED_CHANGE_DETECTED_REVIEW_CONTEXT",
        "owner_review_package_sha256": owner_package["package_sha256"],
        "diff_report_sha256": _sha256(_canonical(report)),
        "scope": {
            "firm_id": report["firm_id"],
            "product_id": report["product_id"],
            "phase": report["phase"],
        },
        "comparison": report,
        "review_checklist": checklist,
        "reviewer_disposition": "PENDING",
        "reviewer_identity_authenticated": False,
        "source_and_diff_authenticity_independently_proven": False,
        "rules_activated": False,
        "execution_allowed": False,
        "network_access_used": False,
    }
    dossier["dossier_sha256"] = _sha256(_canonical(dossier))
    return dossier


def _read_json(path: str | Path) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuleChangeDossierError(f"input_unreadable_or_invalid:{path}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="Build an offline prop-rule change review dossier")
    parser.add_argument("--owner-package", required=True)
    parser.add_argument("--diff-report", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        dossier = build_rule_change_review_dossier(
            _read_json(args.owner_package), _read_json(args.diff_report)
        )
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8", newline="\\n") as stream:
            stream.write(json.dumps(dossier, ensure_ascii=False, sort_keys=True, indent=2) + "\\n")
    except (OSError, RuleChangeDossierError) as exc:
        parser.error(str(exc))
    print(json.dumps({
        "written": str(output),
        "dossier_sha256": dossier["dossier_sha256"],
        "execution_allowed": False,
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
