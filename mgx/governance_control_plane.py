"""MGX governance and financial-intelligence control plane (registry only).

Defines accountability, separation of duties and fail-closed routing. It does not
provision identities, deploy agents, connect data providers, or execute actions.
Sensitive approvals remain blocked until a trusted adapter is integrated.
"""
from dataclasses import dataclass
from enum import Enum
from typing import Iterable

from mgx.departments import DEPARTMENTS
from mgx.organization import COMMAND_ROLES, SHARED_SERVICES
from mgx.financial_market_ecosystem import CONTROL_CAPABILITIES


class GovernanceRole(str, Enum):
    OWNER = "OWNER"
    ARIAN_PRIME = "ARIAN_PRIME"
    DIVISION_LEAD = "DIVISION_LEAD"
    DEPARTMENT_LEAD = "DEPARTMENT_LEAD"
    RESEARCHER = "RESEARCHER"
    AI_ASSISTANT = "AI_ASSISTANT"
    INDEPENDENT_REVIEWER = "INDEPENDENT_REVIEWER"
    RISK_AUDIT = "RISK_AUDIT"
    AUDITOR = "AUDITOR"
    OPERATOR = "OPERATOR"


class GovernanceAction(str, Enum):
    READ_RESEARCH = "READ_RESEARCH"
    SUBMIT_EVIDENCE = "SUBMIT_EVIDENCE"
    PROPOSE_RESEARCH = "PROPOSE_RESEARCH"
    COORDINATE_WORK = "COORDINATE_WORK"
    REVIEW_RESEARCH = "REVIEW_RESEARCH"
    VETO_OR_SUSPEND = "VETO_OR_SUSPEND"
    EXPORT_AUDIT = "EXPORT_AUDIT"
    APPROVE_SENSITIVE = "APPROVE_SENSITIVE"
    CHANGE_RISK_LIMITS = "CHANGE_RISK_LIMITS"
    CONNECT_ACCOUNT = "CONNECT_ACCOUNT"
    ENABLE_PAID_SERVICE = "ENABLE_PAID_SERVICE"
    PUBLIC_PUBLISH = "PUBLIC_PUBLISH"
    MOVE_FUNDS = "MOVE_FUNDS"
    LIVE_ORDER = "LIVE_ORDER"


class WorkflowStatus(str, Enum):
    BLOCKED = "BLOCKED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    VETOED = "VETOED"
    READY_FOR_HUMAN_REVIEW = "READY_FOR_HUMAN_REVIEW"


@dataclass(frozen=True)
class Capability:
    capability_id: str
    name: str
    accountable_owner: str
    mapped_domains: tuple[str, ...]
    outputs: tuple[str, ...]
    prohibited: tuple[str, ...]


CAPABILITIES = (
    Capability("G01", "Global Risk Intelligence", "PORTFOLIO_RISK", ("C02", "C04", "C20"), ("aggregate_exposure", "risk_alerts", "stress_report"), ("autonomous_risk_limit_change", "live_order_execution")),
    Capability("G02", "World Financial Intelligence", "WORLD_INTELLIGENCE", ("C14", "C15", "C17"), ("sourced_event_brief", "macro_impact_map"), ("unverified_fact_claim", "fabricated_news")),
    Capability("G03", "Financial Forensics", "INDEPENDENT_RISK_AUDIT", ("C06", "C16", "C20"), ("anomaly_case", "evidence_preservation"), ("unsupported_accusation", "self_investigation_approval")),
    Capability("G04", "Liquidity Intelligence", "LIQUIDITY_EXECUTION", ("C02", "C04", "C17"), ("liquidity_profile", "execution_cost_report"), ("fabricated_execution_metrics", "broker_order_execution")),
    Capability("G05", "Asset Lifecycle", "ASSET_REGISTRY", ("C01", "C08", "C14"), ("instrument_lifecycle_record", "quarantine_notice"), ("unverified_asset_activation", "silent_delisting")),
    Capability("G06", "Research Library", "EVIDENCE_LEDGER", ("C11", "C12", "C20"), ("versioned_research_record", "reproducibility_manifest"), ("unlicensed_data_redistribution", "evidence_overwrite")),
    Capability("G07", "Scenario War Room", "STRATEGY_VALIDATION", ("C04", "C10", "C19"), ("scenario_matrix", "recovery_playbook"), ("synthetic_data_as_live_fact", "automatic_live_action")),
    Capability("G08", "Strategy Competition", "QUANT_RESEARCH", ("C12", "C20"), ("cost_aware_comparison", "holdout_report"), ("auto_promotion_to_live", "ranking_without_minimum_samples")),
    Capability("G09", "Executive Intelligence", "ARIAN_PRIME_COORDINATION", ("C09", "C10", "C20"), ("management_brief", "blocked_work_register"), ("override_independent_veto", "self_approval")),
    Capability("G10", "Recovery Command", "OPERATIONAL_RESILIENCE", ("C09", "C10", "C18", "C19"), ("restore_evidence", "incident_review"), ("unverified_restore_claim", "destructive_recovery_without_backup")),
    Capability("G11", "Model Risk Office", "MODEL_VALIDATION", ("C12", "C20"), ("model_validation_opinion", "drift_report"), ("self_validation", "unreviewed_model_promotion")),
    Capability("G12", "Data Provenance Office", "DATA_QUALITY", ("C11", "C17", "C20"), ("source_lineage", "entitlement_status"), ("unlicensed_data_use", "silent_data_repair")),
    Capability("G13", "Counterparty Intelligence", "BROKER_INTELLIGENCE", ("C01", "C02", "C09"), ("counterparty_dossier", "concentration_map"), ("unsupported_endorsement", "credential_collection")),
    Capability("G14", "Portfolio Command", "PORTFOLIO_RISK", ("C02", "C04", "C13", "C20"), ("portfolio_risk_snapshot", "capital_scenario"), ("autonomous_capital_transfer", "autonomous_risk_limit_change")),
)


@dataclass(frozen=True)
class WorkflowAssignment:
    workflow_id: str
    proposer_id: str
    reviewer_id: str
    approver_id: str
    executor_id: str
    risk_veto_id: str


@dataclass(frozen=True)
class Authorization:
    allowed: bool
    reason: str


@dataclass(frozen=True)
class WorkflowAssessment:
    status: WorkflowStatus
    reason: str


ROLE_ACTIONS = {
    GovernanceRole.OWNER: {GovernanceAction.READ_RESEARCH, GovernanceAction.EXPORT_AUDIT},
    GovernanceRole.ARIAN_PRIME: {GovernanceAction.READ_RESEARCH, GovernanceAction.COORDINATE_WORK},
    GovernanceRole.DIVISION_LEAD: {GovernanceAction.READ_RESEARCH, GovernanceAction.SUBMIT_EVIDENCE, GovernanceAction.PROPOSE_RESEARCH, GovernanceAction.COORDINATE_WORK},
    GovernanceRole.DEPARTMENT_LEAD: {GovernanceAction.READ_RESEARCH, GovernanceAction.SUBMIT_EVIDENCE, GovernanceAction.PROPOSE_RESEARCH},
    GovernanceRole.RESEARCHER: {GovernanceAction.READ_RESEARCH, GovernanceAction.SUBMIT_EVIDENCE, GovernanceAction.PROPOSE_RESEARCH},
    GovernanceRole.AI_ASSISTANT: {GovernanceAction.READ_RESEARCH, GovernanceAction.SUBMIT_EVIDENCE, GovernanceAction.PROPOSE_RESEARCH},
    GovernanceRole.INDEPENDENT_REVIEWER: {GovernanceAction.READ_RESEARCH, GovernanceAction.REVIEW_RESEARCH},
    GovernanceRole.RISK_AUDIT: {GovernanceAction.READ_RESEARCH, GovernanceAction.REVIEW_RESEARCH, GovernanceAction.VETO_OR_SUSPEND, GovernanceAction.EXPORT_AUDIT},
    GovernanceRole.AUDITOR: {GovernanceAction.READ_RESEARCH, GovernanceAction.REVIEW_RESEARCH, GovernanceAction.EXPORT_AUDIT},
    GovernanceRole.OPERATOR: {GovernanceAction.READ_RESEARCH, GovernanceAction.SUBMIT_EVIDENCE},
}
ALWAYS_DENIED = {
    GovernanceAction.APPROVE_SENSITIVE, GovernanceAction.CHANGE_RISK_LIMITS,
    GovernanceAction.CONNECT_ACCOUNT, GovernanceAction.ENABLE_PAID_SERVICE,
    GovernanceAction.PUBLIC_PUBLISH, GovernanceAction.MOVE_FUNDS,
    GovernanceAction.LIVE_ORDER,
}


def authorize_action(role: GovernanceRole, action: GovernanceAction) -> Authorization:
    """Fail closed; caller-supplied role is not authenticated identity."""
    if not isinstance(role, GovernanceRole) or not isinstance(action, GovernanceAction):
        return Authorization(False, "unknown_role_or_action")
    if action == GovernanceAction.LIVE_ORDER:
        return Authorization(False, "live_orders_disabled")
    if action in ALWAYS_DENIED:
        return Authorization(False, "trusted_identity_and_scoped_approval_adapter_missing")
    if action not in ROLE_ACTIONS[role]:
        return Authorization(False, "role_lacks_capability")
    return Authorization(True, "research_scope_only")


def assess_workflow(*, evidence_complete: bool, data_quality_pass: bool,
                    independent_review_complete: bool, risk_veto: bool = False,
                    unresolved_conflict: bool = False) -> WorkflowAssessment:
    """Return readiness for human review only; never approval or execution."""
    if risk_veto:
        return WorkflowAssessment(WorkflowStatus.VETOED, "independent_risk_or_audit_veto")
    if not evidence_complete or not data_quality_pass:
        return WorkflowAssessment(WorkflowStatus.INSUFFICIENT_EVIDENCE, "evidence_or_data_quality_gate_not_passed")
    if unresolved_conflict:
        return WorkflowAssessment(WorkflowStatus.BLOCKED, "unresolved_material_conflict")
    if not independent_review_complete:
        return WorkflowAssessment(WorkflowStatus.BLOCKED, "independent_review_required")
    return WorkflowAssessment(WorkflowStatus.READY_FOR_HUMAN_REVIEW, "human_review_only_no_execution_authority")


def validate_assignment(assignment: WorkflowAssignment) -> tuple[str, ...]:
    errors = []
    if not assignment.workflow_id or not all((assignment.proposer_id, assignment.reviewer_id, assignment.approver_id, assignment.executor_id, assignment.risk_veto_id)):
        errors.append("workflow_identity_missing")
    actors = (assignment.proposer_id, assignment.reviewer_id, assignment.approver_id, assignment.executor_id)
    if len(set(actors)) != len(actors):
        errors.append("proposer_reviewer_approver_executor_must_be_distinct")
    if assignment.risk_veto_id in actors:
        errors.append("risk_veto_identity_must_be_independent")
    return tuple(sorted(errors))


def validate_control_plane(capabilities: Iterable[Capability] = CAPABILITIES) -> tuple[str, ...]:
    rows = tuple(capabilities)
    errors = []
    ids = [row.capability_id for row in rows]
    names = [row.name for row in rows]
    if len(rows) != 14 or len(set(ids)) != len(ids):
        errors.append("fourteen_unique_capabilities_required")
    if len(set(names)) != len(names):
        errors.append("duplicate_capability_name")
    for row in rows:
        if not row.accountable_owner or not row.mapped_domains or not row.outputs or not row.prohibited:
            errors.append(f"{row.capability_id}:incomplete_capability_contract")
        if not all(domain.startswith("C") for domain in row.mapped_domains):
            errors.append(f"{row.capability_id}:invalid_control_domain_mapping")
    if GovernanceAction.LIVE_ORDER not in ALWAYS_DENIED:
        errors.append("live_order_must_remain_denied")
    if GovernanceAction.APPROVE_SENSITIVE not in ALWAYS_DENIED:
        errors.append("sensitive_approval_must_remain_fail_closed")
    if GovernanceAction.VETO_OR_SUSPEND not in ROLE_ACTIONS[GovernanceRole.RISK_AUDIT]:
        errors.append("independent_risk_veto_capability_missing")
    if GovernanceAction.VETO_OR_SUSPEND in ROLE_ACTIONS[GovernanceRole.ARIAN_PRIME]:
        errors.append("coordinator_must_not_hold_veto")
    if any(action in ROLE_ACTIONS[GovernanceRole.AI_ASSISTANT] for action in
           (GovernanceAction.REVIEW_RESEARCH, GovernanceAction.VETO_OR_SUSPEND,
            GovernanceAction.APPROVE_SENSITIVE, GovernanceAction.LIVE_ORDER)):
        errors.append("ai_assistant_has_forbidden_authority")
    return tuple(sorted(set(errors)))


# Explicit ownership bridge to the already-existing canonical registries.
ACCOUNTABLE_OWNER_MAP = {
    "PORTFOLIO_RISK": ("D10", "S07"),
    "WORLD_INTELLIGENCE": ("D07", "S03"),
    "INDEPENDENT_RISK_AUDIT": ("D12",),
    "LIQUIDITY_EXECUTION": ("D04",),
    "ASSET_REGISTRY": ("S01",),
    "EVIDENCE_LEDGER": ("S09",),
    "STRATEGY_VALIDATION": ("D11", "S06"),
    "QUANT_RESEARCH": ("D02", "S05"),
    "ARIAN_PRIME_COORDINATION": ("ARIAN_PRIME",),
    "OPERATIONAL_RESILIENCE": ("S10",),
    "MODEL_VALIDATION": ("S05", "S10"),
    "DATA_QUALITY": ("D03", "S02"),
    "BROKER_INTELLIGENCE": ("D09", "S08"),
}


def validate_governance_integration() -> tuple[str, ...]:
    """Cross-check capability ownership and control IDs against canonical registries."""
    errors = list(validate_control_plane())
    department_ids = {row.department_id for row in DEPARTMENTS}
    service_ids = {row[0] for row in SHARED_SERVICES}
    command_role_ids = {row[0] for row in COMMAND_ROLES}
    control_ids = {row[0] for row in CONTROL_CAPABILITIES}
    if set(ACCOUNTABLE_OWNER_MAP) != {row.accountable_owner for row in CAPABILITIES}:
        errors.append("accountable_owner_map_incomplete_or_unused")
    for capability in CAPABILITIES:
        mapped = ACCOUNTABLE_OWNER_MAP.get(capability.accountable_owner, ())
        if not mapped:
            errors.append(f"{capability.capability_id}:accountable_owner_unmapped")
        for owner_id in mapped:
            if owner_id not in department_ids | service_ids | command_role_ids:
                errors.append(f"{capability.capability_id}:unknown_canonical_owner:{owner_id}")
        unknown_controls = set(capability.mapped_domains) - control_ids
        if unknown_controls:
            errors.append(f"{capability.capability_id}:unknown_control_domains:{','.join(sorted(unknown_controls))}")
    if ACCOUNTABLE_OWNER_MAP["INDEPENDENT_RISK_AUDIT"] != ("D12",):
        errors.append("independent_audit_must_map_only_to_d12")
    if "D12" in {owner for key, owners in ACCOUNTABLE_OWNER_MAP.items()
                  if key != "INDEPENDENT_RISK_AUDIT" for owner in owners}:
        errors.append("d12_must_not_be_subordinate_or_shared")
    return tuple(sorted(set(errors)))
