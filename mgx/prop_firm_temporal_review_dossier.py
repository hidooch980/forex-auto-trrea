"""Bind temporal rule assessments to the existing human-review dossier."""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mgx.prop_firm_rule_change_dossier import (
    RuleChangeDossierError, build_rule_change_review_dossier,
)
from mgx.prop_firm_rule_temporal import TIMELINE_SCHEMA, RuleTemporalError

SCHEMA = "mgx.prop-rule-temporal-review-dossier.v1"
TIMELINE_STATUSES = {
    "INITIAL_SNAPSHOT_REQUIRES_REVIEW", "NOT_YET_EFFECTIVE",
    "INVALID_FUTURE_RETRIEVAL", "INVALID_FUTURE_CURRENT_RETRIEVAL",
    "CURRENT_UNCHANGED", "RETROACTIVE_EFFECTIVE_DATE_CONFLICT",
    "SAME_EFFECTIVE_DATE_CONFLICT", "SCHEDULED_SUCCESSOR_NOT_YET_EFFECTIVE",
    "EFFECTIVE_SUCCESSOR_PENDING_REVIEW",
}


class TemporalReviewDossierError(ValueError):
    """Invalid or mismatched temporal review evidence."""


def _validate_utc(value: Any, field: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise TemporalReviewDossierError(f"{field}_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise TemporalReviewDossierError(f"{field}_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise TemporalReviewDossierError(f"{field}_must_be_utc")


def _validate_snapshot_binding(snapshot: Any, version: str, digest: str, label: str) -> None:
    if not isinstance(snapshot, dict):
        raise TemporalReviewDossierError(f"{label}_missing_or_invalid")
    actual_version = snapshot.get("version")
    actual_hash = snapshot.get("content_sha256")
    if not isinstance(actual_version, str) or actual_version != version:
        raise TemporalReviewDossierError(f"{label}_version_mismatch")
    if not isinstance(actual_hash, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", actual_hash):
        raise TemporalReviewDossierError(f"{label}_hash_invalid")
    if actual_hash.lower() != digest.lower():
        raise TemporalReviewDossierError(f"{label}_hash_mismatch")
    _validate_utc(snapshot.get("retrieved_at_utc"), f"{label}_retrieved_at_utc")
    _validate_utc(snapshot.get("effective_from_utc"), f"{label}_effective_from_utc")


def build_temporal_rule_review_dossier(owner_package: Any, diff_report: Any,
                                       temporal_assessment: Any,
                                       conflict_scan: Any) -> dict[str, Any]:
    base = build_rule_change_review_dossier(owner_package, diff_report)
    if not isinstance(temporal_assessment, dict) or temporal_assessment.get("schema_version") != TIMELINE_SCHEMA:
        raise TemporalReviewDossierError("temporal_assessment_schema_invalid")
    if set(temporal_assessment) != {
        "schema_version", "assessment_time_utc", "status", "reason", "scope",
        "current_snapshot", "candidate_snapshot", "expiry_status", "source_conflict_scan",
        "owner_review_required", "rules_activated", "execution_allowed", "network_access_used",
    }:
        raise TemporalReviewDossierError("temporal_assessment_fields_invalid")
    if temporal_assessment["status"] not in TIMELINE_STATUSES:
        raise TemporalReviewDossierError("temporal_assessment_status_invalid")
    if not isinstance(conflict_scan, dict) or set(conflict_scan) != {
        "schema_version", "conflict_status", "conflicts", "snapshot_count",
        "owner_review_required", "rules_activated", "execution_allowed",
    }:
        raise TemporalReviewDossierError("conflict_scan_fields_invalid")
    if conflict_scan["schema_version"] != TIMELINE_SCHEMA or conflict_scan["conflict_status"] not in {
        "CONFLICT_DETECTED", "NO_PAIRWISE_CONFLICT_DETECTED",
    }:
        raise TemporalReviewDossierError("conflict_scan_status_invalid")
    for report_name, report in (("temporal", temporal_assessment), ("conflict", conflict_scan)):
        for flag in ("owner_review_required", "rules_activated", "execution_allowed"):
            expected = True if flag == "owner_review_required" else False
            if report.get(flag) is not expected:
                raise TemporalReviewDossierError(f"{report_name}_{flag}_invariant_failed")
    if temporal_assessment["network_access_used"] is not False:
        raise TemporalReviewDossierError("temporal_network_access_must_be_false")
    scope = temporal_assessment["scope"]
    if not isinstance(scope, dict) or scope != base["scope"]:
        raise TemporalReviewDossierError("temporal_scope_mismatch")
    _validate_utc(temporal_assessment["assessment_time_utc"], "assessment_time_utc")
    comparison = base["comparison"]
    _validate_snapshot_binding(
        temporal_assessment["candidate_snapshot"],
        comparison["candidate_version"], comparison["candidate_document_sha256"],
        "temporal_candidate",
    )
    _validate_snapshot_binding(
        temporal_assessment["current_snapshot"],
        comparison["current_version"], comparison["current_document_sha256"],
        "temporal_current",
    )
    if type(conflict_scan["snapshot_count"]) is not int or conflict_scan["snapshot_count"] < 1:
        raise TemporalReviewDossierError("conflict_scan_snapshot_count_invalid")
    if not isinstance(conflict_scan["conflicts"], list):
        raise TemporalReviewDossierError("conflict_scan_conflicts_must_be_list")
    if conflict_scan["conflict_status"] == "CONFLICT_DETECTED" and not conflict_scan["conflicts"]:
        raise TemporalReviewDossierError("conflict_scan_empty_conflict_list")
    if conflict_scan["conflict_status"] == "NO_PAIRWISE_CONFLICT_DETECTED" and conflict_scan["conflicts"]:
        raise TemporalReviewDossierError("conflict_scan_status_conflicts_with_evidence")
    blocked = temporal_assessment["status"] in {
        "NOT_YET_EFFECTIVE", "INVALID_FUTURE_RETRIEVAL", "INVALID_FUTURE_CURRENT_RETRIEVAL",
        "RETROACTIVE_EFFECTIVE_DATE_CONFLICT", "SAME_EFFECTIVE_DATE_CONFLICT",
        "SCHEDULED_SUCCESSOR_NOT_YET_EFFECTIVE",
    } or conflict_scan["conflict_status"] == "CONFLICT_DETECTED"
    result = {
        "schema_version": SCHEMA,
        "dossier_status": "BLOCKED_PENDING_SOURCE_REVIEW" if blocked else base["dossier_status"],
        "change_review_dossier": base,
        "temporal_assessment": temporal_assessment,
        "source_conflict_scan": conflict_scan,
        "mandatory_review_actions": [
            "Review complete original documents and verify effective-date wording.",
            "Confirm that all relevant versions and policy addenda were imported.",
            "Resolve every detected conflict before any owner decision.",
            "Do not activate rules or infer trading permission from this dossier.",
        ],
        "temporal_evidence_is_legal_determination": False,
        "reviewer_identity_authenticated": False,
        "rules_activated": False,
        "execution_allowed": False,
        "network_access_used": False,
    }
    return result


def _read(path: str) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TemporalReviewDossierError(f"input_invalid:{path}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="Build temporal rule review dossier")
    parser.add_argument("--owner-package", required=True)
    parser.add_argument("--diff-report", required=True)
    parser.add_argument("--temporal-assessment", required=True)
    parser.add_argument("--conflict-scan", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        result = build_temporal_rule_review_dossier(
            _read(args.owner_package), _read(args.diff_report),
            _read(args.temporal_assessment), _read(args.conflict_scan),
        )
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, sort_keys=True, indent=2)
            stream.write("\\n")
    except (OSError, RuleChangeDossierError, RuleTemporalError, TemporalReviewDossierError) as exc:
        parser.error(str(exc))
    print(json.dumps({"written": str(output), "dossier_status": result["dossier_status"],
                      "execution_allowed": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
