"""Offline bridge for MT5 identity and manually imported prop rule snapshots.

No network, broker, MT5, website polling, rule activation, or execution path.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mgx.prop_firm_identity import (
    IdentityStatus,
    PropFirmAliasRecord,
    RuleDocumentSnapshot,
    TerminalBrokerMetadata,
    assess_rule_update,
    identify_prop_firm,
)


class OfflineBridgeError(ValueError):
    """Invalid offline metadata, alias registry, or rule snapshot envelope."""


RULE_DOCUMENT_SCHEMA = "mgx.prop-rule-document.v1"


def _required_string(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise OfflineBridgeError(f"{key}_required")
    return value


def load_alias_registry(payload: Any) -> tuple[PropFirmAliasRecord, ...]:
    if not isinstance(payload, list):
        raise OfflineBridgeError("aliases_must_be_a_list")
    records = []
    for item in payload:
        if not isinstance(item, dict):
            raise OfflineBridgeError("alias_record_must_be_an_object")
        try:
            record = PropFirmAliasRecord(
                firm_id=_required_string(item, "firm_id"),
                canonical_name=_required_string(item, "canonical_name"),
                company_aliases=tuple(item.get("company_aliases", ())),
                server_aliases=tuple(item.get("server_aliases", ())),
                official_domains=tuple(item.get("official_domains", ())),
                reviewed_by=_required_string(item, "reviewed_by"),
                reviewed_at_utc=_required_string(item, "reviewed_at_utc"),
                evidence_ref=_required_string(item, "evidence_ref"),
            )
            record.validate()
        except (TypeError, ValueError) as exc:
            raise OfflineBridgeError(f"invalid_alias_record:{exc}") from exc
        records.append(record)
    return tuple(records)


def _metadata_from_envelope(envelope: Any) -> tuple[TerminalBrokerMetadata, tuple[PropFirmAliasRecord, ...]]:
    if not isinstance(envelope, dict):
        raise OfflineBridgeError("envelope_must_be_an_object")
    if envelope.get("schema_version") != "mgx.mt5-broker-metadata.v1":
        raise OfflineBridgeError("unsupported_or_missing_schema_version")
    metadata_payload = envelope.get("metadata")
    if not isinstance(metadata_payload, dict):
        raise OfflineBridgeError("metadata_must_be_an_object")
    metadata = TerminalBrokerMetadata(
        company=_required_string(metadata_payload, "company"),
        server=_required_string(metadata_payload, "server"),
        observed_at_utc=_required_string(metadata_payload, "observed_at_utc"),
    )
    aliases = load_alias_registry(envelope.get("aliases"))
    return metadata, aliases


def assess_exported_metadata(envelope: Any) -> dict[str, Any]:
    """Return a deterministic identity report; never infer prop product/phase."""
    metadata, aliases = _metadata_from_envelope(envelope)
    assessment = identify_prop_firm(metadata, aliases)
    return {
        "schema_version": "mgx.prop-identity-assessment.v1",
        "identity_status": assessment.status.value,
        "firm_id": assessment.firm_id,
        "canonical_name": assessment.canonical_name,
        "matched_fields": list(assessment.matched_fields),
        "reason": assessment.reason,
        "product_id": None,
        "account_phase": None,
        "rule_update_status": "RULE_UNVERIFIED",
        "owner_review_required": True,
        "execution_allowed": False,
        "source_metadata_is_independent_proof": False,
    }


def _rule_snapshot(payload: Any) -> RuleDocumentSnapshot:
    if not isinstance(payload, dict):
        raise OfflineBridgeError("rule_snapshot_must_be_an_object")
    if payload.get("schema_version") != RULE_DOCUMENT_SCHEMA:
        raise OfflineBridgeError("unsupported_or_missing_rule_schema_version")
    fields = (
        "firm_id", "product_id", "phase", "version", "official_source_url",
        "retrieved_at_utc", "effective_from_utc", "content_sha256",
        "source_document_ref", "imported_by",
    )
    values = {field: _required_string(payload, field) for field in fields}
    return RuleDocumentSnapshot(**values)


def assess_rule_snapshot_update(
    identity_envelope: Any,
    current_payload: Any | None,
    candidate_payload: Any,
) -> dict[str, Any]:
    """Compare manually imported snapshots for one exact firm/product/phase scope."""
    metadata, aliases = _metadata_from_envelope(identity_envelope)
    identity = identify_prop_firm(metadata, aliases)
    alias_record = next(
        (record for record in aliases if record.firm_id == identity.firm_id),
        None,
    )
    if identity.status is not IdentityStatus.OWNER_REVIEWED_MATCH or alias_record is None:
        return {
            "schema_version": "mgx.prop-rule-assessment.v1",
            "identity_status": identity.status.value,
            "rule_update_status": "RULE_UNVERIFIED",
            "reason": "prop_firm_identity_not_owner_reviewed_or_ambiguous",
            "activate_candidate": False,
            "execution_allowed": False,
            "owner_review_required": True,
        }
    try:
        candidate = _rule_snapshot(candidate_payload)
        current = None if current_payload is None else _rule_snapshot(current_payload)
    except (OfflineBridgeError, TypeError, ValueError) as exc:
        return {
            "schema_version": "mgx.prop-rule-assessment.v1",
            "identity_status": identity.status.value,
            "rule_update_status": "RULE_UNVERIFIED",
            "reason": f"rule_snapshot_import_invalid:{exc}",
            "activate_candidate": False,
            "execution_allowed": False,
            "owner_review_required": True,
        }
    result = assess_rule_update(
        identity, alias_record, current=current, candidate=candidate,
    )
    return {
        "schema_version": "mgx.prop-rule-assessment.v1",
        "identity_status": identity.status.value,
        "firm_id": identity.firm_id,
        "product_id": candidate.product_id,
        "phase": candidate.phase,
        "candidate_version": candidate.version,
        "candidate_sha256": candidate.content_sha256.lower(),
        "rule_update_status": result.status.value,
        "reason": result.reason,
        "activate_candidate": False,
        "execution_allowed": False,
        "owner_review_required": True,
    }


def assess_files(metadata_path: str, aliases_path: str) -> dict[str, Any]:
    try:
        metadata = json.loads(Path(metadata_path).read_text(encoding="utf-8"))
        aliases = json.loads(Path(aliases_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise OfflineBridgeError("input_file_unreadable_or_invalid_json") from exc
    if not isinstance(metadata, dict):
        raise OfflineBridgeError("metadata_file_must_contain_an_object")
    return assess_exported_metadata({
        "schema_version": metadata.get("schema_version"),
        "metadata": metadata.get("metadata"),
        "aliases": aliases,
    })


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="MGX offline prop-firm identity and rule review")
    parser.add_argument("--metadata", required=True, help="MT5-exported metadata JSON")
    parser.add_argument("--aliases", required=True, help="owner-reviewed alias registry JSON")
    parser.add_argument("--current-rules", help="optional current rule snapshot JSON")
    parser.add_argument("--candidate-rules", help="manually imported candidate rule snapshot JSON")
    args = parser.parse_args()
    if bool(args.current_rules) != bool(args.candidate_rules):
        parser.error("--current-rules and --candidate-rules must be supplied together")
    try:
        if args.candidate_rules:
            metadata = json.loads(Path(args.metadata).read_text(encoding="utf-8"))
            aliases = json.loads(Path(args.aliases).read_text(encoding="utf-8"))
            candidate = json.loads(Path(args.candidate_rules).read_text(encoding="utf-8"))
            current = (
                json.loads(Path(args.current_rules).read_text(encoding="utf-8"))
                if args.current_rules else None
            )
            if not isinstance(metadata, dict):
                raise OfflineBridgeError("metadata_file_must_contain_an_object")
            report = assess_rule_snapshot_update({
                "schema_version": metadata.get("schema_version"),
                "metadata": metadata.get("metadata"),
                "aliases": aliases,
            }, current, candidate)
        else:
            report = assess_files(args.metadata, args.aliases)
    except (OfflineBridgeError, OSError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
