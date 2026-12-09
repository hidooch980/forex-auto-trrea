"""Fail-closed bridge from DQ evidence contracts into MIEDS final review.

No input here grants execution authority. MIEDS directional output remains a
review disposition (WAIT/NO_TRADE/INSUFFICIENT_DATA), never an order command.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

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


def _evaluation_utc(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise EvidenceContractError("dq_evaluation_time_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise EvidenceContractError("dq_evaluation_time_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise EvidenceContractError("dq_evaluation_time_must_be_utc")
    return parsed.astimezone(timezone.utc)


@dataclass(frozen=True)
class DQDecisionGateResult:
    decision: FinalDecision
    dq03_status: str
    dq04_status: str
    dq06_status: str
    reasons: tuple[str, ...]
    execution_allowed: bool = False


@dataclass(frozen=True)
class DQEvidenceContext:
    """Operator-reviewed DQ evidence required for one exact broker instrument."""
    coverage_manifest: CoverageManifest
    calendar_snapshot: CalendarSnapshotEnvelope
    calendar: EconomicCalendar
    instrument_registry: InstrumentRegistry
    currency_registry: CurrencyRegistry
    venue_id: str
    market_scope: str
    exact_broker_symbol: str

    def validate_types(self) -> None:
        if not isinstance(self.coverage_manifest, CoverageManifest):
            raise EvidenceContractError("coverage_manifest_required")
        if not isinstance(self.calendar_snapshot, CalendarSnapshotEnvelope):
            raise EvidenceContractError("calendar_snapshot_required")
        if not isinstance(self.calendar, EconomicCalendar):
            raise EvidenceContractError("economic_calendar_required")
        if not isinstance(self.instrument_registry, InstrumentRegistry):
            raise EvidenceContractError("instrument_registry_required")
        if not isinstance(self.currency_registry, CurrencyRegistry):
            raise EvidenceContractError("currency_registry_required")
        for value, field in (
            (self.venue_id, "venue_id"),
            (self.market_scope, "market_scope"),
            (self.exact_broker_symbol, "exact_broker_symbol"),
        ):
            if not isinstance(value, str) or not value.strip():
                raise EvidenceContractError(field + "_required")


def evaluate_opportunity_dq_evidence(
    opportunity,
    context: DQEvidenceContext,
    *,
    as_of_utc: str,
    trigger_confirmed: bool,
    material_conflict: bool = False,
) -> DQDecisionGateResult:
    """Validate DQ-03/04/06 for a ranked opportunity using exact identity."""
    from mgx.mieds import Opportunity
    if not isinstance(opportunity, Opportunity):
        raise EvidenceContractError("mieds_opportunity_required")
    if not isinstance(context, DQEvidenceContext):
        raise EvidenceContractError("dq_evidence_context_required")
    context.validate_types()
    if context.coverage_manifest.timeframe != opportunity.entry_timeframe:
        raise EvidenceContractError("coverage_timeframe_opportunity_mismatch")
    if context.coverage_manifest.broker_server_id != context.venue_id:
        raise EvidenceContractError("coverage_venue_identity_mismatch")
    if context.coverage_manifest.symbol != context.exact_broker_symbol:
        raise EvidenceContractError("coverage_symbol_exact_match_required")
    try:
        resolved = resolve_reviewed_broker_instrument(
            context.instrument_registry, context.currency_registry,
            venue_id=context.venue_id, market_scope=context.market_scope,
            exact_broker_symbol=context.exact_broker_symbol,
        )
    except EvidenceContractError:
        raise
    if resolved.instrument_id != opportunity.instrument_id:
        raise EvidenceContractError("canonical_instrument_opportunity_mismatch")
    return final_decision_with_dq_evidence(
        as_of_utc=as_of_utc,
        coverage_manifest=context.coverage_manifest,
        calendar_snapshot=context.calendar_snapshot,
        calendar=context.calendar,
        instrument_registry=context.instrument_registry,
        currency_registry=context.currency_registry,
        venue_id=context.venue_id,
        market_scope=context.market_scope,
        exact_broker_symbol=context.exact_broker_symbol,
        data_verdict=opportunity.data_verdict,
        score=opportunity.score,
        trigger_confirmed=trigger_confirmed,
        risk_gate=opportunity.risk_gate,
        prop_gate=opportunity.prop_gate,
        material_conflict=material_conflict,
    )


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
        coverage_status = coverage_manifest.validate()
        if coverage_status != "BROKER_SCHEDULE_AND_HOLIDAYS_REVIEWED":
            raise EvidenceContractError("coverage_schedule_or_holidays_unreviewed")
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
        evaluation_time = _evaluation_utc(as_of_utc)
        imported_at = _evaluation_utc(calendar.imported_at_utc)
        if imported_at > evaluation_time:
            raise EvidenceContractError("calendar_import_after_evaluation_time")
        statuses["DQ04"] = calendar_snapshot.validate_against(calendar)
        if calendar_snapshot.reviewed_at_utc is not None:
            if _evaluation_utc(calendar_snapshot.reviewed_at_utc) > evaluation_time:
                raise EvidenceContractError("calendar_review_after_evaluation_time")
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
