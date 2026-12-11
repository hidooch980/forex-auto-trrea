"""Canonical MGX financial-intelligence integration registry and fail-closed gate.

This is an architecture contract, not a live trading orchestrator. It routes
research evidence and enforces minimum review prerequisites; it never grants
execution permission, changes limits, or treats missing data as a pass.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from datetime import datetime, timezone
import re
from typing import Iterable

from mgx.independent_risk_gate import IndependentReviewRequest, SignatureVerifier, assess_independent_gate


class ImplementationState(str, Enum):
    IMPLEMENTED = "IMPLEMENTED"
    PARTIAL = "PARTIAL"
    POLICY_ONLY = "POLICY_ONLY"
    NOT_IMPLEMENTED = "NOT_IMPLEMENTED"


class ResearchDisposition(str, Enum):
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    BLOCKED_BY_RISK = "BLOCKED_BY_RISK"
    BLOCKED_BY_PROP_RULES = "BLOCKED_BY_PROP_RULES"
    CONFLICTED_NO_TRADE = "CONFLICTED_NO_TRADE"
    REJECT = "REJECT"
    WAIT = "WAIT"
    READY_FOR_HUMAN_REVIEW = "READY_FOR_HUMAN_REVIEW"


@dataclass(frozen=True)
class EngineContract:
    engine_id: str
    name: str
    canonical_owner: str
    implementation_state: ImplementationState
    existing_modules: tuple[str, ...]
    required_inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    hard_stops: tuple[str, ...]
    duplicate_policy: str


ENGINE_CONTRACTS = (
    EngineContract("FIC", "MGX Financial Intelligence Core", "OMNIBRAIN",
        ImplementationState.PARTIAL, ("mgx/omnibrain.py", "mgx/omnibrain_runtime.py", "mgx/phase3_runtime.py", "mgx/economic_calendar.py", "mgx/economic_forecast.py", "modules/news_ai"),
        ("canonical_instrument", "as_of_utc", "source_ids", "dataset_hash", "quality_status", "economic_event_calendar", "release_timestamp_utc", "actual_forecast_previous", "forecast_provider", "forecast_kind", "forecast_vintage", "forecast_sample_size", "forecast_dispersion", "historical_forecast_errors"),
        ("research_dossier", "decision_trace", "management_summary", "event_risk_windows", "currency_event_exposure", "consensus_summary", "forecast_surprise", "standardized_surprise", "forecast_accuracy_metrics"),
        ("journal_invalid", "provenance_missing", "quality_not_pass", "calendar_stale", "event_timestamp_conflict", "unverified_event_source", "forecast_vintage_missing", "forecast_after_release", "unit_or_period_mismatch", "forecast_history_insufficient"),
        "Calendar, news and point-in-time forecast intelligence share FIC ownership. Preserve official actuals separately from consensus, provider-model, central-bank and MGX-internal forecasts; never merge units, periods, providers or vintages. Forecast scores are descriptive until out-of-sample validation; unverified offline imports cannot clear risk or execution gates."),
    EngineContract("RISK", "Advanced Risk Management Engine", "PORTFOLIO_RISK",
        ImplementationState.PARTIAL, ("mgx/phase2_services.py", "modules/portfolio_risk_guard", "modules/risk_behavior_guard", "modules/risk_state_store"),
        ("positions", "exposure_snapshot", "risk_policy_version", "cost_model"),
        ("exposure_report", "drawdown_flags", "stress_report", "risk_disposition"),
        ("risk_limit_breach", "stale_risk_state", "risk_review_missing"),
        "Existing risk guard and Phase 2 services remain authoritative; no parallel risk engine."),
    EngineContract("PROP", "Prop Firm Intelligence Engine", "PROP_COMPLIANCE",
        ImplementationState.PARTIAL, ("modules/ftmo_compliance", "modules/risk_behavior_guard"),
        ("firm_rule_version", "account_type", "daily_loss_state", "overall_drawdown_state", "news_rules"),
        ("rule_compliance_report", "breach_distance", "restricted_windows"),
        ("rule_breach", "unknown_rule_version", "missing_account_state"),
        "Extend existing FTMO/compliance module into provider-neutral rule packs; no duplicate account ledger."),
    EngineContract("SUPREME", "Supreme Financial Council", "OMNIBRAIN",
        ImplementationState.PARTIAL, ("mgx/omnibrain.py", "mgx/omnibrain_runtime.py"),
        ("research_dossier", "desk_outputs", "dissent_records", "independent_reviews"),
        ("deliberation_record", "minority_report", "human_review_disposition"),
        ("missing_seat", "missing_evidence", "unresolved_material_conflict"),
        "Use OMNIBRAIN; PR #16 is separate Draft and not yet integrated."),
    EngineContract("REGIME", "Market Regime Detection", "QUANT_RESEARCH",
        ImplementationState.PARTIAL, ("mgx/analysis_units.py", "mgx/market_regime.py", "modules/analytics"),
        ("point_in_time_ohlcv", "volatility_features", "cross_asset_context"),
        ("regime_label", "regime_probability", "stability_and_uncertainty"),
        ("insufficient_history", "unstable_regime", "lookahead_detected"),
        "Extend existing analysis units; avoid a second indicator/regime stack."),
    EngineContract("OPPORTUNITY", "Global Opportunity Scanner", "WORLD_INTELLIGENCE",
        ImplementationState.PARTIAL, ("mgx/mieds.py", "mgx/registry.py", "mgx/market_halls.py", "mgx/omnibrain_runtime.py"),
        ("typed_opportunities", "point_in_time_snapshot", "entry_trigger_confirmation", "risk_and_prop_dispositions"),
        ("ranked_research_candidates", "waiting_for_confirmation", "rejected_opportunities", "no_trade_candidates"),
        ("unverified_asset", "stale_or_missing_quote", "license_unverified", "trigger_unconfirmed", "risk_or_prop_veto"),
        "MIEDS scanner is deterministic research triage only; universe scheduling, live source orchestration and validated scores remain missing."),
    EngineContract("SELECTOR", "Adaptive Strategy Selector", "STRATEGY_VALIDATION",
        ImplementationState.PARTIAL, ("mgx/strategy_selector.py", "mgx/strategy_validation.py", "mgx/account_survival.py"),
        ("regime_snapshot", "validated_strategy_versions", "risk_budget", "account_guard"),
        ("ranked_research_candidate", "selection_rationale", "fallback_or_abstain"),
        ("no_validated_strategy", "regime_out_of_domain", "risk_or_prop_veto"),
        "Deterministic frozen-holdout selector for human review only; adaptive regime model and persisted production orchestration remain missing."),
    EngineContract("MONTECARLO", "Monte Carlo & Scenario Lab", "SCENARIO_WAR_ROOM",
        ImplementationState.PARTIAL, ("mgx/phase2_services.py", "mgx/monte_carlo_lab.py", "docs/MGX_PHASE2_OFFLINE_FINANCIAL_INTELLIGENCE_SERVICES.md"),
        ("declared_return_model", "cost_assumptions", "correlation_model", "random_seed"),
        ("scenario_distribution", "tail_metrics", "assumption_register"),
        ("invalid_distribution", "missing_costs", "unseeded_nonreproducible_run"),
        "Seeded single-series and synchronized multi-asset bootstrap scenarios now exist with explicit costs, empirical cross-asset correlation, VaR/CVaR and drawdown metrics. Serial dependence, regime-conditioned sampling, stress calibration and independent validation remain incomplete."),
    EngineContract("BROKER", "Broker Intelligence Engine", "BROKER_INTELLIGENCE",
        ImplementationState.PARTIAL, ("mgx/brokers.py", "mgx/execution_lab.py", "modules/broker_directory"),
        ("legal_entity", "jurisdiction", "regulator_evidence", "execution_evidence"),
        ("broker_dossier", "evidence_coverage", "hard_stop_findings"),
        ("license_entity_mismatch", "withdrawal_hard_stop", "stale_critical_evidence"),
        "Reuse mgx/brokers.py as scoring authority; directory is discovery only."),
    EngineContract("PORTFOLIO", "Portfolio Intelligence", "PORTFOLIO_RISK",
        ImplementationState.PARTIAL, ("mgx/phase2_services.py", "modules/portfolio_risk_guard", "modules/risk_state_store"),
        ("positions", "correlation_matrix", "concentration_limits", "liquidity_costs"),
        ("gross_and_net_exposure", "concentration_map", "capital_scenarios"),
        ("unknown_positions", "stale_correlations", "limit_breach"),
        "Reuse exposure aggregation and portfolio guard; do not net away gross risk."),
    EngineContract("DATA", "Financial Data Integrity Engine", "DATA_QUALITY",
        ImplementationState.PARTIAL, ("mgx/data_quality.py", "mgx/market_data_ingest.py", "mgx/registry.py", "mgx/ledger.py", "mgx/phase3_runtime.py", "modules/market_data_quality", "modules/data_pipeline"),
        ("source_ids", "timestamps_utc", "dataset_hash", "rights_basis", "quality_metrics"),
        ("quality_verdict", "lineage", "quarantine_record"),
        ("invalid_ohlc", "future_timestamp", "rights_unknown", "journal_corrupt"),
        "Canonical quality/provenance gateway; do not add another data validator."),
    EngineContract("STRATEGY", "Strategy Research & Validation Lab", "STRATEGY_VALIDATION",
        ImplementationState.PARTIAL, ("mgx/execution_lab.py", "mgx/phase2_services.py", "modules/ensemble_ai", "modules/analytics"),
        ("versioned_strategy", "point_in_time_dataset", "cost_model", "holdout_definition"),
        ("walk_forward_report", "out_of_sample_report", "model_risk_state"),
        ("leakage_detected", "holdout_contaminated", "costs_missing", "sample_too_small"),
        "Reuse execution lab and model-risk lifecycle; no automatic live promotion."),
    EngineContract("LEARNING", "Adaptive Learning Lab", "MODEL_VALIDATION",
        ImplementationState.PARTIAL, ("mgx/memory_graph.py", "modules/performance_memory", "modules/cognitive_cells", "modules/ensemble_ai"),
        ("frozen_baseline", "versioned_training_data", "validation_report", "independent_approval"),
        ("candidate_model_version", "drift_report", "rollback_manifest"),
        ("validation_missing", "baseline_changed", "holdout_leakage", "approval_missing"),
        "Existing memory stores experience only; model learning/promotion must be separate and gated."),
    EngineContract("CRISIS", "Crisis Command Center", "OPERATIONAL_RESILIENCE",
        ImplementationState.PARTIAL, ("docs/MGX_INTELLIGENCE_LEAGUE_CRISIS_LAB.md", "mgx/phase3_backup.py", "mgx/phase3_runtime.py"),
        ("incident_signal", "severity", "affected_services", "last_verified_backup"),
        ("incident_record", "containment_plan", "recovery_verification"),
        ("journal_corrupt", "backup_unverified", "security_incident_open"),
        "Existing crisis lab and backup primitives are foundations; operational incident workflow is incomplete."),
    EngineContract("INDEPENDENT", "Independent Risk & Compliance Gate", "D12_INDEPENDENT",
        ImplementationState.PARTIAL, ("mgx/governance_control_plane.py", "mgx/authority.py", "mgx/decision_registry.py", "mgx/independent_risk_gate.py"),
        ("authenticated_reviewer", "risk_evidence", "compliance_state", "separation_of_duties"),
        ("veto_or_clearance_record", "policy_findings"),
        ("identity_untrusted", "reviewer_conflict", "hard_risk_flag", "compliance_unknown"),
        "Independent review evaluator enforces role separation, evidence hash, quality/compliance, veto and injected signature verification. Trusted production identity/signature verifier remains unintegrated; never duplicate or subordinate this gate to coordinator."),
    EngineContract("ADVERSARIAL", "Adversarial Decision Council", "OMNIBRAIN",
        ImplementationState.PARTIAL, ("mgx/omnibrain.py", "mgx/omnibrain_runtime.py", "mgx/think_tank.py"),
        ("bull_case", "bear_case", "red_team_findings", "source_counterevidence"),
        ("challenge_record", "dissent_preserved", "judge_summary"),
        ("critic_missing", "counterevidence_unanswered", "judge_conflict"),
        "Use four-perspective debate plus optional 16-seat council; preserve minority dissent."),
)

@dataclass(frozen=True)
class ResearchPacket:
    packet_id: str
    instrument_id: str
    timeframe: str
    as_of_utc: str
    source_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    dataset_hash: str
    data_quality: str
    cost_model_complete: bool
    strategy_validation: str
    risk_disposition: str
    independent_risk_reviewer_id: str | None
    proposer_identity_id: str
    prop_firm_account: bool = False
    prop_compliance_disposition: str = "NOT_APPLICABLE"
    adversarial_review_complete: bool = False
    material_conflict: bool = False
    critical_audit_flags: tuple[str, ...] = ()
    strategy_validation_hash: str | None = None
    pre_trade_council_hash: str | None = None
    independent_review_request: IndependentReviewRequest | None = None


@dataclass(frozen=True)
class ResearchGateResult:
    disposition: ResearchDisposition
    reasons: tuple[str, ...]
    human_approval_required: bool = True
    execution_allowed: bool = False


def validate_engine_registry(contracts: Iterable[EngineContract] = ENGINE_CONTRACTS) -> None:
    rows = tuple(contracts)
    ids = [row.engine_id for row in rows]
    if len(ids) != len(set(ids)) or len(ids) != 16:
        raise ValueError("the canonical architecture must contain exactly 16 unique engines")
    for row in rows:
        if not row.engine_id or not row.name or not row.canonical_owner:
            raise ValueError("engine identity and owner are required")
        if not row.existing_modules or not row.required_inputs or not row.outputs or not row.hard_stops:
            raise ValueError(f"{row.engine_id}: incomplete integration contract")
        if not row.duplicate_policy.strip():
            raise ValueError(f"{row.engine_id}: duplicate policy is required")


def _valid_utc_timestamp(value: str) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() == timezone.utc.utcoffset(parsed)


def evaluate_research_gate(
    packet: ResearchPacket, *, signature_verifier: SignatureVerifier | None = None,
) -> ResearchGateResult:
    """Return research disposition only; verify independent attestation in the gate."""
    reasons: list[str] = []
    if not all(isinstance(x, str) and x.strip() for x in (
        packet.packet_id, packet.instrument_id, packet.timeframe, packet.as_of_utc,
        packet.dataset_hash, packet.proposer_identity_id,
    )):
        reasons.append("identity_or_dataset_metadata_missing")
    if not _valid_utc_timestamp(packet.as_of_utc):
        reasons.append("as_of_must_be_valid_utc")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", packet.dataset_hash or ""):
        reasons.append("dataset_hash_must_be_sha256")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", packet.strategy_validation_hash or ""):
        reasons.append("strategy_validation_hash_missing_or_invalid")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", packet.pre_trade_council_hash or ""):
        reasons.append("pre_trade_council_hash_missing_or_invalid")
    if not packet.source_ids or not packet.evidence_ids:
        reasons.append("source_or_evidence_missing")
    if packet.data_quality != "PASS":
        reasons.append("data_quality_not_pass")
    if packet.critical_audit_flags:
        reasons.extend("critical_audit:" + x for x in packet.critical_audit_flags)
    if packet.prop_firm_account and packet.prop_compliance_disposition != "PASS":
        return ResearchGateResult(ResearchDisposition.BLOCKED_BY_PROP_RULES,
                                  tuple(sorted(set(reasons + ["prop_compliance_not_pass"]))))
    if packet.risk_disposition != "PASS":
        return ResearchGateResult(ResearchDisposition.BLOCKED_BY_RISK,
                                  tuple(sorted(set(reasons + ["risk_gate_not_pass"]))))
    if not packet.independent_risk_reviewer_id or packet.independent_risk_reviewer_id == packet.proposer_identity_id:
        return ResearchGateResult(ResearchDisposition.BLOCKED_BY_RISK,
                                  tuple(sorted(set(reasons + ["independent_risk_reviewer_missing_or_conflicted"]))))
    if reasons:
        return ResearchGateResult(ResearchDisposition.INSUFFICIENT_DATA, tuple(sorted(set(reasons))))
    independent_request = packet.independent_review_request
    if not isinstance(independent_request, IndependentReviewRequest):
        return ResearchGateResult(ResearchDisposition.BLOCKED_BY_RISK,
                                  ("independent_signature_verified_review_missing",))
    independent = assess_independent_gate(
        independent_request, signature_verifier=signature_verifier,
    )
    if (independent.status != "READY_FOR_HUMAN_REVIEW"
            or independent.approval_granted is not False
            or independent.execution_allowed is not False
            or independent.decision_id != packet.packet_id
            or independent.evidence_hash != packet.dataset_hash
            or independent.risk_officer_identity_id != packet.independent_risk_reviewer_id):
        return ResearchGateResult(ResearchDisposition.BLOCKED_BY_RISK,
                                  ("independent_review_binding_or_status_invalid",))
    if packet.strategy_validation != "PASS":
        return ResearchGateResult(ResearchDisposition.REJECT, ("strategy_not_validated",))
    if not packet.cost_model_complete:
        return ResearchGateResult(ResearchDisposition.INSUFFICIENT_DATA, ("execution_cost_model_incomplete",))
    if not packet.adversarial_review_complete:
        return ResearchGateResult(ResearchDisposition.WAIT, ("adversarial_review_incomplete",))
    if packet.material_conflict:
        return ResearchGateResult(ResearchDisposition.CONFLICTED_NO_TRADE, ("material_research_conflict_unresolved",))
    return ResearchGateResult(ResearchDisposition.READY_FOR_HUMAN_REVIEW, ())


def assert_no_execution_authority(result: ResearchGateResult) -> None:
    if result.execution_allowed or not result.human_approval_required:
        raise ValueError("research gate must never grant execution authority")
