"""Canonical MGX organizational architecture.

Registry-only contracts. Divisions, offices and roles are blueprints, not deployed
staff, autonomous agents, licensed financial entities, or execution services.
"""
from dataclasses import dataclass
from enum import Enum
from typing import Iterable


class DivisionId(str, Enum):
    ELITE_TRADERS = "ELITE_TRADERS"
    THINK_TANK = "THINK_TANK"
    WORLD_INTELLIGENCE = "WORLD_INTELLIGENCE"
    CAPITAL_COMMAND = "CAPITAL_COMMAND"


@dataclass(frozen=True)
class Division:
    division_id: DivisionId
    name: str
    mandate: str
    department_ids: tuple[str, ...]
    operating_units: tuple[str, ...]
    deliverables: tuple[str, ...]
    prohibited_actions: tuple[str, ...]


DIVISIONS = (
    Division(DivisionId.ELITE_TRADERS, "MGX Elite Traders",
        "Asset-level market research, strategy hypotheses and technical/quantitative analysis.",
        ("D01", "D02", "D06", "D08", "D11"),
        ("Forex Research", "Digital Asset Research", "Market Structure Lab",
         "Quant Research", "Technical Pattern Lab", "Strategy Validation Lab"),
        ("Asset research dossiers", "Point-in-time technical reports",
         "Statistical robustness reports", "Out-of-sample validation reports"),
        ("live_order_execution", "broker_credential_access", "risk_limit_changes")),
    Division(DivisionId.THINK_TANK, "MGX Think Tank",
        "Independent idea development, multi-discipline debate, red-team challenge and synthesis.",
        (),
        ("Strategic Foresight Council", "Four-Sided Debate Chamber",
         "Research Methods Council", "Adversarial Review Office",
         "Synthesis & Decision Quality Office", "Asset Council Design Office"),
        ("Bull/bear/critic/judge dossiers", "Research challenge reports",
         "Alternative hypotheses", "Uncertainty and evidence-gap registers"),
        ("override_independent_veto", "self_approval", "live_order_execution")),
    Division(DivisionId.WORLD_INTELLIGENCE, "MGX World Intelligence",
        "Market data, macroeconomics, geopolitical/news verification and broker due diligence.",
        ("D03", "D05", "D07", "D09"),
        ("Market Data Intelligence", "Macro Intelligence", "World Newsroom",
         "Broker & Regulatory Intelligence", "Source Verification Desk"),
        ("Validated data envelopes", "Sourced macro/event briefs",
         "Broker legal-entity dossiers", "Source reliability assessments"),
        ("fabricated_data_or_news", "unverified_broker_endorsement",
         "broker_credential_collection", "live_order_execution")),
    Division(DivisionId.CAPITAL_COMMAND, "MGX Capital Command",
        "Portfolio-level capital preservation, liquidity/cost research and hypothetical exposure control.",
        ("D04", "D10"),
        ("Portfolio Risk Command", "Liquidity & Execution Research",
         "Stress & Scenario Lab", "Capital Allocation Research",
         "Drawdown & Concentration Monitor"),
        ("Portfolio risk reports", "Stress scenarios", "Execution-cost reports",
         "No-trade and escalation recommendations"),
        ("autonomous_risk_limit_changes", "live_order_execution",
         "custody_or_withdrawal_permissions")),
)

INDEPENDENT_OVERSIGHT = {
    "office_id": "MGX_INDEPENDENT_RISK_AUDIT",
    "name": "Independent Risk & Audit Office",
    "department_ids": ("D12",),
    "reports_to": "OWNER_DIRECT",
    "veto_scope": ("research_dossier", "council_activation", "sensitive_workflow",
                   "release_gate", "risk_policy_bypass"),
    "may_be_overridden_by": (),
    "prohibited": ("live_order_execution", "broker_fund_custody",
                   "self_approval", "veto_override_by_coordinator"),
}

COMMAND_ROLES = (
    ("OWNER", "Final human authority and sensitive-action approver"),
    ("ARIAN_PRIME", "Central coordinator; routes work and consolidates status"),
    ("INDEPENDENT_RISK_AUDIT", "Independent veto, audit and stop authority"),
    ("DIVISION_LEAD", "Accountable for one division's charter and delivery"),
    ("DEPARTMENT_LEAD", "Accountable for one specialist department"),
    ("COUNCIL_CHAIR", "Coordinates one research council"),
    ("DOMAIN_RESEARCHER", "Produces domain analysis and evidence"),
    ("DATA_STEWARD", "Owns data lineage and quality contract"),
    ("INDEPENDENT_CRITIC", "Challenges assumptions and counter-evidence"),
    ("AUDIT_REVIEWER", "Reviews evidence, controls and reproducibility"),
)

SHARED_SERVICES = (
    ("S01", "Asset & Instrument Registry", "Canonical asset, venue and contract identity"),
    ("S02", "Data Quality & Provenance", "Point-in-time data validation, lineage and quarantine"),
    ("S03", "News, Source & Macro Calendar", "Verified events, release clocks and correction tracking"),
    ("S04", "Cross-Asset Intelligence", "Correlation, regime and contagion context"),
    ("S05", "Quant & Forecast Evaluation", "Statistics, calibration and uncertainty"),
    ("S06", "Strategy Validation Lab", "Replay, walk-forward, costs and frozen holdout"),
    ("S07", "Portfolio Risk & Stress", "Aggregated exposure, drawdown and stress controls"),
    ("S08", "Broker Intelligence", "Legal-entity diligence and evidence-based execution research"),
    ("S09", "Evidence Vault & Decision Ledger", "Append-only research lineage and review history"),
    ("S10", "Identity, Security & Policy", "Least privilege, authenticated identity and fail-closed gates"),
)

MARKET_HALL_IDS = ("H01", "H02", "H03", "H04", "H05", "H06")
ASSET_COUNCIL_SEATS = (
    "chair", "fundamental", "technical", "quant", "news",
    "liquidity", "independent_critic",
)
DEBATE_SEATS = ("bull", "bear", "adversarial_critic", "independent_judge")
THOUGHT_ROLE_COUNT = 16
FINANCIAL_ADVISER_ROLE_COUNT = 16
TRUSTED_ASSISTANT_BLUEPRINT_COUNT = 16

GLOBAL_PROHIBITIONS = (
    "no_fabricated_market_news_broker_or_performance_data",
    "no_unapproved_paid_services_or_external_publication",
    "no_broker_credentials_or_withdrawal_permissions",
    "no_live_orders_or_execution_authority",
    "no_agent_may_override_independent_veto",
    "no_role_is_a_deployed_agent_without_identity_runtime_and_audit",
)


def validate_organization(divisions: Iterable[Division] = DIVISIONS,
                          department_ids: Iterable[str] = tuple(f"D{i:02d}" for i in range(1, 13)),
                          hall_ids: Iterable[str] = MARKET_HALL_IDS) -> tuple[str, ...]:
    rows = tuple(divisions)
    errors = []
    ids = [d.division_id for d in rows]
    if len(ids) != len(set(ids)):
        errors.append("duplicate_division_id")
    if set(ids) != set(DivisionId):
        errors.append("four_core_divisions_required")
    known_departments = set(department_ids)
    assigned = [item for division in rows for item in division.department_ids]
    if len(assigned) != len(set(assigned)):
        errors.append("department_has_multiple_primary_owners")
    if set(assigned) | set(INDEPENDENT_OVERSIGHT["department_ids"]) != known_departments:
        errors.append("department_ownership_incomplete_or_unknown")
    if set(assigned) & set(INDEPENDENT_OVERSIGHT["department_ids"]):
        errors.append("independent_oversight_department_cannot_be_subordinate")
    for division in rows:
        if not division.mandate or not division.operating_units or not division.deliverables:
            errors.append(f"{division.division_id.value}:incomplete_charter")
        if not division.prohibited_actions:
            errors.append(f"{division.division_id.value}:missing_prohibitions")
        if not set(division.department_ids).issubset(known_departments):
            errors.append(f"{division.division_id.value}:unknown_department")
    if len(SHARED_SERVICES) != 10 or len({x[0] for x in SHARED_SERVICES}) != 10:
        errors.append("shared_service_registry_invalid")
    supplied_halls = set(hall_ids)
    if len(MARKET_HALL_IDS) != 6 or len(set(MARKET_HALL_IDS)) != 6:
        errors.append("six_market_halls_required")
    if supplied_halls != set(MARKET_HALL_IDS):
        errors.append("market_hall_registry_mismatch")
    if len(ASSET_COUNCIL_SEATS) != 7 or len(set(ASSET_COUNCIL_SEATS)) != 7:
        errors.append("seven_distinct_asset_council_functions_required")
    if len(DEBATE_SEATS) != 4 or len(set(DEBATE_SEATS)) != 4:
        errors.append("four_distinct_debate_seats_required")
    if not INDEPENDENT_OVERSIGHT["reports_to"] == "OWNER_DIRECT":
        errors.append("independent_oversight_reporting_line_invalid")
    if INDEPENDENT_OVERSIGHT["may_be_overridden_by"]:
        errors.append("independent_veto_must_not_be_overridable")
    return tuple(sorted(set(errors)))
