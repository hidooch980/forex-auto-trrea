"""Offline temporal validity checks for manually imported prop rules."""
from __future__ import annotations
import argparse, json, re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from mgx.prop_firm_offline_bridge import OfflineBridgeError, _rule_snapshot

TIMELINE_SCHEMA = "mgx.prop-rule-temporal-assessment.v1"

class RuleTemporalError(ValueError):
    """Invalid timestamp, snapshot, or incompatible rule scope."""

def _parse_utc(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise RuleTemporalError(f"{field}_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RuleTemporalError(f"{field}_invalid_iso8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise RuleTemporalError(f"{field}_must_be_utc")
    return parsed.astimezone(timezone.utc)

def _snapshot(payload: Any, label: str) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise RuleTemporalError(f"{label}_must_be_object")
    try:
        parsed = _rule_snapshot(payload)
        allowed = {"schema_version","firm_id","product_id","phase","version","official_source_url","retrieved_at_utc","effective_from_utc","content_sha256","source_document_ref","imported_by"}
        if set(payload) != allowed:
            raise RuleTemporalError(f"{label}_fields_invalid")
        if not re.fullmatch(r"[0-9a-fA-F]{64}", parsed.content_sha256):
            raise RuleTemporalError(f"{label}_sha256_invalid")
        _parse_utc(parsed.retrieved_at_utc, f"{label}_retrieved_at_utc")
        _parse_utc(parsed.effective_from_utc, f"{label}_effective_from_utc")
        return payload
    except (OfflineBridgeError, TypeError, ValueError) as exc:
        if isinstance(exc, RuleTemporalError):
            raise
        raise RuleTemporalError(f"{label}_invalid:{exc}") from exc

def assess_rule_snapshot_timeline(candidate_snapshot: Any, *, as_of_utc: str, current_snapshot: Any | None = None) -> dict[str, Any]:
    """Assess candidate chronology at an explicit UTC time; never determine legal applicability."""
    as_of = _parse_utc(as_of_utc, "as_of_utc")
    candidate = _snapshot(candidate_snapshot, "candidate_snapshot")
    candidate_retrieved = _parse_utc(candidate["retrieved_at_utc"], "candidate_retrieved_at_utc")
    candidate_effective = _parse_utc(candidate["effective_from_utc"], "candidate_effective_from_utc")
    current = None
    if candidate_retrieved > as_of:
        status, reason = "INVALID_FUTURE_RETRIEVAL", "candidate_retrieval_time_is_after_assessment_time"
    else:
        current = _snapshot(current_snapshot, "current_snapshot") if current_snapshot is not None else None
        if current is None:
            status, reason = (("NOT_YET_EFFECTIVE", "initial_snapshot_effective_date_is_in_future") if candidate_effective > as_of else ("INITIAL_SNAPSHOT_REQUIRES_REVIEW", "no_prior_snapshot_available"))
        else:
            if (current["firm_id"], current["product_id"], current["phase"]) != (candidate["firm_id"], candidate["product_id"], candidate["phase"]):
                raise RuleTemporalError("snapshot_scope_mismatch")
            current_retrieved = _parse_utc(current["retrieved_at_utc"], "current_retrieved_at_utc")
            current_effective = _parse_utc(current["effective_from_utc"], "current_effective_from_utc")
            if current_retrieved > as_of:
                status, reason = "INVALID_FUTURE_CURRENT_RETRIEVAL", "current_snapshot_retrieval_time_is_after_assessment_time"
            elif (current["version"], current["content_sha256"].lower()) == (candidate["version"], candidate["content_sha256"].lower()):
                status, reason = "CURRENT_UNCHANGED", "version_and_document_hash_match"
            elif candidate_effective < current_effective:
                status, reason = "RETROACTIVE_EFFECTIVE_DATE_CONFLICT", "candidate_effective_date_precedes_current_snapshot"
            elif candidate_effective == current_effective:
                status, reason = "SAME_EFFECTIVE_DATE_CONFLICT", "different_documents_share_effective_date"
            elif candidate_effective > as_of:
                status, reason = "SCHEDULED_SUCCESSOR_NOT_YET_EFFECTIVE", "candidate_is_future_effective_successor"
            else:
                status, reason = "EFFECTIVE_SUCCESSOR_PENDING_REVIEW", "later_effective_candidate_detected_pending_human_review"
    return {
        "schema_version": TIMELINE_SCHEMA, "assessment_time_utc": as_of.isoformat().replace("+00:00","Z"),
        "status": status, "reason": reason,
        "scope": {"firm_id": candidate["firm_id"], "product_id": candidate["product_id"], "phase": candidate["phase"]},
        "current_snapshot": None if current is None else {k: current[k] for k in ("version","content_sha256","retrieved_at_utc","effective_from_utc")},
        "candidate_snapshot": {k: candidate[k] for k in ("version","content_sha256","retrieved_at_utc","effective_from_utc")},
        "expiry_status": "NOT_DEFINED_BY_SOURCE_SCHEMA", "source_conflict_scan": "PAIRWISE_ONLY",
        "owner_review_required": True, "rules_activated": False, "execution_allowed": False, "network_access_used": False,
    }

def assess_snapshot_set_conflicts(snapshots: Any) -> dict[str, Any]:
    """Detect same-scope version reuse or same-effective-date content conflicts."""
    if not isinstance(snapshots, list) or not snapshots:
        raise RuleTemporalError("snapshots_must_be_nonempty_list")
    parsed = [_snapshot(item, f"snapshots_{i}") for i,item in enumerate(snapshots)]
    conflicts = []
    for i,left in enumerate(parsed):
        for j in range(i+1,len(parsed)):
            right = parsed[j]
            if (left["firm_id"],left["product_id"],left["phase"]) != (right["firm_id"],right["product_id"],right["phase"]):
                continue
            same_version = left["version"] == right["version"]
            same_effective = left["effective_from_utc"] == right["effective_from_utc"]
            different_hash = left["content_sha256"].lower() != right["content_sha256"].lower()
            if different_hash and (same_version or same_effective):
                conflicts.append({"left_index":i,"right_index":j,"conflict_type":"VERSION_REUSED_WITH_DIFFERENT_CONTENT" if same_version else "SAME_EFFECTIVE_DATE_DIFFERENT_CONTENT","left_version":left["version"],"right_version":right["version"],"effective_from_utc":left["effective_from_utc"] if same_effective else None})
    return {"schema_version":TIMELINE_SCHEMA,"conflict_status":"CONFLICT_DETECTED" if conflicts else "NO_PAIRWISE_CONFLICT_DETECTED","conflicts":conflicts,"snapshot_count":len(parsed),"owner_review_required":True,"rules_activated":False,"execution_allowed":False}

def _read(path: str) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError,json.JSONDecodeError) as exc:
        raise RuleTemporalError(f"input_unreadable_or_invalid:{path}") from exc

def main() -> int:
    parser=argparse.ArgumentParser(description="Offline prop-rule temporal validity check")
    sub=parser.add_subparsers(dest="command",required=True)
    assess=sub.add_parser("assess"); assess.add_argument("--candidate",required=True); assess.add_argument("--current"); assess.add_argument("--as-of-utc",required=True)
    conflicts=sub.add_parser("conflicts"); conflicts.add_argument("--snapshots",required=True)
    args=parser.parse_args()
    try:
        report=assess_rule_snapshot_timeline(_read(args.candidate),as_of_utc=args.as_of_utc,current_snapshot=_read(args.current) if args.current else None) if args.command=="assess" else assess_snapshot_set_conflicts(_read(args.snapshots))
    except RuleTemporalError as exc:
        parser.error(str(exc))
    print(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)); return 0

if __name__=="__main__":
    raise SystemExit(main())
