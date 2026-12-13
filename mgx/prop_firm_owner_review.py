"""Offline owner-review package for verified prop-rule evidence.

A recorded owner decision is a review disposition only. It never activates rules
or authorizes execution. No network, MT5, broker, or account-data export exists.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mgx.prop_firm_offline_bridge import assess_rule_snapshot_update
from mgx.prop_firm_rule_ledger import RuleLedgerError, _read_events, verify_ledger
from mgx.prop_firm_source_evidence import SourceEvidenceError, verify_source_document

PACKAGE_SCHEMA = "mgx.prop-firm-owner-review-package.v1"
DECISIONS = {"PENDING", "ACCEPT_FOR_REVIEW", "REJECT"}


class OwnerReviewPackageError(ValueError):
    """Invalid or incomplete evidence for an owner-review package."""


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _validate_decision(decision: str, actor: str | None, decided_at_utc: str | None) -> None:
    if decision not in DECISIONS:
        raise OwnerReviewPackageError("owner_decision_invalid")
    if decision == "PENDING":
        if actor is not None or decided_at_utc is not None:
            raise OwnerReviewPackageError("pending_decision_must_not_claim_owner_actor_or_time")
        return
    if not isinstance(actor, str) or not actor.strip():
        raise OwnerReviewPackageError("owner_actor_required_for_decision")
    if not isinstance(decided_at_utc, str) or not decided_at_utc.strip():
        raise OwnerReviewPackageError("decision_timestamp_required")
    try:
        parsed = datetime.fromisoformat(decided_at_utc.replace("Z", "+00:00"))
    except ValueError as exc:
        raise OwnerReviewPackageError("decision_timestamp_invalid_iso8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise OwnerReviewPackageError("decision_timestamp_must_include_timezone")
    if parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise OwnerReviewPackageError("decision_timestamp_must_be_utc")


def build_owner_review_package(
    identity_envelope: Any,
    candidate_snapshot: Any,
    ledger_path: str | Path,
    *,
    evidence_root: str | Path,
    owner_decision: str = "PENDING",
    owner_actor: str | None = None,
    decision_at_utc: str | None = None,
) -> dict[str, Any]:
    """Build a deterministic, local-only dossier from verified existing evidence."""
    _validate_decision(owner_decision, owner_actor, decision_at_utc)
    if not isinstance(candidate_snapshot, dict):
        raise OwnerReviewPackageError("candidate_snapshot_must_be_object")

    assessment = assess_rule_snapshot_update(identity_envelope, None, candidate_snapshot)
    if assessment.get("rule_update_status") == "RULE_UNVERIFIED":
        raise OwnerReviewPackageError(f"identity_or_rule_scope_unverified:{assessment.get('reason')}")

    try:
        evidence = verify_source_document(
            candidate_snapshot.get("source_document_ref"),
            evidence_root,
            candidate_snapshot.get("content_sha256"),
        )
        ledger = verify_ledger(ledger_path, evidence_root=evidence_root)
        events = _read_events(Path(ledger_path))
    except (SourceEvidenceError, RuleLedgerError, OSError, TypeError, ValueError) as exc:
        raise OwnerReviewPackageError(f"evidence_or_ledger_verification_failed:{exc}") from exc

    candidate_event_id = _sha256(_canonical(candidate_snapshot))
    matching_events = [event for event in events if event.get("event_id") == candidate_event_id]
    if len(matching_events) != 1:
        raise OwnerReviewPackageError("candidate_snapshot_not_uniquely_present_in_verified_ledger")
    event = matching_events[0]
    if event.get("snapshot") != candidate_snapshot:
        raise OwnerReviewPackageError("ledger_snapshot_does_not_match_candidate")

    package_status = {
        "PENDING": "READY_FOR_OWNER_REVIEW",
        "ACCEPT_FOR_REVIEW": "ACCEPTED_FOR_LATER_REVIEW",
        "REJECT": "REJECTED_BY_RECORDED_OPERATOR",
    }[owner_decision]
    package = {
        "schema_version": PACKAGE_SCHEMA,
        "package_status": package_status,
        "identity": {
            "identity_status": assessment.get("identity_status"),
            "firm_id": assessment.get("firm_id"),
            "product_id": assessment.get("product_id"),
            "phase": assessment.get("phase"),
            "matched_fields": assessment.get("matched_fields", []),
        },
        "rule_snapshot": {
            "version": candidate_snapshot.get("version"),
            "content_sha256": candidate_snapshot.get("content_sha256"),
            "official_source_url": candidate_snapshot.get("official_source_url"),
            "retrieved_at_utc": candidate_snapshot.get("retrieved_at_utc"),
            "effective_from_utc": candidate_snapshot.get("effective_from_utc"),
            "source_document_ref": candidate_snapshot.get("source_document_ref"),
            "imported_by": candidate_snapshot.get("imported_by"),
        },
        "source_evidence": {
            "valid": evidence["valid"],
            "sha256": evidence["sha256"],
            "size_bytes": evidence["size_bytes"],
        },
        "ledger": {
            "valid": ledger["valid"],
            "event_count": ledger["event_count"],
            "last_event_hash": ledger["last_event_hash"],
            "candidate_event_id": event["event_id"],
            "candidate_event_hash": event["event_hash"],
        },
        "owner_review": {
            "decision": owner_decision,
            "actor_label": owner_actor,
            "decided_at_utc": decision_at_utc,
            "decision_is_authenticated": False,
            "meaning": (
                "accepted_for_later_review_only"
                if owner_decision == "ACCEPT_FOR_REVIEW"
                else "rejected_by_recorded_operator"
                if owner_decision == "REJECT"
                else "awaiting_owner_decision"
            ),
        },
        "activate_candidate": False,
        "rules_activated": False,
        "execution_allowed": False,
        "account_data_included": False,
        "network_access_used": False,
    }
    package["package_sha256"] = _sha256(_canonical(package))
    return package


def main() -> int:
    parser = argparse.ArgumentParser(description="Build an offline MGX prop-firm owner-review package")
    parser.add_argument("--identity", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--ledger", required=True)
    parser.add_argument("--evidence-root", required=True)
    parser.add_argument("--decision", choices=sorted(DECISIONS), default="PENDING")
    parser.add_argument("--owner-actor")
    parser.add_argument("--decision-at-utc")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        identity = json.loads(Path(args.identity).read_text(encoding="utf-8"))
        candidate = json.loads(Path(args.candidate).read_text(encoding="utf-8"))
        package = build_owner_review_package(
            identity, candidate, args.ledger, evidence_root=args.evidence_root,
            owner_decision=args.decision, owner_actor=args.owner_actor,
            decision_at_utc=args.decision_at_utc,
        )
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(package, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        with output.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
    except (OSError, json.JSONDecodeError, OwnerReviewPackageError) as exc:
        parser.error(str(exc))
    print(json.dumps({"written": str(output), "package_sha256": package["package_sha256"],
                      "execution_allowed": False}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
