"""Independent structural audit for local MGX prop-firm review packages.

This checks package integrity and safety invariants only. It does not authenticate
the owner, source publisher, timestamps, or underlying prop-firm rules.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

AUDIT_SCHEMA = "mgx.prop-firm-owner-review-audit.v1"
PACKAGE_SCHEMA = "mgx.prop-firm-owner-review-package.v1"
TOP_LEVEL_FIELDS = {
    "schema_version", "package_status", "identity", "rule_snapshot",
    "source_evidence", "ledger", "owner_review", "activate_candidate",
    "rules_activated", "execution_allowed", "account_data_included",
    "network_access_used", "package_sha256",
}
SECTION_FIELDS = {
    "identity": {"identity_status", "firm_id", "product_id", "phase", "matched_fields"},
    "rule_snapshot": {
        "version", "content_sha256", "official_source_url", "retrieved_at_utc",
        "effective_from_utc", "source_document_ref", "imported_by",
    },
    "source_evidence": {"valid", "sha256", "size_bytes"},
    "ledger": {
        "valid", "event_count", "last_event_hash", "candidate_event_id",
        "candidate_event_hash",
    },
    "owner_review": {
        "decision", "actor_label", "decided_at_utc",
        "decision_is_authenticated", "meaning",
    },
}
DECISION_STATUS = {
    "PENDING": ("READY_FOR_OWNER_REVIEW", "awaiting_owner_decision"),
    "ACCEPT_FOR_REVIEW": ("ACCEPTED_FOR_LATER_REVIEW", "accepted_for_later_review_only"),
    "REJECT": ("REJECTED_BY_RECORDED_OPERATOR", "rejected_by_recorded_operator"),
}
FALSE_ONLY_FLAGS = (
    "activate_candidate", "rules_activated", "execution_allowed",
    "account_data_included", "network_access_used",
)


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _is_sha256(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != 64:
        return False
    try:
        int(value, 16)
    except ValueError:
        return False
    return True


def audit_owner_review_package(package: Any) -> dict[str, Any]:
    """Return a deterministic PASS/FAIL report without modifying the package."""
    errors: list[str] = []
    if not isinstance(package, dict):
        return {
            "audit_schema_version": AUDIT_SCHEMA,
            "audit_status": "FAIL",
            "errors": ["package_must_be_object"],
            "execution_allowed": False,
        }

    if set(package) != TOP_LEVEL_FIELDS:
        errors.append("top_level_fields_mismatch")
    if package.get("schema_version") != PACKAGE_SCHEMA:
        errors.append("package_schema_invalid")

    for section, expected in SECTION_FIELDS.items():
        value = package.get(section)
        if not isinstance(value, dict) or set(value) != expected:
            errors.append(f"{section}_fields_invalid")

    for flag in FALSE_ONLY_FLAGS:
        if package.get(flag) is not False:
            errors.append(f"{flag}_must_be_false")

    identity = package.get("identity")
    if isinstance(identity, dict) and set(identity) == SECTION_FIELDS["identity"]:
        for field in ("identity_status", "firm_id", "product_id", "phase"):
            if not isinstance(identity.get(field), str) or not identity[field].strip():
                errors.append(f"identity_{field}_invalid")
        if not isinstance(identity.get("matched_fields"), list):
            errors.append("identity_matched_fields_invalid")

    snapshot = package.get("rule_snapshot")
    if isinstance(snapshot, dict) and set(snapshot) == SECTION_FIELDS["rule_snapshot"]:
        for field in ("version", "content_sha256", "official_source_url",
                      "retrieved_at_utc", "effective_from_utc",
                      "source_document_ref", "imported_by"):
            if not isinstance(snapshot.get(field), str) or not snapshot[field].strip():
                errors.append(f"rule_snapshot_{field}_invalid")
        if not _is_sha256(snapshot.get("content_sha256")):
            errors.append("rule_snapshot_content_sha256_invalid")
        if not str(snapshot.get("official_source_url", "")).startswith("https://"):
            errors.append("rule_snapshot_source_must_be_https")

    source = package.get("source_evidence")
    if isinstance(source, dict) and set(source) == SECTION_FIELDS["source_evidence"]:
        if source.get("valid") is not True:
            errors.append("source_evidence_not_valid")
        if not _is_sha256(source.get("sha256")):
            errors.append("source_evidence_sha256_invalid")
        if source.get("sha256") != (snapshot if isinstance(snapshot, dict) else {}).get("content_sha256"):
            errors.append("source_evidence_hash_mismatch")
        if type(source.get("size_bytes")) is not int or source["size_bytes"] < 0:
            errors.append("source_evidence_size_invalid")

    ledger = package.get("ledger")
    if isinstance(ledger, dict) and set(ledger) == SECTION_FIELDS["ledger"]:
        if ledger.get("valid") is not True:
            errors.append("ledger_not_valid")
        if type(ledger.get("event_count")) is not int or ledger["event_count"] < 1:
            errors.append("ledger_event_count_invalid")
        for field in ("last_event_hash", "candidate_event_id", "candidate_event_hash"):
            if not _is_sha256(ledger.get(field)):
                errors.append(f"ledger_{field}_invalid")

    review = package.get("owner_review")
    if isinstance(review, dict) and set(review) == SECTION_FIELDS["owner_review"]:
        decision = review.get("decision")
        expected = DECISION_STATUS.get(decision)
        if expected is None:
            errors.append("owner_decision_invalid")
        else:
            if package.get("package_status") != expected[0]:
                errors.append("package_status_decision_mismatch")
            if review.get("meaning") != expected[1]:
                errors.append("owner_decision_meaning_mismatch")
        if review.get("decision_is_authenticated") is not False:
            errors.append("owner_decision_must_not_claim_authentication")
        actor = review.get("actor_label")
        timestamp = review.get("decided_at_utc")
        if decision == "PENDING":
            if actor is not None or timestamp is not None:
                errors.append("pending_decision_has_actor_or_timestamp")
        elif expected is not None:
            if not isinstance(actor, str) or not actor.strip():
                errors.append("owner_actor_missing")
            if not isinstance(timestamp, str) or not timestamp.strip():
                errors.append("owner_decision_timestamp_missing")
            else:
                try:
                    parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
                    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
                        errors.append("owner_decision_timestamp_not_utc")
                except ValueError:
                    errors.append("owner_decision_timestamp_invalid")

    claimed_hash = package.get("package_sha256")
    if not _is_sha256(claimed_hash):
        errors.append("package_sha256_invalid")
    else:
        unhashed = dict(package)
        unhashed.pop("package_sha256", None)
        calculated = hashlib.sha256(_canonical(unhashed)).hexdigest()
        if not hmac.compare_digest(claimed_hash, calculated):
            errors.append("package_sha256_mismatch")

    return {
        "audit_schema_version": AUDIT_SCHEMA,
        "audit_status": "PASS" if not errors else "FAIL",
        "errors": sorted(set(errors)),
        "package_sha256": claimed_hash if _is_sha256(claimed_hash) else None,
        "execution_allowed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit a local MGX owner-review JSON package")
    parser.add_argument("--package", required=True)
    args = parser.parse_args()
    try:
        package = json.loads(Path(args.package).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
    report = audit_owner_review_package(package)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
    return 0 if report["audit_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
