"""D04 execution-cost research adapter for the canonical MGXCore.

Consumes only operator-supplied execution CSV and dated fee schedules. It
produces descriptive spread/slippage/fill/latency metrics plus an explicitly
scenario-based commission/swap estimate. No broker connection or orders.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import math

from mgx.execution_lab import ExecutionDataError, compare_brokers, parse_csv
from mgx.orchestrator import CapabilityBinding, ResearchRequest
from mgx.think_tank import EvidencePacket, Stance


@dataclass(frozen=True)
class BrokerFeeSchedule:
    broker_id: str
    source_id: str
    evidence_id: str
    checked_at_utc: str
    cost_currency: str
    commission_per_lot_round_turn: float
    swap_long_per_lot_per_day: float
    swap_short_per_lot_per_day: float


@dataclass(frozen=True)
class ExecutionResearchContext:
    csv_content: str
    source_id: str
    dataset_id: str
    fee_schedules: tuple[BrokerFeeSchedule, ...]
    lot_size: float = 1.0
    holding_days: float = 1.0
    max_age_seconds: int = 86400
    minimum_samples_per_broker: int = 30


def _utc(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("execution_timestamp_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValueError("execution_timestamp_must_be_utc")
    return parsed.astimezone(timezone.utc)


def _run_execution_research(request: ResearchRequest) -> EvidencePacket:
    context = request.execution_context
    if not isinstance(context, ExecutionResearchContext):
        raise ValueError("execution_research_context_missing_or_invalid")
    if not context.source_id.strip() or not context.dataset_id.strip():
        raise ValueError("execution_dataset_provenance_missing")
    if (not isinstance(context.fee_schedules, tuple) or not context.fee_schedules
            or not isinstance(context.max_age_seconds, int) or isinstance(context.max_age_seconds, bool)
            or context.max_age_seconds < 0
            or not isinstance(context.minimum_samples_per_broker, int)
            or isinstance(context.minimum_samples_per_broker, bool)
            or context.minimum_samples_per_broker < 1):
        raise ValueError("execution_policy_or_fee_schedule_invalid")
    if (not isinstance(context.lot_size, (int, float)) or isinstance(context.lot_size, bool)
            or not math.isfinite(context.lot_size) or context.lot_size <= 0
            or not isinstance(context.holding_days, (int, float)) or isinstance(context.holding_days, bool)
            or not math.isfinite(context.holding_days) or context.holding_days < 0):
        raise ValueError("execution_cost_scenario_invalid")
    try:
        rows = parse_csv(context.csv_content)
        comparison = compare_brokers(
            rows, minimum_samples_per_broker=context.minimum_samples_per_broker
        )
    except (ExecutionDataError, ValueError, TypeError) as exc:
        raise ValueError("execution_observations_invalid:" + str(exc)) from exc

    now = _utc(request.as_of_utc)
    latest = max(_utc(row.timestamp_utc) for row in rows)
    age = (now - latest).total_seconds()
    if age < 0 or age > context.max_age_seconds:
        raise ValueError("execution_observations_stale_or_future")
    if any(row.symbol != request.instrument_id for row in rows):
        raise ValueError("execution_instrument_mismatch")
    if set(comparison["dataset_ids"]) != {context.dataset_id}:
        raise ValueError("execution_dataset_id_mismatch")

    if len(comparison["brokers"]) > 1 and not any(
        item["comparable"] for item in comparison["comparisons"]
    ):
        raise ValueError("execution_cross_broker_sample_threshold_not_met")

    schedules = {}
    for item in context.fee_schedules:
        if not isinstance(item, BrokerFeeSchedule) or item.broker_id in schedules:
            raise ValueError("execution_fee_schedule_duplicate_or_invalid")
        if not all(isinstance(v, str) and v.strip() for v in (
            item.broker_id, item.source_id, item.evidence_id, item.cost_currency
        )):
            raise ValueError("execution_fee_schedule_identity_missing")
        checked = _utc(item.checked_at_utc)
        if checked > now or (now - checked).total_seconds() > context.max_age_seconds:
            raise ValueError("execution_fee_schedule_stale_or_future")
        values = (
            item.commission_per_lot_round_turn,
            item.swap_long_per_lot_per_day,
            item.swap_short_per_lot_per_day,
        )
        if any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) for v in values):
            raise ValueError("execution_fee_schedule_numeric_invalid")
        if item.commission_per_lot_round_turn < 0:
            raise ValueError("execution_commission_cannot_be_negative")
        schedules[item.broker_id] = item
    brokers = set(comparison["brokers"])
    if brokers != set(schedules):
        raise ValueError("execution_fee_schedule_broker_coverage_mismatch")

    broker_summaries = []
    for broker_id in sorted(brokers):
        schedule = schedules[broker_id]
        rows_for_broker = [row for row in rows if row.broker_id == broker_id]
        # Scenario estimate only: fee schedule is applied to declared lot size
        # and holding duration; observed volume/position duration is not inferred.
        commission = schedule.commission_per_lot_round_turn * context.lot_size
        long_swap = schedule.swap_long_per_lot_per_day * context.lot_size * context.holding_days
        short_swap = schedule.swap_short_per_lot_per_day * context.lot_size * context.holding_days
        broker_summaries.append({
            "broker_id": broker_id,
            "observations": len(rows_for_broker),
            "fee_currency": schedule.cost_currency,
            "scenario_lot_size": context.lot_size,
            "scenario_holding_days": context.holding_days,
            "commission_round_turn": commission,
            "swap_long_scenario": long_swap,
            "swap_short_scenario": short_swap,
            "scenario_total_long": commission + long_swap,
            "scenario_total_short": commission + short_swap,
            "fee_evidence_id": schedule.evidence_id,
            "fee_source_id": schedule.source_id,
        })
    report_payload = {
        "schema_version": "1.0",
        "instrument_id": request.instrument_id,
        "dataset_id": context.dataset_id,
        "source_id": context.source_id,
        "minimum_samples_per_broker": context.minimum_samples_per_broker,
        "comparisons": [
            {
                "stratum": item["stratum"],
                "sample_counts": item["sample_counts"],
                "comparable": item["comparable"],
                "ranking_permitted": item["ranking_permitted"],
                "metrics": [asdict(metric) for metric in item["metrics"]],
            }
            for item in comparison["comparisons"]
        ],
        "fee_scenarios": broker_summaries,
        "warnings": comparison["warnings"],
    }
    report_json = json.dumps(report_payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    digest = hashlib.sha256(report_json.encode()).hexdigest()
    evidence_ids = {
        "execution-csv:" + digest,
        *("fee-schedule:" + item.evidence_id for item in context.fee_schedules),
    }
    source_ids = {context.source_id, *(item.source_id for item in context.fee_schedules)}
    limitations = (
        "operator_supplied_execution_observations_only",
        "spread_slippage_fill_and_latency_are_descriptive_not_predictive",
        "commission_and_swap_are_declared_scenario_estimates_not_observed_account_charges",
        "fee_currency_is_not_converted_or_compared_across_currencies",
        "no_composite_broker_ranking_or_endorsement",
        "human_review_required",
        "execution_authority_not_granted",
        "execution_report_json:" + report_json,
    )
    return EvidencePacket(
        packet_id=f"{request.request_id}:execution-costs",
        department_id="D04",
        specialist_role_id="T03",
        stance=Stance.NO_VIEW,
        evidence_ids=tuple(sorted(evidence_ids)),
        source_ids=tuple(sorted(source_ids)),
        dataset_id=context.dataset_id,
        as_of_utc=request.as_of_utc,
        quality_status="PASS",
        limitations=limitations + ("execution_report_sha256:" + digest,),
    )


def build_execution_capabilities() -> tuple[CapabilityBinding, ...]:
    return (
        CapabilityBinding("broker_execution_cost_research", "D04", _run_execution_research),
    )
