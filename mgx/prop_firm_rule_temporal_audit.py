"""Offline temporal validity and conflict checks for manually imported prop rules."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mgx.prop_firm_offline_bridge import OfflineBridgeError, _rule_snapshot, assess_rule_snapshot_update
from mgx.prop_firm_source_evidence import SourceEvidenceError, verify_source_document

SCHEMA = "mgx.prop-rule-temporal-audit.v1"


class TemporalRuleAuditError(ValueError):
    """Invalid or unverifiable temporal rule evidence."""


def _utc(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise TemporalRuleAuditError(f"{field}_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise TemporalRuleAuditError(f"{field}_invalid_iso8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise TemporalRuleAuditError(f"{field}_timezone_required")
    if parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise TemporalRuleAuditError(f"{field}_must_be_utc")
    return parsed.astimezone(timezone.utc)


def audit_rule_timeline(identity: Any, snapshots: Any, *, evidence_root: str | Path,
                        as_of_utc: str) -> dict[str, Any]:
    """Audit supplied snapshots only; never fetches documents or chooses an applicable rule."""
    as_of = _utc(as_of_utc, "as_of_utc")
    if not isinstance(snapshots, list) or not snapshots:
        raise TemporalRuleAuditError("snapshots_must_be_nonempty_list")
    parsed = []
    for index, raw in enumerate(snapshots):
        try:
            _rule_snapshot(raw)
            assessment = assess_rule_snapshot_update(identity, None, raw)
            if assessment.get("rule_update_status") == "RULE_UNVERIFIED":
                raise TemporalRuleAuditError(f"snapshot_{index}_identity_or_scope_unverified")
            retrieved = _utc(raw["retrieved_at_utc"], f"snapshots[{index}].retrieved_at_utc")
            effective = _utc(raw["effective_from_utc"], f"snapshots[{index}].effective_from_utc")
            if effective > retrieved:
                # A future effective date is valid only when it is explicitly scheduled.
                temporal_status = "SCHEDULED" if effective > as_of else "INVALID_CHRONOLOGY"
            else:
                temporal_status = "CURRENT_CANDIDATE" if effective <= as_of else "SCHEDULED"
            verify_source_document(raw["source_document_ref"], evidence_root, raw["content_sha256"])
        except (OfflineBridgeError, SourceEvidenceError, TypeError, KeyError, ValueError) as exc:
            if isinstance(exc, TemporalRuleAuditError):
                raise
            raise TemporalRuleAuditError(f"snapshot_{index}_invalid_or_unverified:{exc}") from exc
        parsed.append({
            "firm_id": raw["firm_id"], "product_id": raw["product_id"], "phase": raw["phase"],
            "version": raw["version"], "sha256": raw["content_sha256"].lower(),
            "source_document_ref": raw["source_document_ref"],
            "retrieved_at": retrieved, "effective_at": effective,
            "temporal_status": temporal_status,
        })

    scopes = {(x["firm_id"], x["product_id"], x["phase"]) for x in parsed}
    if len(scopes) != 1:
        raise TemporalRuleAuditError("mixed_firm_product_or_phase_scope")
    conflicts = []
    for i, left in enumerate(parsed):
        for right in parsed[i + 1:]:
            same_version = left["version"] == right["version"]
            same_effective = left["effective_at"] == right["effective_at"]
            if left["sha256"] != right["sha256"] and (same_version or same_effective):
                conflicts.append({
                    "left_version": left["version"], "right_version": right["version"],
                    "reason": "same_version_different_document_hash" if same_version else "same_effective_time_different_document_hash",
                })
    if conflicts:
        overall = "CONFLICTED"
    elif any(x["temporal_status"] == "INVALID_CHRONOLOGY" for x in parsed):
        overall = "UNVERIFIED"
    else:
        active = [x for x in parsed if x["effective_at"] <= as_of]
        if not active:
            overall = "SCHEDULED_ONLY"
        else:
            latest = max(x["effective_at"] for x in active)
            overall = "STALE_CANDIDATE_PRESENT" if any(
                x["effective_at"] < latest for x in active
            ) else "TEMPORALLY_CONSISTENT_CANDIDATES"
    entries = [{
        "version": x["version"], "document_sha256": x["sha256"],
        "source_document_ref": x["source_document_ref"],
        "retrieved_at_utc": x["retrieved_at"].isoformat().replace("+00:00", "Z"),
        "effective_from_utc": x["effective_at"].isoformat().replace("+00:00", "Z"),
        "status": x["temporal_status"],
    } for x in parsed]
    return {
        "schema_version": SCHEMA, "audit_status": overall,
        "firm_id": parsed[0]["firm_id"], "product_id": parsed[0]["product_id"],
        "phase": parsed[0]["phase"], "as_of_utc": as_of.isoformat().replace("+00:00", "Z"),
        "snapshots": entries, "conflicts": conflicts,
        "human_review_required": True, "source_authenticity_proven": False,
        "rule_applicability_determined": False, "rules_activated": False,
        "execution_allowed": False, "network_access_used": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit offline prop-rule temporal validity")
    parser.add_argument("--identity", required=True)
    parser.add_argument("--snapshots", required=True, help="JSON array of snapshots")
    parser.add_argument("--evidence-root", required=True)
    parser.add_argument("--as-of-utc", required=True)
    args = parser.parse_args()
    try:
        identity = json.loads(Path(args.identity).read_text(encoding="utf-8"))
        snapshots = json.loads(Path(args.snapshots).read_text(encoding="utf-8"))
        result = audit_rule_timeline(identity, snapshots, evidence_root=args.evidence_root,
                                     as_of_utc=args.as_of_utc)
    except (OSError, json.JSONDecodeError, TemporalRuleAuditError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
