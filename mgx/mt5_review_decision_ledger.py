"""Offline append-only decision ledger for MT5 export-difference review dossiers.

Reviewer labels are self-asserted, not authenticated. The hash chain is tamper-evident,
not immutable or protected from a privileged local writer.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mgx.mt5_export_diff_review_dossier import SCHEMA as DOSSIER_SCHEMA

LEDGER_SCHEMA = "mgx.mt5-export-review-decision-event.v1"
GENESIS_HASH = "0" * 64
DECISIONS = {
    "CONFIRMED_SOURCE_DIFFERENCE",
    "NORMALIZATION_ISSUE",
    "NO_ACTION_REQUIRED",
    "REQUIRES_MORE_EVIDENCE",
    "UNABLE_TO_DETERMINE",
}


class ReviewDecisionLedgerError(ValueError):
    """Invalid, duplicate or tampered review-decision ledger."""


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _utc(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ReviewDecisionLedgerError("decision_timestamp_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ReviewDecisionLedgerError("decision_timestamp_must_be_utc")
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _read(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    events = []
    try:
        with path.open("r", encoding="utf-8") as stream:
            for number, line in enumerate(stream, 1):
                if not line.strip():
                    raise ReviewDecisionLedgerError(f"blank_line_at:{number}")
                item = json.loads(line)
                if not isinstance(item, dict):
                    raise ReviewDecisionLedgerError(f"event_not_object_at:{number}")
                events.append(item)
    except (OSError, json.JSONDecodeError) as exc:
        raise ReviewDecisionLedgerError("ledger_unreadable_or_invalid_json") from exc
    return events


def _validate_dossier(dossier: Any) -> tuple[str, set[str]]:
    if not isinstance(dossier, dict) or dossier.get("schema") != DOSSIER_SCHEMA:
        raise ReviewDecisionLedgerError("dossier_schema_invalid")
    supplied = dossier.get("dossier_sha256")
    unsigned = {key: value for key, value in dossier.items() if key != "dossier_sha256"}
    calculated = _sha256(_canonical(unsigned))
    if not isinstance(supplied, str) or supplied != calculated:
        raise ReviewDecisionLedgerError("dossier_hash_mismatch")
    safety_flags = (
        "reviewer_identity_authenticated",
        "reviewer_decisions_persisted",
        "financial_ledger_mutation_allowed",
        "rules_activated",
        "execution_allowed",
        "network_access_used",
    )
    for flag in safety_flags:
        if dossier.get(flag) is not False:
            raise ReviewDecisionLedgerError(f"dossier_safety_invariant_failed:{flag}")
    fixed_claims = {
        "source_authenticity": "NOT_VERIFIED",
        "source_completeness": "NOT_VERIFIED",
        "difference_cause": "NOT_INFERRED",
        "overall_disposition": "PENDING",
    }
    for field, expected in fixed_claims.items():
        if dossier.get(field) != expected:
            raise ReviewDecisionLedgerError(f"dossier_claim_invariant_failed:{field}")
    scope = dossier.get("scope")
    scope_fields = {"account", "server", "currency", "period_start", "period_end", "timezone"}
    if not isinstance(scope, dict) or set(scope) != scope_fields or any(
        not isinstance(value, str) or not value.strip() for value in scope.values()
    ):
        raise ReviewDecisionLedgerError("dossier_scope_invalid")
    try:
        period_start = datetime.fromisoformat(scope["period_start"].replace("Z", "+00:00"))
        period_end = datetime.fromisoformat(scope["period_end"].replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ReviewDecisionLedgerError("dossier_period_timestamp_invalid") from exc
    if period_start.tzinfo is None or period_end.tzinfo is None:
        raise ReviewDecisionLedgerError("dossier_period_must_be_timezone_aware")
    if period_start.utcoffset() is None or period_end.utcoffset() is None or period_start >= period_end:
        raise ReviewDecisionLedgerError("dossier_period_order_invalid")

    source_diff_hash = dossier.get("source_diff_sha256")
    if not isinstance(source_diff_hash, str) or len(source_diff_hash) != 64 or any(
        ch not in "0123456789abcdef" for ch in source_diff_hash
    ):
        raise ReviewDecisionLedgerError("dossier_source_diff_hash_invalid")
    if dossier.get("dossier_status") not in {
        "READY_FOR_HUMAN_REVIEW", "IDENTICAL_EXPORTS_REQUIRE_SCOPE_ACK"
    }:
        raise ReviewDecisionLedgerError("dossier_status_invalid")
    summary = dossier.get("comparison_summary")
    summary_fields = {
        "status", "earlier_deals", "later_deals", "unchanged_deals",
        "added_count", "removed_count", "changed_count",
    }
    if not isinstance(summary, dict) or set(summary) != summary_fields:
        raise ReviewDecisionLedgerError("dossier_comparison_summary_invalid")
    count_fields = (
        "earlier_deals", "later_deals", "unchanged_deals",
        "added_count", "removed_count", "changed_count",
    )
    for field in count_fields:
        if type(summary[field]) is not int or summary[field] < 0:
            raise ReviewDecisionLedgerError(f"dossier_comparison_count_invalid:{field}")
    if summary["status"] not in {"IDENTICAL_DEAL_SETS", "DEAL_SET_DIFFERENCES_FOUND"}:
        raise ReviewDecisionLedgerError("dossier_comparison_status_invalid")
    if summary["earlier_deals"] != summary["unchanged_deals"] + summary["removed_count"] + summary["changed_count"]:
        raise ReviewDecisionLedgerError("dossier_earlier_count_inconsistent")
    if summary["later_deals"] != summary["unchanged_deals"] + summary["added_count"] + summary["changed_count"]:
        raise ReviewDecisionLedgerError("dossier_later_count_inconsistent")
    identical = summary["status"] == "IDENTICAL_DEAL_SETS"
    if (dossier["dossier_status"] == "IDENTICAL_EXPORTS_REQUIRE_SCOPE_ACK") != identical:
        raise ReviewDecisionLedgerError("dossier_status_summary_conflict")
    if identical and any(summary[field] for field in ("added_count", "removed_count", "changed_count")):
        raise ReviewDecisionLedgerError("dossier_identical_summary_has_differences")

    evidence = dossier.get("evidence")
    if not isinstance(evidence, dict) or set(evidence) != {"earlier", "later"}:
        raise ReviewDecisionLedgerError("dossier_evidence_invalid")
    for side in ("earlier", "later"):
        package = evidence[side]
        if not isinstance(package, dict) or not isinstance(package.get("manifest_ref"), str) or not package["manifest_ref"].strip():
            raise ReviewDecisionLedgerError(f"dossier_{side}_manifest_ref_invalid")
        if not isinstance(package.get("mapping_version"), str) or not package["mapping_version"].strip():
            raise ReviewDecisionLedgerError(f"dossier_{side}_mapping_version_invalid")
        for field in ("raw_sha256", "normalized_sha256"):
            value = package.get(field)
            if not isinstance(value, str) or len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
                raise ReviewDecisionLedgerError(f"dossier_{side}_{field}_invalid")
    items = dossier.get("review_items")
    if not isinstance(items, list):
        raise ReviewDecisionLedgerError("dossier_review_items_invalid")
    ids = set()
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("item_id"), str) or not item["item_id"]:
            raise ReviewDecisionLedgerError("dossier_item_invalid")
        if item["item_id"] in ids:
            raise ReviewDecisionLedgerError("dossier_duplicate_item")
        if item.get("review_status") != "PENDING":
            raise ReviewDecisionLedgerError("dossier_item_status_invalid")
        if not any(item["item_id"].startswith(prefix) for prefix in ("ADDED:", "REMOVED:", "CHANGED:")):
            raise ReviewDecisionLedgerError("dossier_item_id_prefix_invalid")
        ids.add(item["item_id"])
    item_counts = {
        "added_count": sum(item_id.startswith("ADDED:") for item_id in ids),
        "removed_count": sum(item_id.startswith("REMOVED:") for item_id in ids),
        "changed_count": sum(item_id.startswith("CHANGED:") for item_id in ids),
    }
    for field, actual in item_counts.items():
        if actual != summary[field]:
            raise ReviewDecisionLedgerError(f"dossier_review_item_count_mismatch:{field}")
    if len(ids) != summary["added_count"] + summary["removed_count"] + summary["changed_count"]:
        raise ReviewDecisionLedgerError("dossier_review_item_total_mismatch")
    return supplied, ids


def verify_review_decision_events(events: list[dict[str, Any]], dossier: Any) -> dict[str, Any]:
    """Verify one already-read ledger snapshot against its exact dossier scope."""
    dossier_hash, item_ids = _validate_dossier(dossier)
    if not isinstance(events, list):
        raise ReviewDecisionLedgerError("ledger_events_invalid")
    previous = GENESIS_HASH
    seen_items: set[str] = set()
    for sequence, event in enumerate(events, 1):
        if not isinstance(event, dict):
            raise ReviewDecisionLedgerError(f"event_not_object_at:{sequence}")
        if event.get("schema_version") != LEDGER_SCHEMA or event.get("sequence") != sequence:
            raise ReviewDecisionLedgerError(f"sequence_or_schema_invalid_at:{sequence}")
        if event.get("previous_event_hash") != previous:
            raise ReviewDecisionLedgerError(f"previous_hash_mismatch_at:{sequence}")
        supplied_hash = event.get("event_hash")
        unsigned = {key: value for key, value in event.items() if key != "event_hash"}
        if supplied_hash != _sha256(_canonical(unsigned)):
            raise ReviewDecisionLedgerError(f"event_hash_mismatch_at:{sequence}")
        if event.get("dossier_sha256") != dossier_hash or event.get("item_id") not in item_ids:
            raise ReviewDecisionLedgerError(f"dossier_or_item_scope_mismatch_at:{sequence}")
        if event.get("item_id") in seen_items:
            raise ReviewDecisionLedgerError(f"duplicate_item_decision_at:{sequence}")
        if event.get("decision") not in DECISIONS:
            raise ReviewDecisionLedgerError(f"decision_invalid_at:{sequence}")
        if event.get("reviewer_identity_authenticated") is not False:
            raise ReviewDecisionLedgerError(f"reviewer_authentication_claim_invalid_at:{sequence}")
        if event.get("execution_allowed") is not False:
            raise ReviewDecisionLedgerError(f"execution_safety_invariant_failed_at:{sequence}")
        if event.get("financial_ledger_mutation_allowed") is not False:
            raise ReviewDecisionLedgerError(f"financial_mutation_safety_invariant_failed_at:{sequence}")
        if event.get("decision_is_reviewer_assertion") is not True:
            raise ReviewDecisionLedgerError(f"decision_authority_claim_invalid_at:{sequence}")
        if event.get("evidence_refs_verified") is not False:
            raise ReviewDecisionLedgerError(f"evidence_reference_verification_claim_invalid_at:{sequence}")
        if event.get("decision_effect") != "REVIEW_ONLY_NO_FINANCIAL_MUTATION":
            raise ReviewDecisionLedgerError(f"decision_effect_invariant_failed_at:{sequence}")
        _utc(event.get("decided_at_utc"))
        if not isinstance(event.get("reviewer_label"), str) or not event["reviewer_label"].strip():
            raise ReviewDecisionLedgerError(f"reviewer_label_invalid_at:{sequence}")
        if not isinstance(event.get("rationale"), str) or not event["rationale"].strip():
            raise ReviewDecisionLedgerError(f"rationale_invalid_at:{sequence}")
        refs = event.get("evidence_refs")
        if not isinstance(refs, list) or any(not isinstance(ref, str) or not ref.strip() for ref in refs):
            raise ReviewDecisionLedgerError(f"evidence_refs_invalid_at:{sequence}")
        seen_items.add(event["item_id"])
        previous = supplied_hash
    return {
        "valid": True,
        "event_count": len(events),
        "decided_item_count": len(seen_items),
        "pending_item_ids": sorted(item_ids - seen_items),
        "last_event_hash": previous,
        "reviewer_identity_authenticated": False,
        "execution_allowed": False,
        "financial_ledger_mutation_allowed": False,
        "decision_is_reviewer_assertion": True,
        "evidence_refs_verified": False,
        "decision_effect": "REVIEW_ONLY_NO_FINANCIAL_MUTATION",
    }


def verify_review_decision_ledger(ledger_path: str | Path, dossier: Any) -> dict[str, Any]:
    """Read the ledger once and verify that immutable in-memory snapshot."""
    return verify_review_decision_events(_read(Path(ledger_path)), dossier)


def append_review_decision(
    dossier: Any,
    ledger_path: str | Path,
    *,
    item_id: str,
    decision: str,
    reviewer_label: str,
    rationale: str,
    evidence_refs: list[str],
    decided_at_utc: str,
) -> dict[str, Any]:
    dossier_hash, item_ids = _validate_dossier(dossier)
    if item_id not in item_ids:
        raise ReviewDecisionLedgerError("item_not_in_dossier")
    if decision not in DECISIONS:
        raise ReviewDecisionLedgerError("decision_invalid")
    if not isinstance(reviewer_label, str) or not reviewer_label.strip():
        raise ReviewDecisionLedgerError("reviewer_label_required")
    if not isinstance(rationale, str) or not rationale.strip():
        raise ReviewDecisionLedgerError("rationale_required")
    if not isinstance(evidence_refs, list) or any(not isinstance(ref, str) or not ref.strip() for ref in evidence_refs):
        raise ReviewDecisionLedgerError("evidence_refs_invalid")
    timestamp = _utc(decided_at_utc)
    path = Path(ledger_path)
    # Validate and inspect the same in-memory snapshot; do not verify then re-read.
    events = _read(path)
    existing = verify_review_decision_events(events, dossier)
    if any(event["item_id"] == item_id for event in events):
        raise ReviewDecisionLedgerError("item_already_has_decision")
    event = {
        "schema_version": LEDGER_SCHEMA,
        "sequence": existing["event_count"] + 1,
        "dossier_sha256": dossier_hash,
        "item_id": item_id,
        "decision": decision,
        "reviewer_label": reviewer_label.strip(),
        "reviewer_identity_authenticated": False,
        "decided_at_utc": timestamp,
        "rationale": rationale.strip(),
        "evidence_refs": evidence_refs,
        "previous_event_hash": existing["last_event_hash"],
        "execution_allowed": False,
        "financial_ledger_mutation_allowed": False,
        "decision_is_reviewer_assertion": True,
        "evidence_refs_verified": False,
        "decision_effect": "REVIEW_ONLY_NO_FINANCIAL_MUTATION",
    }
    event["event_hash"] = _sha256(_canonical(event))
    path.parent.mkdir(parents=True, exist_ok=True)
    # Single-writer local file. No concurrent appenders.
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(_canonical(event).decode("utf-8") + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    verified = verify_review_decision_ledger(path, dossier)
    return {"appended": True, "event_hash": event["event_hash"], **verified}


def main() -> int:
    parser = argparse.ArgumentParser(description="Append or verify offline MT5 export review decisions")
    sub = parser.add_subparsers(dest="command", required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("--dossier", required=True)
    verify.add_argument("--ledger", required=True)
    append = sub.add_parser("append")
    append.add_argument("--dossier", required=True)
    append.add_argument("--ledger", required=True)
    append.add_argument("--item-id", required=True)
    append.add_argument("--decision", choices=sorted(DECISIONS), required=True)
    append.add_argument("--reviewer-label", required=True)
    append.add_argument("--rationale", required=True)
    append.add_argument("--evidence-ref", action="append", default=[])
    append.add_argument("--decided-at-utc", required=True)
    args = parser.parse_args()
    try:
        dossier = json.loads(Path(args.dossier).read_text(encoding="utf-8"))
        if args.command == "verify":
            result = verify_review_decision_ledger(args.ledger, dossier)
        else:
            result = append_review_decision(
                dossier, args.ledger, item_id=args.item_id, decision=args.decision,
                reviewer_label=args.reviewer_label, rationale=args.rationale,
                evidence_refs=args.evidence_ref, decided_at_utc=args.decided_at_utc,
            )
    except (OSError, json.JSONDecodeError, ReviewDecisionLedgerError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
