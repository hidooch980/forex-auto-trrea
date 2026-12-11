"""Versioned input/output contract catalogue for the 12 MGX departments.

These are interface specifications, not running agents, data providers, or workers.
Payload execution remains owned by the existing single MGXCore and its adapters.
"""
from __future__ import annotations

from dataclasses import dataclass

from mgx.departments import DEPARTMENTS, Department


CONTRACT_VERSION = "1.0.0"
ALLOWED_FIELD_TYPES = frozenset({"mapping", "sequence", "string", "boolean", "number"})
COMMON_EVIDENCE_FIELDS = (
    "source_id",
    "dataset_id",
    "as_of_utc",
    "quality_status",
    "limitations",
)


@dataclass(frozen=True)
class DepartmentIOContract:
    department_id: str
    version: str
    input_fields: tuple[tuple[str, str], ...]
    output_fields: tuple[tuple[str, str], ...]
    evidence_envelope: tuple[str, ...]
    failure_dispositions: tuple[str, ...]
    authority_boundary: str


# Field types describe the outer interface shape. Domain-specific validation
# (price units, UTC, instrument identity, signatures, etc.) remains a gate.
CONTRACTS = (
    DepartmentIOContract("D01", CONTRACT_VERSION, (("point_in_time_ohlcv", "sequence"), ("instrument_metadata", "mapping")), (("structure_report", "mapping"), ("zone_candidates", "sequence")), COMMON_EVIDENCE_FIELDS, ("BLOCKED", "INSUFFICIENT_EVIDENCE", "NO_TRADE"), "Research-only structure and zone hypotheses; no orders."),
    DepartmentIOContract("D02", CONTRACT_VERSION, (("versioned_features", "mapping"), ("frozen_datasets", "sequence")), (("statistical_report", "mapping"), ("sensitivity_report", "mapping")), COMMON_EVIDENCE_FIELDS, ("BLOCKED", "INSUFFICIENT_EVIDENCE", "NO_TRADE"), "Statistical research only; no uncalibrated probability or profit guarantee."),
    DepartmentIOContract("D03", CONTRACT_VERSION, (("provider_dataset", "mapping"), ("venue_calendar", "mapping")), (("validated_data_envelope", "mapping"), ("quality_quarantine", "sequence")), COMMON_EVIDENCE_FIELDS, ("BLOCKED", "QUARANTINED", "INSUFFICIENT_EVIDENCE"), "May validate or quarantine; may not fabricate or silently repair prices."),
    DepartmentIOContract("D04", CONTRACT_VERSION, (("timestamped_quotes_and_fills", "sequence"), ("fee_schedule", "mapping")), (("execution_cost_report", "mapping"), ("stratified_comparison", "mapping")), COMMON_EVIDENCE_FIELDS, ("BLOCKED", "INSUFFICIENT_EVIDENCE", "NO_TRADE"), "Execution-cost research only; no broker connection or order submission."),
    DepartmentIOContract("D05", CONTRACT_VERSION, (("dated_primary_sources", "sequence"), ("macro_series", "mapping")), (("macro_scenarios", "mapping"), ("event_risk_map", "mapping")), COMMON_EVIDENCE_FIELDS, ("BLOCKED", "INSUFFICIENT_EVIDENCE", "NO_TRADE"), "Separate sourced facts from interpretation; no news-only trade signal."),
    DepartmentIOContract("D06", CONTRACT_VERSION, (("validated_ohlcv", "sequence"), ("declared_parameters", "mapping")), (("pattern_candidates", "sequence"), ("indicator_report", "mapping")), COMMON_EVIDENCE_FIELDS, ("BLOCKED", "INSUFFICIENT_EVIDENCE", "NO_TRADE"), "Pattern research only; no look-ahead or standalone order instruction."),
    DepartmentIOContract("D07", CONTRACT_VERSION, (("licensed_sources", "sequence"), ("official_calendars", "sequence")), (("verified_event_briefs", "sequence"), ("uncertainty_labels", "mapping")), COMMON_EVIDENCE_FIELDS, ("BLOCKED", "QUARANTINED", "INSUFFICIENT_EVIDENCE"), "No fabricated news or unlicensed republication."),
    DepartmentIOContract("D08", CONTRACT_VERSION, (("canonical_asset_registry", "mapping"), ("protocol_sources", "sequence"), ("venue_data", "mapping")), (("asset_dossier", "mapping"), ("protocol_risk_report", "mapping")), COMMON_EVIDENCE_FIELDS, ("BLOCKED", "INSUFFICIENT_EVIDENCE", "NO_TRADE"), "Requires chain and contract identity; ticker alone is insufficient."),
    DepartmentIOContract("D09", CONTRACT_VERSION, (("legal_entity_identity", "mapping"), ("regulator_evidence", "sequence"), ("fee_and_execution_evidence", "sequence")), (("broker_dossier", "mapping"), ("hard_stop_findings", "sequence")), COMMON_EVIDENCE_FIELDS, ("BLOCKED", "INSUFFICIENT_EVIDENCE", "NO_TRADE"), "Due diligence only; no endorsement and no credential collection."),
    DepartmentIOContract("D10", CONTRACT_VERSION, (("hypothetical_exposures", "sequence"), ("validated_market_data", "mapping")), (("risk_report", "mapping"), ("stress_scenarios", "sequence"), ("no_trade_flags", "sequence")), COMMON_EVIDENCE_FIELDS, ("BLOCKED", "INSUFFICIENT_EVIDENCE", "NO_TRADE", "VETO"), "Independent risk veto; cannot raise limits or authorize live execution."),
    DepartmentIOContract("D11", CONTRACT_VERSION, (("frozen_dataset", "mapping"), ("versioned_strategy", "mapping"), ("cost_model", "mapping")), (("validation_report", "mapping"), ("reproducibility_manifest", "mapping")), COMMON_EVIDENCE_FIELDS, ("BLOCKED", "INSUFFICIENT_EVIDENCE", "NO_TRADE"), "Validation only; holdout data cannot be tuned or selectively reported."),
    DepartmentIOContract("D12", CONTRACT_VERSION, (("action_manifest", "mapping"), ("approval_evidence", "sequence"), ("audit_events", "sequence")), (("governance_findings", "sequence"), ("veto_or_clearance_record", "mapping")), COMMON_EVIDENCE_FIELDS, ("BLOCKED", "VETO", "INSUFFICIENT_EVIDENCE"), "Independent control; no self-approval and no live-order authorization."),
)


def validate_department_io_contracts(
    contracts: tuple[DepartmentIOContract, ...] = CONTRACTS,
    departments: tuple[Department, ...] = DEPARTMENTS,
) -> tuple[str, ...]:
    errors: list[str] = []
    department_map = {department.department_id: department for department in departments}
    contract_ids = [contract.department_id for contract in contracts]
    if len(contract_ids) != len(set(contract_ids)):
        errors.append("duplicate_department_contract")
    if set(contract_ids) != set(department_map):
        errors.append("department_contract_coverage_mismatch")

    for contract in contracts:
        department = department_map.get(contract.department_id)
        if department is None:
            continue
        if contract.version != CONTRACT_VERSION:
            errors.append(f"{contract.department_id}:unsupported_contract_version")
        input_names = tuple(name for name, _ in contract.input_fields)
        output_names = tuple(name for name, _ in contract.output_fields)
        if len(input_names) != len(set(input_names)):
            errors.append(f"{contract.department_id}:duplicate_input_field")
        if len(output_names) != len(set(output_names)):
            errors.append(f"{contract.department_id}:duplicate_output_field")
        if set(input_names) != set(department.inputs):
            errors.append(f"{contract.department_id}:input_contract_registry_mismatch")
        if set(output_names) != set(department.outputs):
            errors.append(f"{contract.department_id}:output_contract_registry_mismatch")
        if any(field_type not in ALLOWED_FIELD_TYPES for _, field_type in contract.input_fields + contract.output_fields):
            errors.append(f"{contract.department_id}:unknown_field_type")
        if not set(COMMON_EVIDENCE_FIELDS).issubset(contract.evidence_envelope):
            errors.append(f"{contract.department_id}:incomplete_evidence_envelope")
        if not contract.failure_dispositions:
            errors.append(f"{contract.department_id}:missing_failure_disposition")
        if not contract.authority_boundary.strip():
            errors.append(f"{contract.department_id}:missing_authority_boundary")
    return tuple(errors)


def get_department_io_contract(department_id: str) -> DepartmentIOContract | None:
    return next((contract for contract in CONTRACTS if contract.department_id == department_id), None)


def validate_evidence_packet_envelope(packet, *, expected_department_id: str) -> tuple[str, ...]:
    """Validate the shared EvidencePacket envelope before MGXCore accepts it.

    Department-specific payloads remain adapter-owned; this gate validates the
    common provenance and governance envelope only.
    """
    from mgx.think_tank import EvidencePacket, Stance

    errors: list[str] = []
    contract = get_department_io_contract(expected_department_id)
    if contract is None:
        return ("unknown_department_contract",)
    if not isinstance(packet, EvidencePacket):
        return ("evidence_packet_type_invalid",)
    if packet.department_id != expected_department_id:
        errors.append("evidence_packet_department_mismatch")
    for field in ("packet_id", "department_id", "specialist_role_id", "dataset_id", "as_of_utc", "quality_status"):
        value = getattr(packet, field)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"evidence_packet_{field}_missing")
    if not isinstance(packet.stance, Stance):
        errors.append("evidence_packet_stance_invalid")
    for field in ("source_ids", "evidence_ids"):
        values = getattr(packet, field)
        if (not isinstance(values, tuple) or not values
                or any(not isinstance(value, str) or not value.strip() for value in values)
                or len(values) != len(set(values))):
            errors.append(f"evidence_packet_{field}_invalid")
    if not isinstance(packet.limitations, tuple) or any(
        not isinstance(value, str) or not value.strip() for value in packet.limitations
    ):
        errors.append("evidence_packet_limitations_invalid")
    if type(packet.hard_risk_flag) is not bool or type(packet.independent_veto) is not bool:
        errors.append("evidence_packet_governance_flags_invalid")
    # Only the D10 risk capability may assert risk flags. D12 remains a
    # separate governance control plane, not a self-asserted packet identity.
    has_risk_flag = packet.independent_veto is True or packet.hard_risk_flag is True
    if has_risk_flag and expected_department_id != "D10":
        errors.append("evidence_packet_governance_flag_unauthorized_department")
    # A failed quality check is preserved only as an explicit D10 veto packet.
    # It remains a blocking finding, never ordinary valid research evidence.
    veto_failure = (
        expected_department_id == "D10"
        and packet.department_id == "D10"
        and packet.specialist_role_id == "T15"
        and packet.quality_status == "FAIL"
        and packet.independent_veto is True
    )
    if packet.quality_status != "PASS" and not veto_failure:
        errors.append("evidence_packet_quality_not_pass")
    try:
        from datetime import datetime
        parsed = datetime.fromisoformat(packet.as_of_utc.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None or parsed.utcoffset().total_seconds() != 0:
            errors.append("evidence_packet_asof_not_utc")
    except (AttributeError, TypeError, ValueError):
        errors.append("evidence_packet_asof_invalid")
    return tuple(errors)
