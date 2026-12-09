"""Offline bridge from an exported MT5 broker-metadata envelope to prop identity.

Input is operator-exported local metadata plus an owner-reviewed alias registry.
This module never connects to MT5, the network, a broker, or a prop-firm website.
It never imports/activates trading rules or grants execution permission.
"""
from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
from typing import Any

from mgx.prop_firm_identity import (
    PropFirmAliasRecord,
    TerminalBrokerMetadata,
    identify_prop_firm,
)


class OfflineBridgeError(ValueError):
    """Invalid offline metadata or alias-registry envelope."""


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


def assess_exported_metadata(envelope: Any) -> dict[str, Any]:
    """Return a deterministic identity report; never infer prop product/phase."""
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
    parser = argparse.ArgumentParser(description="MGX offline prop-firm identity assessment")
    parser.add_argument("--metadata", required=True, help="MT5-exported metadata JSON")
    parser.add_argument("--aliases", required=True, help="owner-reviewed alias registry JSON")
    args = parser.parse_args()
    try:
        report = assess_files(args.metadata, args.aliases)
    except OfflineBridgeError as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
