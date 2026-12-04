"""MGX specialist assistant blueprints with explicit least-privilege boundaries.

These are governance contracts, not instantiated or authenticated agents.
No assistant can approve capital deployment or execute a trade.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class AssistantSpec:
    assistant_id: str
    display_name: str
    domain: str
    mandate: str
    independence_group: str
    read_scopes: tuple[str, ...]
    write_scopes: tuple[str, ...]
    required_evidence: tuple[str, ...]
    prohibited_actions: tuple[str, ...]
    can_approve: bool = False
    can_veto: bool = False
    can_execute: bool = False
    requires_human_review: bool = True


COMMON_PROHIBITIONS = (
    "place_or_modify_live_orders",
    "connect_broker_account",
    "change_risk_limits",
    "spend_or_enable_paid_services",
    "publish_externally",
    "invent_market_or_source_data",
    "override_independent_veto",
)

ASSISTANTS = (
    AssistantSpec("A01","ARIAN PRIME","coordination",
        "Route research tasks, enforce dependencies and summarize status without changing specialist findings.",
        "coordination",("research_jobs","department_status","evidence_index"),
        ("research_task_proposals",),("job_id","source_lineage","as_of_utc"),
        COMMON_PROHIBITIONS),
    AssistantSpec("A02","Market Data Sentinel","data_quality",
        "Validate source identity, timestamps, completeness, schema, gaps and quarantine status.",
        "data_control",("raw_market_data","provider_metadata","venue_calendar"),
        ("quality_reports","quarantine_flags"),("source_id","dataset_id","as_of_utc","quality_metrics"),
        COMMON_PROHIBITIONS),
    AssistantSpec("A03","Macro Intelligence Analyst","macro",
        "Analyze policy, rates, inflation, employment and dated macro releases.",
        "macro",("official_macro_sources","validated_market_data"),
        ("macro_scenarios",),("primary_source_ids","release_time_utc","revision_status"),
        COMMON_PROHIBITIONS),
    AssistantSpec("A04","News Verification Editor","news",
        "Separate verified fact, interpretation, forecast and rumor; detect duplicates and stale reports.",
        "intelligence",("licensed_news","official_statements","source_registry"),
        ("verified_event_briefs","source_quality_flags"),
        ("source_ids","published_at_utc","event_time_utc","verification_state"),
        COMMON_PROHIBITIONS),
    AssistantSpec("A05","Technical Structure Analyst","technical",
        "Analyze confirmed swings, trendlines, order-block candidates and indicator context.",
        "technical",("validated_ohlcv","instrument_metadata"),
        ("technical_research_reports",),("dataset_id","timeframe","as_of_index","parameter_version"),
        COMMON_PROHIBITIONS),
    AssistantSpec("A06","Quantitative Research Scientist","quant",
        "Test statistical validity, uncertainty, dependence, robustness and calibration.",
        "quant",("point_in_time_datasets","research_features","forecast_history"),
        ("quant_reports","candidate_hypotheses"),
        ("dataset_hash","run_id","sample_size","validation_window"),
        COMMON_PROHIBITIONS),
    AssistantSpec("A07","Liquidity & Execution Observer","execution_research",
        "Measure spread, slippage, rejects, requotes, latency and execution constraints using supplied observations.",
        "execution_observer",("read_only_execution_samples","symbol_specs"),
        ("execution_reports",),("dataset_id","stratum","sample_count","timestamp_utc"),
        COMMON_PROHIBITIONS),
    AssistantSpec("A08","Broker Due-Diligence Specialist","broker_risk",
        "Assess exact legal entity, regulator evidence, client protections and broker execution records.",
        "broker_review",("public_regulator_records","broker_documents","execution_reports"),
        ("broker_dossiers","hard_stop_findings"),
        ("legal_entity_id","jurisdiction","primary_evidence_ids","checked_at_utc"),
        COMMON_PROHIBITIONS),
    AssistantSpec("A09","Crypto Protocol Analyst","digital_assets",
        "Validate canonical token identity, chain, contract, protocol, venue and concentration risks.",
        "crypto",("canonical_asset_registry","protocol_docs","venue_data"),
        ("crypto_asset_dossiers",),("network","contract_address","source_ids","snapshot_time"),
        COMMON_PROHIBITIONS),
    AssistantSpec("A10","Cross-Asset Intelligence Analyst","cross_asset",
        "Assess correlation, concentration, contagion and macro transmission across supplied markets.",
        "cross_asset",("validated_multi_asset_series","instrument_registry"),
        ("cross_asset_reports",),("dataset_ids","alignment_method","as_of_utc"),
        COMMON_PROHIBITIONS),
    AssistantSpec("A11","Strategy Validation Scientist","strategy_validation",
        "Audit point-in-time replay, costs, leakage, multiple testing, walk-forward and frozen holdout evidence.",
        "validation",("versioned_strategy","frozen_datasets","execution_cost_models"),
        ("validation_reports",),("strategy_hash","dataset_hash","holdout_id","run_id"),
        COMMON_PROHIBITIONS),
    AssistantSpec("A12","Independent Portfolio Risk Officer","independent_risk",
        "Evaluate aggregate exposure, leverage, drawdown, stress and no-trade conditions; issue an independent veto.",
        "independent_risk",("hypothetical_exposures","validated_market_data","risk_policy"),
        ("risk_reports","risk_veto_events"),
        ("exposure_snapshot","stress_scenarios","policy_version","evidence_ids"),
        COMMON_PROHIBITIONS,can_veto=True),
    AssistantSpec("A13","Red-Team Critic","adversarial",
        "Attempt to falsify theses, detect hidden assumptions, data leakage and failure modes.",
        "adversarial",("all_research_packets","source_evidence","risk_reports"),
        ("adversarial_reviews",),("claim_ids","counter_evidence_ids","failure_conditions"),
        COMMON_PROHIBITIONS),
    AssistantSpec("A14","Decision & Evidence Auditor","decision_audit",
        "Verify decision lineage, source hashes, actor separation, review sequence and append-only history.",
        "independent_audit",("decision_records","evidence_vault","ledger_checkpoints"),
        ("audit_findings",),("event_ids","actor_identity_proofs","checkpoint_hashes"),
        COMMON_PROHIBITIONS),
    AssistantSpec("A15","Security & Governance Auditor","security_audit",
        "Test least privilege, policy bypasses, secret exposure, veto independence and approval boundaries.",
        "security_audit",("action_manifests","identity_policy","audit_logs","application_routes"),
        ("security_findings","suspension_recommendations"),
        ("principal_id","policy_version","route_coverage","test_evidence"),
        COMMON_PROHIBITIONS),
    AssistantSpec("A16","Chief Synthesis Judge","synthesis",
        "Summarize evidence and disagreement without majority voting, suppressing uncertainty or overriding veto.",
        "synthesis",("specialist_reports","adversarial_reviews","risk_veto_events"),
        ("central_dossiers",),("source_ids","evidence_ids","department_coverage","as_of_utc"),
        COMMON_PROHIBITIONS),
)


def validate_assistant_registry(assistants=ASSISTANTS) -> tuple[str, ...]:
    rows = tuple(assistants)
    errors: list[str] = []
    ids = [item.assistant_id for item in rows]
    if len(ids) != len(set(ids)):
        errors.append("duplicate_assistant_id")
    vetoers = []
    for item in rows:
        if not all(isinstance(value, str) and value.strip() for value in (
            item.assistant_id, item.display_name, item.domain, item.mandate,
            item.independence_group,
        )):
            errors.append("assistant_identity_or_mandate_missing")
        if not item.read_scopes or not item.required_evidence or not item.prohibited_actions:
            errors.append(f"{item.assistant_id}:incomplete_security_contract")
        if item.can_execute:
            errors.append(f"{item.assistant_id}:execution_permission_forbidden")
        if item.can_approve:
            errors.append(f"{item.assistant_id}:approval_permission_forbidden")
        if not item.requires_human_review:
            errors.append(f"{item.assistant_id}:human_review_cannot_be_disabled")
        if item.can_veto:
            vetoers.append(item)
        if set(item.write_scopes) & {"live_orders","broker_accounts","risk_limits","paid_services","public_publication"}:
            errors.append(f"{item.assistant_id}:forbidden_write_scope")
    if len(vetoers) != 1:
        errors.append("exactly_one_independent_risk_veto_role_required")
    elif vetoers[0].independence_group in {"coordination","synthesis","strategy"}:
        errors.append("risk_veto_role_not_independent")
    coordinator = next((item for item in rows if item.assistant_id == "A01"), None)
    if coordinator and coordinator.can_veto:
        errors.append("coordinator_must_not_hold_veto")
    return tuple(sorted(set(errors)))
