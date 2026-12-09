"""Local append-only hash-chained ledger for manually imported prop rule snapshots.

Single-writer local file only. This is tamper-evident, not immutable storage.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mgx.prop_firm_source_evidence import SourceEvidenceError, verify_source_document

from mgx.prop_firm_offline_bridge import (
    RULE_DOCUMENT_SCHEMA,
    OfflineBridgeError,
    _rule_snapshot,
    assess_rule_snapshot_update,
)

LEDGER_SCHEMA = "mgx.prop-rule-audit-event.v1"
GENESIS_HASH = "0" * 64


class RuleLedgerError(ValueError):
    """Invalid or tampered local rule audit ledger."""


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _read_events(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    events = []
    try:
        with path.open("r", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    raise RuleLedgerError(f"blank_line_at:{line_number}")
                item = json.loads(line)
                if not isinstance(item, dict):
                    raise RuleLedgerError(f"event_not_object_at:{line_number}")
                events.append(item)
    except (OSError, json.JSONDecodeError) as exc:
        raise RuleLedgerError("ledger_unreadable_or_invalid_json") from exc
    return events


def verify_ledger(
    ledger_path: str | Path,
    *,
    evidence_root: str | Path | None = None,
) -> dict[str, Any]:
    path = Path(ledger_path)
    events = _read_events(path)
    previous = GENESIS_HASH
    seen_ids: set[str] = set()
    for expected_sequence, event in enumerate(events, 1):
        if event.get("schema_version") != LEDGER_SCHEMA:
            raise RuleLedgerError(f"unsupported_schema_at:{expected_sequence}")
        if event.get("sequence") != expected_sequence:
            raise RuleLedgerError(f"sequence_mismatch_at:{expected_sequence}")
        if event.get("previous_event_hash") != previous:
            raise RuleLedgerError(f"previous_hash_mismatch_at:{expected_sequence}")
        event_hash = event.get("event_hash")
        unsigned = {key: value for key, value in event.items() if key != "event_hash"}
        calculated = _sha256(_canonical(unsigned))
        if event_hash != calculated:
            raise RuleLedgerError(f"event_hash_mismatch_at:{expected_sequence}")
        event_id = event.get("event_id")
        if not isinstance(event_id, str) or event_id in seen_ids:
            raise RuleLedgerError(f"duplicate_or_invalid_event_id_at:{expected_sequence}")
        seen_ids.add(event_id)
        snapshot = event.get("snapshot")
        if not isinstance(snapshot, dict) or snapshot.get("schema_version") != RULE_DOCUMENT_SCHEMA:
            raise RuleLedgerError(f"snapshot_invalid_at:{expected_sequence}")
        try:
            _rule_snapshot(snapshot)
        except (OfflineBridgeError, TypeError, ValueError) as exc:
            raise RuleLedgerError(f"snapshot_invalid_at:{expected_sequence}") from exc
        if evidence_root is not None:
            try:
                verify_source_document(
                    snapshot.get("source_document_ref"),
                    evidence_root,
                    snapshot.get("content_sha256"),
                )
            except (SourceEvidenceError, TypeError, ValueError) as exc:
                raise RuleLedgerError(f"source_evidence_invalid_at:{expected_sequence}:{exc}") from exc
        previous = event_hash
    return {
        "valid": True,
        "event_count": len(events),
        "last_event_hash": previous,
        "ledger_path": str(path),
        "execution_allowed": False,
        "rules_activated": False,
    }


def append_rule_snapshot(
    identity_envelope: Any,
    candidate_snapshot: Any,
    ledger_path: str | Path,
    *,
    evidence_root: str | Path,
    current_snapshot: Any | None = None,
) -> dict[str, Any]:
    """Validate a candidate, then append its audit event; never activate rules."""
    assessment = assess_rule_snapshot_update(
        identity_envelope, current_snapshot, candidate_snapshot,
    )
    if assessment["rule_update_status"] == "RULE_UNVERIFIED":
        raise RuleLedgerError(f"candidate_not_eligible_for_ledger:{assessment['reason']}")
    snapshot = dict(candidate_snapshot)
    try:
        verify_source_document(
            snapshot.get("source_document_ref"), evidence_root, snapshot.get("content_sha256"),
        )
    except (SourceEvidenceError, TypeError, ValueError) as exc:
        raise RuleLedgerError(f"candidate_source_evidence_invalid:{exc}") from exc
    snapshot_id = _sha256(_canonical(snapshot))
    path = Path(ledger_path)
    existing = verify_ledger(path, evidence_root=evidence_root)
    events = _read_events(path)
    if any(event["event_id"] == snapshot_id for event in events):
        return {
            "appended": False,
            "duplicate": True,
            "event_id": snapshot_id,
            "assessment": assessment,
            **existing,
        }
    previous_hash = existing["last_event_hash"]
    event = {
        "schema_version": LEDGER_SCHEMA,
        "sequence": existing["event_count"] + 1,
        "event_id": snapshot_id,
        "recorded_at_utc": _utc_now(),
        "previous_event_hash": previous_hash,
        "assessment_status": assessment["rule_update_status"],
        "assessment_reason": assessment["reason"],
        "snapshot": snapshot,
        "activate_candidate": False,
        "execution_allowed": False,
    }
    event["event_hash"] = _sha256(_canonical(event))
    path.parent.mkdir(parents=True, exist_ok=True)
    # Single-writer contract: do not run concurrent appenders against this file.
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(_canonical(event).decode("utf-8") + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    verified = verify_ledger(path, evidence_root=evidence_root)
    return {
        "appended": True,
        "duplicate": False,
        "event_id": snapshot_id,
        "assessment": assessment,
        **verified,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="MGX local prop-rule audit ledger")
    sub = parser.add_subparsers(dest="command", required=True)
    verify = sub.add_parser("verify", help="verify the complete hash chain")
    verify.add_argument("--ledger", required=True)
    verify.add_argument("--evidence-root", required=True, help="local root used to verify every archived source document")
    append = sub.add_parser("append", help="append one manually imported rule snapshot")
    append.add_argument("--identity", required=True, help="MT5 identity envelope JSON")
    append.add_argument("--candidate", required=True, help="rule snapshot JSON")
    append.add_argument("--current", help="optional current snapshot JSON")
    append.add_argument("--ledger", required=True)
    append.add_argument("--evidence-root", required=True, help="local root containing the archived source document")
    args = parser.parse_args()
    try:
        if args.command == "verify":
            result = verify_ledger(args.ledger, evidence_root=args.evidence_root)
        else:
            identity = json.loads(Path(args.identity).read_text(encoding="utf-8"))
            candidate = json.loads(Path(args.candidate).read_text(encoding="utf-8"))
            current = (
                json.loads(Path(args.current).read_text(encoding="utf-8"))
                if args.current else None
            )
            result = append_rule_snapshot(identity, candidate, args.ledger,
                                           evidence_root=args.evidence_root,
                                           current_snapshot=current)
    except (OSError, json.JSONDecodeError, RuleLedgerError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
