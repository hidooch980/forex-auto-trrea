"""MGX OMNIBRAIN: cross-disciplinary think-tank orchestration contracts.

This is a deterministic architecture/validation layer. It does not instantiate
agents, fetch market data, make investment recommendations, approve capital,
or execute orders. Existing departments retain their canonical ownership.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import math
from typing import Iterable


class ReviewDisposition(str, Enum):
    READY_FOR_HUMAN_REVIEW = "READY_FOR_HUMAN_REVIEW"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    CONFLICTED_NO_TRADE = "CONFLICTED_NO_TRADE"
    BLOCKED_BY_RISK_OR_AUDIT = "BLOCKED_BY_RISK_OR_AUDIT"


@dataclass(frozen=True)
class CommandDesk:
    desk_id: str
    name: str
    mandate: str
    primary_department_id: str
    supporting_department_ids: tuple[str, ...]
    evidence_contract: tuple[str, ...]
    deliverables: tuple[str, ...]
    hard_stops: tuple[str, ...]


# Twenty-four cross-disciplinary desks. These are routing/role blueprints,
# not additional departments or deployed staff.
COMMAND_DESKS = (
    CommandDesk("C01", "Global Macro Economics", "Growth, inflation, employment and policy transmission.", "D05", ("D03", "D07"), ("dated_primary_sources", "release_timestamp_utc", "revision_status"), ("macro_scenarios", "event_risk_map"), ("rumor_as_fact",)),
    CommandDesk("C02", "Central Bank Observatory", "Policy decisions, speeches, balance sheets and rate-path uncertainty.", "D05", ("D07", "D03"), ("official_central_bank_sources", "publication_time_utc", "policy_context"), ("central_bank_brief", "policy_scenarios"), ("unverified_quote",)),
    CommandDesk("C03", "Foreign Exchange Research", "Currency pairs, rates differentials and FX market structure.", "D01", ("D05", "D04", "D03"), ("verified_symbol", "venue_or_broker_spec", "point_in_time_quotes"), ("fx_asset_dossier",), ("invented_pair_or_quote",)),
    CommandDesk("C04", "Digital Asset & Protocol Research", "Token identity, protocol economics, chain and custody risks.", "D08", ("D03", "D07", "D10"), ("canonical_asset_id", "network_contract", "snapshot_time_utc"), ("digital_asset_dossier",), ("ticker_only_identity",)),
    CommandDesk("C05", "Equities & Corporate Research", "Issuer quality, filings, valuation drivers and corporate actions.", "D05", ("D03", "D02", "D10"), ("official_filings", "corporate_action_history", "price_provenance"), ("issuer_research_dossier",), ("unverified_financials",)),
    CommandDesk("C06", "Fixed Income & Sovereign Debt", "Yield curves, duration, credit spreads and sovereign risk.", "D05", ("D03", "D10", "D04"), ("instrument_terms", "curve_snapshot", "issuer_or_sovereign_sources"), ("rates_and_credit_scenarios",), ("unidentified_instrument",)),
    CommandDesk("C07", "Commodities & Precious Metals", "Supply/demand, inventories, futures curves, carry and geopolitics.", "D05", ("D01", "D03", "D07"), ("contract_month", "roll_method", "inventory_source"), ("commodity_scenarios",), ("unadjusted_roll_series",)),
    CommandDesk("C08", "Indices & Cross-Market Benchmarks", "Index composition, methodology, breadth and benchmark behavior.", "D01", ("D03", "D02", "D10"), ("provider_methodology", "constituent_snapshot", "as_of_utc"), ("index_structure_report",), ("survivorship_bias",)),
    CommandDesk("C09", "Technical Structure & Price Action", "Confirmed swings, trendlines, ranges and structural hypotheses.", "D01", ("D06", "D03"), ("validated_ohlcv", "timeframe", "confirmed_bar_index"), ("structure_report",), ("lookahead_pivots",)),
    CommandDesk("C10", "Liquidity Mapping & Smart-Money Concepts", "Order-block candidates, imbalance, sweep and liquidity context.", "D01", ("D06", "D04", "D03"), ("point_in_time_ohlcv", "explicit_detection_rules", "venue_context"), ("liquidity_map", "zone_candidates"), ("claims_of_observed_institutional_orders_without_evidence",)),
    CommandDesk("C11", "Quantitative Science & Statistics", "Hypothesis testing, dependence, uncertainty and calibration.", "D02", ("D03", "D10"), ("dataset_hash", "sample_definition", "method_version"), ("statistical_robustness_report",), ("uncalibrated_probability_claim",)),
    CommandDesk("C12", "Algorithmic & Systematic Research", "Rule-based models, portfolio simulations and reproducibility.", "D11", ("D02", "D03", "D10"), ("strategy_hash", "frozen_dataset_id", "cost_model_id"), ("systematic_research_card",), ("live_execution_permission",)),
    CommandDesk("C13", "Fundamental Valuation", "Cash flows, valuation ranges, business/protocol drivers and downside.", "D05", ("D08", "D10", "D03"), ("primary_documents", "assumption_register", "valuation_method"), ("valuation_scenarios",), ("guaranteed_return_claim",)),
    CommandDesk("C14", "News & Event Verification", "Verify claims, event times, corrections, rumors and market relevance.", "D07", ("D03", "D05"), ("original_source", "published_at_utc", "event_time_utc"), ("verified_event_brief",), ("rumor_as_fact",)),
    CommandDesk("C15", "Geopolitical & Global Intelligence", "Assess geopolitical developments and plausible transmission channels.", "D07", ("D05", "D03", "D10"), ("multiple_independent_sources", "event_timeline", "uncertainty_labels"), ("geopolitical_scenario_map",), ("single_source_certainty",)),
    CommandDesk("C16", "Behavioral Finance & Crowd Dynamics", "Detect behavioral bias, positioning narratives and sentiment limits.", "D02", ("D07", "D10"), ("sampled_source_set", "sampling_window", "bias_controls"), ("behavioral_risk_note",), ("sentiment_as_fact",)),
    CommandDesk("C17", "Capital Allocation Research", "Compare hypothetical allocations, opportunity cost and survival.", "D10", ("D02", "D04", "D05"), ("portfolio_snapshot", "risk_budget_version", "scenario_set"), ("allocation_sensitivity_report",), ("autonomous_risk_limit_change",)),
    CommandDesk("C18", "Portfolio Risk & Stress Science", "Aggregate exposures, concentration, drawdown and tail scenarios.", "D10", ("D02", "D03", "D04", "D12"), ("complete_exposure_snapshot", "stress_method", "policy_version"), ("portfolio_stress_report", "no_trade_flags"), ("risk_veto_bypass",)),
    CommandDesk("C19", "Liquidity & Execution Cost", "Spread, commission, swap/funding, slippage, rejects and market impact.", "D04", ("D03", "D09", "D10"), ("timestamped_observations", "fee_schedule", "sample_strata"), ("total_execution_cost_report",), ("unsupported_broker_ranking",)),
    CommandDesk("C20", "Broker & Regulatory Due Diligence", "Exact legal entity, regulator status, client protections and execution evidence.", "D09", ("D04", "D12", "D07"), ("legal_entity_id", "primary_regulator_records", "checked_at_utc"), ("broker_evidence_dossier",), ("credential_collection",)),
    CommandDesk("C21", "Trader & Strategy Performance Research", "Evaluate verified track records, selection bias and risk-adjusted behavior.", "D11", ("D02", "D10", "D09"), ("verified_trade_history", "accounting_convention", "drawdown_series"), ("trader_evaluation_report",), ("fabricated_track_record",)),
    CommandDesk("C22", "Strategy Arena & Model Validation", "Walk-forward, holdout, costs, leakage and multiple-testing controls.", "D11", ("D02", "D03", "D04", "D10"), ("frozen_holdout_id", "strategy_hash", "complete_cost_model"), ("validation_certificate_candidate",), ("holdout_tuning",)),
    CommandDesk("C23", "Cybersecurity & Governance", "Identity boundaries, permissions, audit integrity and threat modeling.", "D12", ("D03", "D09", "D10"), ("threat_model_version", "access_manifest", "audit_evidence"), ("security_review", "control_findings"), ("self_approval",)),
    CommandDesk("C24", "Strategic Foresight & Scenario Planning", "Build alternative futures, signposts, triggers and contingency options.", "D05", ("D07", "D02", "D10"), ("scenario_assumptions", "time_horizon", "source_register"), ("scenario_tree", "early_warning_signposts"), ("single_path_certainty",)),
)

ASSET_COUNCIL_SEATS = (
    "chair", "fundamental_or_protocol", "technical_structure", "quantitative",
    "news_event_verification", "liquidity_execution", "independent_critic",
)
DEBATE_SEATS = ("bull", "bear", "adversarial_critic", "independent_judge")
REQUIRED_REVIEW_SEPARATION = (
    "analyst", "proposer", "independent_critic", "risk_veto_officer",
    "synthesis_judge", "human_owner",
)

WORKFLOW_STAGES = (
    ("01", "INTAKE", "Scope, owner, purpose and prohibited actions"),
    ("02", "IDENTITY_RESOLUTION", "Canonical asset, instrument, venue and jurisdiction"),
    ("03", "DATA_INGESTION", "Source, license, timestamp, dataset hash and revisions"),
    ("04", "QUALITY_GATE", "Completeness, anomalies, freshness and quarantine"),
    ("05", "PARALLEL_RESEARCH", "Independent desk analysis on the same point-in-time snapshot"),
    ("06", "ADVERSARIAL_DEBATE", "Bull, bear, critic and independent judge"),
    ("07", "QUANT_VALIDATION", "Baseline, sensitivity, leakage and out-of-sample checks"),
    ("08", "PORTFOLIO_RISK", "Exposure, correlation, liquidity, costs and stress"),
    ("09", "INDEPENDENT_VETO", "D12 review; veto or unresolved critical finding blocks"),
    ("10", "HUMAN_REVIEW", "Owner reviews evidence, disagreement and limitations"),
    ("11", "SHADOW_OBSERVATION", "Prospective tracking without live orders"),
    ("12", "POST_MORTEM", "Forecast calibration, errors, drift and lessons"),
)

@dataclass(frozen=True)
class ReviewAssessment:
    source_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    dataset_hash: str
    as_of_utc: str
    quality_status: str
    independent_review_complete: bool
    risk_veto: bool = False
    critical_findings_open: bool = False
    unresolved_conflict: bool = False
    strategy_validation_required: bool = False
    out_of_sample_pass: bool = False
    cost_model_complete: bool = False


def validate_command_desks(desks: Iterable[CommandDesk] = COMMAND_DESKS,
                           known_departments: Iterable[str] = tuple(f"D{i:02d}" for i in range(1, 13))) -> tuple[str, ...]:
    rows = tuple(desks)
    known = set(known_departments)
    errors: list[str] = []
    ids = [desk.desk_id for desk in rows]
    if len(ids) != len(set(ids)):
        errors.append("duplicate_desk_id")
    if len(rows) != 24:
        errors.append("exactly_24_command_desks_required")
    for desk in rows:
        if not desk.desk_id or not desk.name.strip() or not desk.mandate.strip():
            errors.append(f"{desk.desk_id}:missing_identity_or_mandate")
        if desk.primary_department_id not in known:
            errors.append(f"{desk.desk_id}:unknown_primary_department")
        if not set(desk.supporting_department_ids).issubset(known):
            errors.append(f"{desk.desk_id}:unknown_supporting_department")
        if desk.primary_department_id in desk.supporting_department_ids:
            errors.append(f"{desk.desk_id}:primary_department_repeated_as_support")
        if not desk.evidence_contract or not desk.deliverables or not desk.hard_stops:
            errors.append(f"{desk.desk_id}:incomplete_operating_contract")
    return tuple(sorted(set(errors)))


def _valid_utc_timestamp(value: str) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() == timezone.utc.utcoffset(parsed)


def evaluate_review(assessment: ReviewAssessment) -> tuple[ReviewDisposition, tuple[str, ...]]:
    """Fail-closed review gate. It never emits a trade instruction or approval."""
    if assessment.risk_veto or assessment.critical_findings_open:
        flags = []
        if assessment.risk_veto:
            flags.append("independent_risk_veto")
        if assessment.critical_findings_open:
            flags.append("critical_audit_findings_open")
        return ReviewDisposition.BLOCKED_BY_RISK_OR_AUDIT, tuple(flags)

    missing = []
    if not assessment.source_ids:
        missing.append("source_ids_missing")
    if not assessment.evidence_ids:
        missing.append("evidence_ids_missing")
    if not isinstance(assessment.dataset_hash, str) or not assessment.dataset_hash.strip():
        missing.append("dataset_hash_missing")
    if not _valid_utc_timestamp(assessment.as_of_utc):
        missing.append("as_of_utc_invalid_or_missing")
    if assessment.quality_status != "PASS":
        missing.append("data_quality_not_passed")
    if not assessment.independent_review_complete:
        missing.append("independent_review_incomplete")
    if assessment.strategy_validation_required:
        if not assessment.out_of_sample_pass:
            missing.append("out_of_sample_validation_missing")
        if not assessment.cost_model_complete:
            missing.append("complete_cost_model_missing")
    if missing:
        return ReviewDisposition.INSUFFICIENT_EVIDENCE, tuple(missing)
    if assessment.unresolved_conflict:
        return ReviewDisposition.CONFLICTED_NO_TRADE, ("material_disagreement_unresolved",)
    return ReviewDisposition.READY_FOR_HUMAN_REVIEW, ("research_only_human_review_required",)


def brier_score(probabilities: Iterable[float], outcomes: Iterable[int]) -> float:
    """Mean squared probability error for binary forecast calibration."""
    ps, ys = tuple(probabilities), tuple(outcomes)
    if not ps or len(ps) != len(ys):
        raise ValueError("probabilities_and_outcomes_must_be_nonempty_and_aligned")
    if any(not isinstance(p, (int, float)) or isinstance(p, bool) or not math.isfinite(p) or not 0 <= p <= 1 for p in ps):
        raise ValueError("probabilities_must_be_finite_values_between_zero_and_one")
    if any(type(y) is not int or y not in (0, 1) for y in ys):
        raise ValueError("outcomes_must_be_binary_integers")
    return sum((float(p) - y) ** 2 for p, y in zip(ps, ys)) / len(ps)


def forecast_review_metrics(*, forecast_count: int, resolved_count: int,
                            brier: float | None, benchmark_brier: float | None) -> tuple[str, ...]:
    """Return blockers/notes; performance is never inferred from a small sample."""
    flags = []
    if (type(forecast_count) is not int or type(resolved_count) is not int
            or forecast_count < 0 or resolved_count < 0 or resolved_count > forecast_count):
        return ("invalid_forecast_counts",)
    if forecast_count < 30:
        flags.append("calibration_sample_below_30")
    if resolved_count != forecast_count:
        flags.append("unresolved_forecasts_present")
    if brier is None or benchmark_brier is None:
        flags.append("benchmark_or_brier_missing")
    elif (isinstance(brier, bool) or isinstance(benchmark_brier, bool)
          or not isinstance(brier, (int, float))
          or not isinstance(benchmark_brier, (int, float))
          or not (math.isfinite(brier) and math.isfinite(benchmark_brier)
                  and 0 <= brier <= 1 and 0 <= benchmark_brier <= 1)):
        flags.append("invalid_calibration_metric")
    elif brier > benchmark_brier:
        flags.append("worse_than_baseline_calibration")
    return tuple(flags)
