"""Offline, ordered review workflow for MGX prop-firm rule packages.

This is a local review journal, not an identity/authentication system. Every
recorded decision is a human-entered label and timestamp. It cannot activate
rules, enable execution, connect to a broker, or fetch external sources.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mgx.prop_firm_owner_review_audit import audit_owner_review_package

WORKFLOW_SCHEMA = "mgx.prop-firm-multistage-review.v1"
STAGES = (
    "IDENTITY_REVIEW",
    "PRODUCT_PHASE_REVIEW",
    "RULE_CHANGE_REVIEW",
    "OWNER_DECISION",
)
INITIAL_STATE = "IDENTITY_PENDING"
NEXT_STATE = {
    "IDENTITY_REVIEW": "SCOPE_PENDING",
    "PRODUCT_PHASE_REVIEW": "CHANGE_REVIEW_PENDING",
    "RULE_CHANGE_REVIEW": "OWNER_DECISION_PENDING",
    "OWNER_DECISION": "ACCEPTED_FOR_LATER_REVIEW",
}
EXPECTED_STAGE = {
    "IDENTITY_PENDING": "IDENTITY_REVIEW",
    "SCOPE_PENDING": "PRODUCT_PHASE_REVIEW",
    "CHANGE_REVIEW_PENDING": "RULE_CHANGE_REVIEW",
    "OWNER_DECISION_PENDING": "OWNER_DECISION",
}
TERMINAL_STATES = {"ACCEPTED_FOR_LATER_REVIEW", "REJECTED"}


class ReviewWorkflowError(ValueError):
    """Invalid package, journal, or out-of-order review action."""


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _utc_timestamp(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ReviewWorkflowError("review_timestamp_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ReviewWorkflowError("review_timestamp_invalid_iso8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ReviewWorkflowError("review_timestamp_must_be_utc")
    return value


def _package_hash(package: Any) -> str:
    report = audit_owner_review_package(package)
    if report.get("audit_status") != "PASS":
        raise ReviewWorkflowError("owner_review_package_audit_failed:" + ",".join(report.get("errors", [])))
    value = package.get("package_sha256")
    if not isinstance(value, str) or len(value) != 64:
        raise ReviewWorkflowError("package_sha256_invalid")
    return value


def _read_journal(path: str | Path, package_sha256: str) -> tuple[list[dict[str, Any]], str]:
    journal = Path(path)
    if not journal.exists():
        return [], INITIAL_STATE
    try:
        raw_lines = journal.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise ReviewWorkflowError(f"journal_read_failed:{exc}") from exc
    events: list[dict[str, Any]] = []
    state = INITIAL_STATE
    previous_hash = "0" * 64
    actors: set[str] = set()
    for expected_sequence, line in enumerate(raw_lines, start=1):
        if not line.strip():
            raise ReviewWorkflowError("journal_blank_line")
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ReviewWorkflowError("journal_invalid_json") from exc
        if not isinstance(event, dict):
            raise ReviewWorkflowError("journal_event_must_be_object")
        expected_fields = {
            "schema_version", "sequence", "package_sha256", "stage", "decision",
            "actor_label", "recorded_at_utc", "previous_event_hash", "event_hash",
            "rules_activated", "execution_allowed",
        }
        if set(event) != expected_fields:
            raise ReviewWorkflowError("journal_event_fields_invalid")
        if event.get("schema_version") != WORKFLOW_SCHEMA:
            raise ReviewWorkflowError("journal_schema_invalid")
        if type(event.get("sequence")) is not int or event["sequence"] != expected_sequence:
            raise ReviewWorkflowError("journal_sequence_invalid")
        if event.get("package_sha256") != package_sha256:
            raise ReviewWorkflowError("journal_package_hash_mismatch")
        if event.get("previous_event_hash") != previous_hash:
            raise ReviewWorkflowError("journal_previous_hash_mismatch")
        if event.get("rules_activated") is not False or event.get("execution_allowed") is not False:
            raise ReviewWorkflowError("journal_safety_flags_must_be_false")
        stage = event.get("stage")
        decision = event.get("decision")
        actor = event.get("actor_label")
        if state in TERMINAL_STATES or EXPECTED_STAGE.get(state) != stage:
            raise ReviewWorkflowError("journal_stage_order_invalid")
        if decision not in {"ACCEPT", "REJECT"}:
            raise ReviewWorkflowError("journal_decision_invalid")
        if not isinstance(actor, str) or not actor.strip() or actor in actors:
            raise ReviewWorkflowError("reviewer_labels_must_be_nonempty_and_distinct")
        _utc_timestamp(event.get("recorded_at_utc"))
        unhashed = dict(event)
        claimed_hash = unhashed.pop("event_hash")
        calculated_hash = _sha256(_canonical(unhashed))
        if not isinstance(claimed_hash, str) or claimed_hash != calculated_hash:
            raise ReviewWorkflowError("journal_event_hash_mismatch")
        state = "REJECTED" if decision == "REJECT" else NEXT_STATE[stage]
        actors.add(actor)
        previous_hash = claimed_hash
        events.append(event)
    return events, state


def verify_review_workflow(journal_path: str | Path, package: Any) -> dict[str, Any]:
    """Verify the complete local chain and its binding to an audited package."""
    package_sha = _package_hash(package)
    events, state = _read_journal(journal_path, package_sha)
    return {
        "schema_version": WORKFLOW_SCHEMA,
        "valid": True,
        "state": state,
        "event_count": len(events),
        "last_event_hash": events[-1]["event_hash"] if events else "0" * 64,
        "next_stage": EXPECTED_STAGE.get(state),
        "terminal": state in TERMINAL_STATES,
        "rules_activated": False,
        "execution_allowed": False,
    }


def append_review_step(
    journal_path: str | Path,
    package: Any,
    *,
    stage: str,
    decision: str,
    actor_label: str,
    recorded_at_utc: str,
) -> dict[str, Any]:
    """Append one valid review decision. The journal is single-writer/local-only."""
    package_sha = _package_hash(package)
    events, state = _read_journal(journal_path, package_sha)
    if state in TERMINAL_STATES:
        raise ReviewWorkflowError("review_workflow_already_terminal")
    expected = EXPECTED_STAGE.get(state)
    if stage != expected:
        raise ReviewWorkflowError(f"review_stage_out_of_order:expected_{expected}")
    if decision not in {"ACCEPT", "REJECT"}:
        raise ReviewWorkflowError("review_decision_invalid")
    if not isinstance(actor_label, str) or not actor_label.strip():
        raise ReviewWorkflowError("reviewer_label_required")
    if any(event["actor_label"] == actor_label for event in events):
        raise ReviewWorkflowError("reviewer_labels_must_be_distinct")
    timestamp = _utc_timestamp(recorded_at_utc)
    previous_hash = events[-1]["event_hash"] if events else "0" * 64
    event = {
        "schema_version": WORKFLOW_SCHEMA,
        "sequence": len(events) + 1,
        "package_sha256": package_sha,
        "stage": stage,
        "decision": decision,
        "actor_label": actor_label,
        "recorded_at_utc": timestamp,
        "previous_event_hash": previous_hash,
        "rules_activated": False,
        "execution_allowed": False,
    }
    event["event_hash"] = _sha256(_canonical(event))
    path = Path(journal_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(event, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
    except OSError as exc:
        raise ReviewWorkflowError(f"journal_append_failed:{exc}") from exc
    new_state = "REJECTED" if decision == "REJECT" else NEXT_STATE[stage]
    return {
        "appended": True,
        "sequence": event["sequence"],
        "stage": stage,
        "state": new_state,
        "event_hash": event["event_hash"],
        "rules_activated": False,
        "execution_allowed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify an offline MGX prop-rule multi-stage review journal")
    parser.add_argument("--package", required=True)
    parser.add_argument("--journal", required=True)
    args = parser.parse_args()
    try:
        package = json.loads(Path(args.package).read_text(encoding="utf-8"))
        report = verify_review_workflow(args.journal, package)
    except (OSError, json.JSONDecodeError, ReviewWorkflowError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
