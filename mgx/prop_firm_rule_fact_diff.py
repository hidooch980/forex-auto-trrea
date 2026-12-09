"""Offline comparison of manually extracted, source-bound prop-firm rule facts.

This module compares operator-entered facts from two archived documents. It
cannot extract or authenticate document meaning and never recommends a trade,
selects an applicable rule, activates rules, or enables execution.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from mgx.prop_firm_offline_bridge import (
    OfflineBridgeError,
    _rule_snapshot,
    assess_rule_snapshot_update,
)
from mgx.prop_firm_source_evidence import SourceEvidenceError, verify_source_document

RULE_FACTS_SCHEMA = "mgx.prop-rule-facts.v1"
CATEGORIES = (
    "daily_loss_limit",
    "max_total_drawdown",
    "news_trading",
    "weekend_holding",
    "position_size_leverage",
)
_CATEGORY_LABELS = {
    "daily_loss_limit": "Daily loss limit",
    "max_total_drawdown": "Maximum total drawdown",
    "news_trading": "News trading restrictions",
    "weekend_holding": "Weekend holding rules",
    "position_size_leverage": "Position size and leverage",
}


class RuleFactDiffError(ValueError):
    """Invalid source-bound rule facts or incompatible snapshots."""


def _load_json(path: str | Path) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuleFactDiffError(f"input_file_unreadable_or_invalid:{path}") from exc


def _validate_facts(payload: Any, snapshot: Any, evidence_root: str | Path) -> dict[str, Any]:
    if not isinstance(payload, dict) or set(payload) != {
        "schema_version", "firm_id", "product_id", "phase", "version",
        "source_document_ref", "document_sha256", "extraction_method", "categories",
    }:
        raise RuleFactDiffError("rule_facts_schema_or_fields_invalid")
    if payload.get("schema_version") != RULE_FACTS_SCHEMA:
        raise RuleFactDiffError("rule_facts_schema_version_invalid")
    try:
        _rule_snapshot(snapshot)
    except (OfflineBridgeError, TypeError, ValueError) as exc:
        raise RuleFactDiffError("rule_snapshot_invalid") from exc
    for field in ("firm_id", "product_id", "phase", "version", "source_document_ref"):
        if payload.get(field) != snapshot.get(field):
            raise RuleFactDiffError(f"rule_facts_{field}_does_not_match_snapshot")
    digest = payload.get("document_sha256")
    if digest != snapshot.get("content_sha256"):
        raise RuleFactDiffError("rule_facts_document_hash_does_not_match_snapshot")
    if payload.get("extraction_method") != "MANUAL":
        raise RuleFactDiffError("only_manual_extraction_is_supported")
    try:
        verify_source_document(payload["source_document_ref"], evidence_root, digest)
    except (SourceEvidenceError, TypeError, ValueError) as exc:
        raise RuleFactDiffError(f"source_document_evidence_invalid:{exc}") from exc

    categories = payload.get("categories")
    if not isinstance(categories, dict) or set(categories) != set(CATEGORIES):
        raise RuleFactDiffError("all_five_rule_categories_are_required")
    normalized: dict[str, dict[str, Any]] = {}
    for category in CATEGORIES:
        entry = categories[category]
        if not isinstance(entry, dict) or set(entry) != {"status", "items"}:
            raise RuleFactDiffError(f"category_shape_invalid:{category}")
        status, items = entry["status"], entry["items"]
        if not isinstance(status, str) or status not in {"STATED", "NOT_STATED"} or not isinstance(items, list):
            raise RuleFactDiffError(f"category_status_or_items_invalid:{category}")
        if (status == "NOT_STATED" and items) or (status == "STATED" and not items):
            raise RuleFactDiffError(f"category_status_items_inconsistent:{category}")
        normalized_items: dict[str, dict[str, str]] = {}
        for item in items:
            if not isinstance(item, dict) or set(item) != {"rule_id", "value", "unit", "source_locator"}:
                raise RuleFactDiffError(f"rule_fact_shape_invalid:{category}")
            rule_id = item.get("rule_id")
            if not isinstance(rule_id, str) or not rule_id.strip() or rule_id in normalized_items:
                raise RuleFactDiffError(f"rule_fact_id_invalid_or_duplicate:{category}")
            for field in ("value", "unit", "source_locator"):
                if not isinstance(item.get(field), str) or not item[field].strip():
                    raise RuleFactDiffError(f"rule_fact_{field}_required:{category}:{rule_id}")
            normalized_items[rule_id] = {
                "value": item["value"].strip(),
                "unit": item["unit"].strip(),
                "source_locator": item["source_locator"].strip(),
            }
        normalized[category] = {"status": status, "items": normalized_items}
    return normalized


def _category_diff(category: str, old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    old_items, new_items = old["items"], new["items"]
    added = sorted(set(new_items) - set(old_items))
    removed = sorted(set(old_items) - set(new_items))
    changed = []
    unchanged = []
    for rule_id in sorted(set(old_items) & set(new_items)):
        before, after = old_items[rule_id], new_items[rule_id]
        if (before["value"], before["unit"], before["source_locator"]) != (after["value"], after["unit"], after["source_locator"]):
            changed.append({
                "rule_id": rule_id,
                "previous": {"value": before["value"], "unit": before["unit"], "source_locator": before["source_locator"]},
                "candidate": {"value": after["value"], "unit": after["unit"], "source_locator": after["source_locator"]},
            })
        else:
            unchanged.append(rule_id)
    status_changed = old["status"] != new["status"]
    has_change = bool(added or removed or changed or status_changed)
    return {
        "category": category,
        "label": _CATEGORY_LABELS[category],
        "status": "CHANGED" if has_change else "UNCHANGED",
        "previous_status": old["status"],
        "candidate_status": new["status"],
        "added_rule_ids": added,
        "added_rules": [{"rule_id": key, **new_items[key]} for key in added],
        "removed_rule_ids": removed,
        "removed_rules": [{"rule_id": key, **old_items[key]} for key in removed],
        "changed_rules": changed,
        "unchanged_rule_ids": unchanged,
    }


def compare_rule_facts(
    identity_envelope: Any,
    current_snapshot: Any,
    candidate_snapshot: Any,
    current_facts: Any,
    candidate_facts: Any,
    *,
    evidence_root: str | Path,
) -> dict[str, Any]:
    """Compare two manually extracted rule sets with verified archived source bytes."""
    try:
        assessment = assess_rule_snapshot_update(identity_envelope, current_snapshot, candidate_snapshot)
    except (OfflineBridgeError, TypeError, ValueError) as exc:
        raise RuleFactDiffError(f"identity_or_snapshot_invalid:{exc}") from exc
    if assessment["rule_update_status"] == "RULE_UNVERIFIED":
        raise RuleFactDiffError(f"snapshot_scope_or_identity_unverified:{assessment['reason']}")
    old = _validate_facts(current_facts, current_snapshot, evidence_root)
    new = _validate_facts(candidate_facts, candidate_snapshot, evidence_root)
    differences = [_category_diff(category, old[category], new[category]) for category in CATEGORIES]
    changed_categories = [item["category"] for item in differences if item["status"] == "CHANGED"]
    document_changed = (
        current_snapshot["version"] != candidate_snapshot["version"]
        or current_snapshot["content_sha256"].lower() != candidate_snapshot["content_sha256"].lower()
    )
    metadata_fields = ("official_source_url", "effective_from_utc")
    snapshot_metadata_changes = {
        field: {"previous": current_snapshot[field], "candidate": candidate_snapshot[field]}
        for field in metadata_fields if current_snapshot[field] != candidate_snapshot[field]
    }
    if changed_categories:
        result_status = "RULE_FACTS_CHANGED"
    elif document_changed:
        result_status = "UNMAPPED_DOCUMENT_CHANGE"
    elif snapshot_metadata_changes:
        result_status = "SNAPSHOT_METADATA_CHANGED"
    else:
        result_status = "NO_CHANGE_DETECTED"
    return {
        "schema_version": "mgx.prop-rule-fact-diff-report.v1",
        "comparison_status": result_status,
        "identity_status": assessment["identity_status"],
        "firm_id": candidate_snapshot["firm_id"],
        "product_id": candidate_snapshot["product_id"],
        "phase": candidate_snapshot["phase"],
        "current_version": current_snapshot["version"],
        "candidate_version": candidate_snapshot["version"],
        "current_document_sha256": current_snapshot["content_sha256"].lower(),
        "candidate_document_sha256": candidate_snapshot["content_sha256"].lower(),
        "document_changed": document_changed,
        "snapshot_metadata_changes": snapshot_metadata_changes,
        "changed_categories": changed_categories,
        "categories": differences,
        "manual_extraction_warning": (
            "Facts were entered manually. This comparison does not prove extraction completeness, "
            "interpret legal meaning, or establish which rule applies. A document hash change with "
            "no mapped fact difference requires full human document review."
        ),
        "full_document_review_required": result_status != "NO_CHANGE_DETECTED",
        "owner_review_required": True,
        "rules_activated": False,
        "execution_allowed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare offline manually extracted prop-firm rule facts")
    parser.add_argument("--identity", required=True)
    parser.add_argument("--current", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--current-facts", required=True)
    parser.add_argument("--candidate-facts", required=True)
    parser.add_argument("--evidence-root", required=True)
    args = parser.parse_args()
    try:
        report = compare_rule_facts(
            _load_json(args.identity),
            _load_json(args.current),
            _load_json(args.candidate),
            _load_json(args.current_facts),
            _load_json(args.candidate_facts),
            evidence_root=args.evidence_root,
        )
    except RuleFactDiffError as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
