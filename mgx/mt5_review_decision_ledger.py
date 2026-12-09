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
    items = dossier.get("review_items")
    if not isinstance(items, list):
        raise ReviewDecisionLedgerError("dossier_review_items_invalid")
    ids = set()
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("item_id"), str) or not item["item_id"]:
            raise ReviewDecisionLedgerError("dossier_item_invalid")
        if item["item_id"] in ids:
            raise ReviewDecisionLedgerError("dossier_duplicate_item")
        ids.add(item["item_id"])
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
    existing = verify_review_decision_ledger(path, dossier)
    events = _read(path)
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
