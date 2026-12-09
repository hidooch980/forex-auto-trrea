"""Fail-closed bridge from DQ evidence contracts into MIEDS final review.

No input here grants execution authority. MIEDS directional output remains a
review disposition (WAIT/NO_TRADE/INSUFFICIENT_DATA), never an order command.
"""
from __future__ import annotations

from dataclasses import dataclass

from mgx.data_quality_evidence import (
    CalendarSnapshotEnvelope,
    CoverageManifest,
    CurrencyRegistry,
    EvidenceContractError,
    resolve_reviewed_broker_instrument,
)
from mgx.economic_calendar import EconomicCalendar
from mgx.instrument_registry import InstrumentRegistry
from mgx.mieds import DataVerdict, FinalDecision, OpportunityScore, final_decision


@dataclass(frozen=True)
class DQDecisionGateResult:
    decision: FinalDecision
    dq03_status: str
    dq04_status: str
    dq06_status: str
    reasons: tuple[str, ...]
    execution_allowed: bool = False


def final_decision_with_dq_evidence(
    *,
    as_of_utc: str,
    coverage_manifest: CoverageManifest,
    calendar_snapshot: CalendarSnapshotEnvelope,
    calendar: EconomicCalendar,
    instrument_registry: InstrumentRegistry,
    currency_registry: CurrencyRegistry,
    venue_id: str,
    market_scope: str,
    exact_broker_symbol: str,
    data_verdict: DataVerdict,
    score: OpportunityScore,
    trigger_confirmed: bool,
    risk_gate: str,
    prop_gate: str,
    material_conflict: bool,
    setup_expired: bool = False,
) -> DQDecisionGateResult:
    """Require DQ-03/04/06 evidence before MIEDS can return a review disposition."""
    statuses = {
        "DQ03": "COVERAGE_UNKNOWN",
        "DQ04": "CALENDAR_COMPLETENESS_UNKNOWN",
        "DQ06": "INSTRUMENT_MAPPING_UNKNOWN",
    }
    reasons: list[str] = []
    try:
        if coverage_manifest.broker_server_id != venue_id:
            raise EvidenceContractError("coverage_broker_server_venue_mismatch")
        if coverage_manifest.symbol != exact_broker_symbol:
            raise EvidenceContractError("coverage_symbol_exact_match_required")
        covered = coverage_manifest.is_covered(as_of_utc)
        statuses["DQ03"] = "COVERED" if covered else "NOT_COVERED"
        if not covered:
            return DQDecisionGateResult(
                FinalDecision.NO_TRADE, statuses["DQ03"], statuses["DQ04"],
                statuses["DQ06"], ("session_holiday_maintenance_or_effective_window_blocks_coverage",),
            )
    except EvidenceContractError as exc:
        reasons.append("DQ03:" + str(exc))
        return DQDecisionGateResult(
            FinalDecision.INSUFFICIENT_DATA, statuses["DQ03"], statuses["DQ04"],
            statuses["DQ06"], tuple(reasons),
        )

    try:
        statuses["DQ04"] = calendar_snapshot.validate_against(calendar)
        if statuses["DQ04"] != "MANUALLY_MATCHED_TO_PUBLISHER":
            reasons.append("DQ04:publisher_completeness_not_manually_verified")
            return DQDecisionGateResult(
                FinalDecision.INSUFFICIENT_DATA, statuses["DQ03"], statuses["DQ04"],
                statuses["DQ06"], tuple(reasons),
            )
    except EvidenceContractError as exc:
        reasons.append("DQ04:" + str(exc))
        return DQDecisionGateResult(
            FinalDecision.INSUFFICIENT_DATA, statuses["DQ03"], statuses["DQ04"],
            statuses["DQ06"], tuple(reasons),
        )

    try:
        resolve_reviewed_broker_instrument(
            instrument_registry, currency_registry,
            venue_id=venue_id, market_scope=market_scope,
            exact_broker_symbol=exact_broker_symbol,
        )
        statuses["DQ06"] = "INSTRUMENT_MAPPING_REVIEWED"
    except EvidenceContractError as exc:
        reasons.append("DQ06:" + str(exc))
        return DQDecisionGateResult(
            FinalDecision.INSUFFICIENT_DATA, statuses["DQ03"], statuses["DQ04"],
            statuses["DQ06"], tuple(reasons),
        )

    decision = final_decision(
        data_verdict=data_verdict, score=score,
        trigger_confirmed=trigger_confirmed, risk_gate=risk_gate,
        prop_gate=prop_gate, material_conflict=material_conflict,
        setup_expired=setup_expired,
    )
    return DQDecisionGateResult(
        decision, statuses["DQ03"], statuses["DQ04"], statuses["DQ06"],
        tuple(reasons),
    )
