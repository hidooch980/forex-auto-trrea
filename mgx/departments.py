"""MGX department operating model; architecture contracts, not deployed agents."""
from dataclasses import dataclass
from enum import Enum

class DepartmentStatus(str, Enum):
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    BLOCKED = "BLOCKED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"

@dataclass(frozen=True)
class Department:
    department_id: str
    name: str
    mission: str
    accountable_role: str
    required_roles: tuple[str, ...]
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    dependencies: tuple[str, ...]
    acceptance_gates: tuple[str, ...]
    prohibited_actions: tuple[str, ...]

COMMON = ("department_lead", "domain_researcher", "data_steward", "independent_critic", "audit_reviewer")
DEPARTMENTS = (
Department("D01","Market Structure & Price Action","Trend, swings, OB and supply/demand candidates.","Head of Market Research",COMMON,("point_in_time_ohlcv","instrument_metadata"),("structure_report","zone_candidates"),("D03","D04"),("confirmed_pivots","explicit_as_of","no_lookahead"),("live_orders","unsupported_institutional_order_claims")),
Department("D02","Quantitative Research & Statistics","Hypothesis tests, robustness, dependence and calibration.","Head of Quant Research",COMMON,("versioned_features","frozen_datasets"),("statistical_report","sensitivity_report"),("D03","D12"),("out_of_sample","multiple_testing_control","reproducible_run_id"),("uncalibrated_probability_claims","profit_guarantees")),
Department("D03","Market Data & Quality","Provenance, timestamps, gaps, anomalies and dataset fitness.","Chief Data Steward",COMMON,("provider_dataset","venue_calendar"),("validated_data_envelope","quality_quarantine"),(),("source_and_asof_required","quality_gate_enforced","no_silent_repair"),("fabricated_prices","silent_interpolation","quarantine_bypass")),
Department("D04","Liquidity & Execution Research","Spread, slippage, rejects, latency and total execution cost.","Head of Execution Research",COMMON,("timestamped_quotes_and_fills","fee_schedule"),("execution_cost_report","stratified_comparison"),("D03","D09"),("same_strata","sample_floor","fee_and_clock_provenance"),("unapproved_broker_connection","unsupported_broker_ranking")),
Department("D05","Macro & Fundamental Research","Rates, growth, inflation, policy and cross-asset drivers.","Chief Macro Researcher",COMMON,("dated_primary_sources","macro_series"),("macro_scenarios","event_risk_map"),("D07","D03"),("source_citations","release_timestamp","fact_vs_interpretation"),("rumor_as_fact","news_only_trade_signal")),
Department("D06","Technical Pattern Research","Indicators, Fibonacci, trendlines and pattern hypotheses.","Head of Technical Research",COMMON,("validated_ohlcv","declared_parameters"),("pattern_candidates","indicator_report"),("D01","D03"),("versioned_parameters","point_in_time_features","baseline_comparison"),("standalone_order_instruction","lookahead_features")),
Department("D07","World Intelligence & News","Geopolitical, economic and market-moving event intelligence.","Chief Intelligence Editor",COMMON,("licensed_sources","official_calendars"),("verified_event_briefs","uncertainty_labels"),("D03",),("source_reliability","published_and_event_time","rumor_quarantined"),("fabricated_news","unlicensed_republication")),
Department("D08","Crypto & Digital Asset Research","Token identity, protocol, on-chain and venue risks.","Head of Digital Assets",COMMON,("canonical_asset_registry","protocol_sources","venue_data"),("asset_dossier","protocol_risk_report"),("D03","D07","D12"),("network_and_contract_identity","venue_provenance","concentration_review"),("ticker_only_identity","unverified_contract_claims")),
Department("D09","Broker Due Diligence","Exact legal entity, regulation, client protections and execution evidence.","Head of Broker Risk",COMMON,("legal_entity_identity","regulator_evidence","fee_and_execution_evidence"),("broker_dossier","hard_stop_findings"),("D12",),("primary_regulator_sources","evidence_freshness","independent_review"),("unsupported_endorsement","credential_collection")),
Department("D10","Portfolio & Capital Risk","Exposure, correlation, drawdown, leverage and stress scenarios.","Chief Risk Officer",COMMON,("hypothetical_exposures","validated_market_data"),("risk_report","stress_scenarios","no_trade_flags"),("D02","D03","D04"),("aggregate_exposure","stress_tested","independent_veto"),("risk_limit_override","autonomous_live_execution")),
Department("D11","Strategy Validation & Research Lab","Point-in-time replay, walk-forward, costs and frozen holdout tests.","Head of Strategy Validation",COMMON,("frozen_dataset","versioned_strategy","cost_model"),("validation_report","reproducibility_manifest"),("D02","D03","D04","D10"),("no_lookahead","untouched_holdout","cost_complete","baseline_and_sensitivity"),("holdout_tuning","selective_result_reporting")),
Department("D12","Security, Governance & Independent Audit","Approvals, access boundaries, audit trail and stop authority.","Independent Audit Director",("department_lead","security_reviewer","independent_critic","audit_reviewer"),("action_manifest","approval_evidence","audit_events"),("governance_findings","veto_or_clearance_record"),(),("trusted_approval_verifier","append_only_evidence","bypass_tests","veto_independence"),("self_approval","unapproved_sensitive_action","live_order_authorization")),
)

def validate_department_registry(departments=DEPARTMENTS):
    errors = []
    ids = [d.department_id for d in departments]
    if len(ids) != len(set(ids)): errors.append("duplicate_department_id")
    known = set(ids)
    graph = {d.department_id: tuple(dep for dep in d.dependencies if dep in known) for d in departments}
    for d in departments:
        if not d.name.strip() or not d.mission.strip() or not d.accountable_role.strip(): errors.append(f"{d.department_id}:missing_identity_or_mission")
        if len(d.required_roles) < 4: errors.append(f"{d.department_id}:insufficient_separation_of_duties")
        if len(d.required_roles) != len(set(d.required_roles)): errors.append(f"{d.department_id}:duplicate_role")
        if not d.inputs or not d.outputs or not d.acceptance_gates: errors.append(f"{d.department_id}:incomplete_contract")
        for dep in d.dependencies:
            if dep not in known: errors.append(f"{d.department_id}:unknown_dependency:{dep}")
            if dep == d.department_id: errors.append(f"{d.department_id}:self_dependency")

    # Three-colour DFS catches indirect cycles before routing/readiness is evaluated.
    visiting = set()
    visited = set()
    cycles = set()
    def visit(node, trail):
        if node in visiting:
            start = trail.index(node) if node in trail else 0
            cycles.add(tuple(sorted(trail[start:])))
            return
        if node in visited:
            return
        visiting.add(node)
        for dependency in graph.get(node, ()):
            visit(dependency, (*trail, node))
        visiting.remove(node)
        visited.add(node)
    for node in sorted(graph):
        visit(node, ())
    for cycle in sorted(cycles):
        errors.append("dependency_cycle:" + "->".join(cycle))
    return tuple(errors)

def department_readiness(department_id, *, dependencies_clear, evidence_complete, gates_passed):
    if department_id not in {d.department_id for d in DEPARTMENTS}: return DepartmentStatus.BLOCKED
    if not dependencies_clear or not gates_passed: return DepartmentStatus.BLOCKED
    if not evidence_complete: return DepartmentStatus.INSUFFICIENT_EVIDENCE
    return DepartmentStatus.READY_FOR_REVIEW
