"""Symbol-level economic event and forecast veto for MIEDS research.

All inputs are operator-supplied/offline. This module never fetches providers,
predicts price direction, or grants execution authority.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
from typing import Iterable

from mgx.economic_calendar import (
    EconomicCalendar, EconomicCalendarError, CalendarRiskReport,
    evaluate_event_risk,
)
from mgx.economic_forecast import (
    ForecastSnapshot, EconomicForecastError, validate_forecast_snapshot,
)


@dataclass(frozen=True)
class EconomicEventGateReport:
    instrument_id: str
    base_currency: str
    quote_currency: str
    as_of_utc: str
    disposition: str
    relevant_event_ids: tuple[str, ...]
    forecast_snapshot_ids: tuple[str, ...]
    reasons: tuple[str, ...]
    calendar_risk: CalendarRiskReport | None
    trade_signal: str = "NO_TRADE"
    execution_allowed: bool = False


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(field + "_required")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(field + "_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(field + "_timezone_required")
    return parsed.astimezone(timezone.utc)


def evaluate_economic_event_gate(
    calendar: EconomicCalendar,
    forecasts: Iterable[ForecastSnapshot],
    *,
    instrument_id: str,
    base_currency: str,
    quote_currency: str,
    as_of_utc: str,
    max_calendar_age_hours: int = 72,
    max_forecast_age_hours: int = 168,
    high_impact_minutes_before: int = 60,
    high_impact_minutes_after: int = 30,
    medium_impact_minutes_before: int = 15,
    medium_impact_minutes_after: int = 10,
) -> EconomicEventGateReport:
    """Apply a conservative event veto to one explicitly mapped currency pair.

    Pair currency mapping is never inferred from broker symbol spelling. Every
    relevant high/critical event inside its configured window requires at least
    one validated, pre-release forecast snapshot. Missing/stale provenance
    returns WAIT. Even a clean report remains research-only/NO_TRADE.
    """
    if not isinstance(calendar, EconomicCalendar):
        raise ValueError("economic_calendar_required")
    if not isinstance(instrument_id, str) or not instrument_id.strip():
        raise ValueError("instrument_id_required")
    base = str(base_currency).strip().upper()
    quote = str(quote_currency).strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", base) or not re.fullmatch(r"[A-Z]{3}", quote) or base == quote:
        raise ValueError("explicit_distinct_iso_currency_pair_required")
    now = _utc(as_of_utc, "as_of_utc")
    if (isinstance(max_forecast_age_hours, bool) or not isinstance(max_forecast_age_hours, int)
            or max_forecast_age_hours <= 0 or max_forecast_age_hours > 24 * 365):
        raise ValueError("max_forecast_age_hours_invalid")

    relevant = tuple(event for event in calendar.events
                     if {base, quote}.intersection(event.currencies)
                     and event.status != "CANCELLED")
    risk = evaluate_event_risk(
        calendar, as_of_utc=now.isoformat().replace("+00:00", "Z"),
        currencies=(base, quote),
        high_impact_minutes_before=high_impact_minutes_before,
        high_impact_minutes_after=high_impact_minutes_after,
        medium_impact_minutes_before=medium_impact_minutes_before,
        medium_impact_minutes_after=medium_impact_minutes_after,
        max_calendar_age_hours=max_calendar_age_hours,
    )
    if not relevant and risk.disposition != "WAIT_CALENDAR_STALE":
        return EconomicEventGateReport(
            instrument_id, base, quote, risk.as_of_utc,
            "PASS_RESEARCH_ONLY", (), (), ("no_relevant_currency_events_in_supplied_calendar",), risk,
        )
    if risk.disposition == "WAIT_CALENDAR_STALE":
        return EconomicEventGateReport(
            instrument_id, base, quote, risk.as_of_utc, "WAIT",
            tuple(x.event_id for x in relevant), (), ("economic_calendar_stale",), risk,
        )

    try:
        rows = tuple(validate_forecast_snapshot(item) for item in forecasts)
    except (EconomicForecastError, TypeError, AttributeError) as exc:
        return EconomicEventGateReport(
            instrument_id, base, quote, risk.as_of_utc, "WAIT",
            tuple(x.event_id for x in relevant), (), ("forecast_snapshot_invalid:" + str(exc),), risk,
        )

    active = tuple(item for item in risk.event_risks
                   if item.disposition in {"HIGH_IMPACT_EVENT_WINDOW", "WAIT_EVENT_STATUS_STALE"})
    if any(item.disposition == "WAIT_EVENT_STATUS_STALE" for item in active):
        return EconomicEventGateReport(
            instrument_id, base, quote, risk.as_of_utc, "WAIT",
            tuple(x.event_id for x in relevant), (), ("event_schedule_status_or_timestamp_stale",), risk,
        )

    reasons = []
    accepted_ids = []
    by_event = {event.event_id: event for event in relevant}
    for item in active:
        candidates = [row for row in rows if row.event_id == item.event_id]
        if not candidates:
            reasons.append("high_impact_forecast_missing:" + item.event_id)
            continue
        usable = []
        for row in candidates:
            captured = _utc(row.captured_at_utc, "captured_at_utc")
            release = _utc(row.release_at_utc, "release_at_utc")
            if release != _utc(by_event[item.event_id].release_at_utc, "event_release_at_utc"):
                reasons.append("forecast_release_time_mismatch:" + item.event_id)
                continue
            if captured > now:
                reasons.append("forecast_lookahead_snapshot:" + item.event_id)
                continue
            if now - captured > timedelta(hours=max_forecast_age_hours):
                reasons.append("forecast_snapshot_stale:" + item.event_id)
                continue
            if row.actual_value is not None and _utc(row.actual_published_at_utc, "actual_published_at_utc") > now:
                reasons.append("actual_publication_lookahead:" + item.event_id)
                continue
            usable.append(row)
        if usable:
            accepted_ids.extend(
                f"{row.event_id}:{row.series_id}:{row.provider_id}:{row.forecast_kind}"
                for row in usable
            )
        elif not any(reason.endswith(item.event_id) for reason in reasons):
            reasons.append("high_impact_forecast_unusable:" + item.event_id)

    if reasons:
        disposition = "WAIT"
    elif active:
        # A valid forecast is context, not a reason to trade through a high-impact event.
        disposition = "WAIT_HIGH_IMPACT_EVENT"
        reasons.append("high_impact_event_window_remains_a_no_trade_veto")
    elif risk.disposition == "CAUTION_MEDIUM_IMPACT_EVENT":
        disposition = "WAIT_MEDIUM_IMPACT_EVENT"
        reasons.append("medium_impact_event_window_requires_human_review")
    else:
        disposition = "PASS_RESEARCH_ONLY"

    return EconomicEventGateReport(
        instrument_id, base, quote, risk.as_of_utc, disposition,
        tuple(x.event_id for x in relevant), tuple(sorted(set(accepted_ids))),
        tuple(sorted(set(reasons))), risk,
    )


def is_economic_event_gate_clear(report: EconomicEventGateReport) -> bool:
    """True only for a clean research-only report; never implies trade permission."""
    return (
        isinstance(report, EconomicEventGateReport)
        and report.disposition == "PASS_RESEARCH_ONLY"
        and report.trade_signal == "NO_TRADE"
        and report.execution_allowed is False
    )



def evaluate_registered_economic_event_gate(
    calendar: EconomicCalendar,
    forecasts: Iterable[ForecastSnapshot],
    *,
    registry: object,
    venue_id: str,
    market_scope: str,
    broker_symbol: str,
    as_of_utc: str,
    **gate_options: object,
) -> EconomicEventGateReport:
    """Resolve currencies only through an exact, active InstrumentRegistry mapping.

    No suffix stripping, symbol guessing, or inferred base/quote currency is
    permitted. Missing, invalid, suspended, or non-FX contracts fail closed.
    """
    from mgx.instrument_registry import InstrumentRegistry, InstrumentStatus

    if not isinstance(registry, InstrumentRegistry):
        raise ValueError("instrument_registry_required")
    for field, value in (
        ("venue_id", venue_id), ("market_scope", market_scope),
        ("broker_symbol", broker_symbol),
    ):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(field + "_required")

    try:
        contract = registry.resolve(
            venue_id=venue_id, market_scope=market_scope,
            broker_symbol=broker_symbol,
        )
        contract.validate()
    except (ValueError, TypeError):
        return EconomicEventGateReport(
            "UNRESOLVED:" + broker_symbol, "UNK", "UNK", as_of_utc,
            "WAIT", (), (), ("instrument_registry_mapping_missing_or_invalid",), None,
        )

    if contract.status is not InstrumentStatus.ACTIVE or contract.asset_class.upper() != "FX":
        return EconomicEventGateReport(
            contract.instrument_id, contract.base_currency, contract.quote_currency,
            as_of_utc, "WAIT", (), (),
            ("instrument_contract_not_active_fx",), None,
        )

    try:
        report = evaluate_economic_event_gate(
            calendar, forecasts,
            instrument_id=contract.instrument_id,
            base_currency=contract.base_currency,
            quote_currency=contract.quote_currency,
            as_of_utc=as_of_utc,
            **gate_options,
        )
    except (ValueError, TypeError):
        return EconomicEventGateReport(
            contract.instrument_id, contract.base_currency, contract.quote_currency,
            as_of_utc, "WAIT", (), (),
            ("instrument_currency_contract_invalid",), None,
        )

    return EconomicEventGateReport(
        report.instrument_id, report.base_currency, report.quote_currency,
        report.as_of_utc, report.disposition, report.relevant_event_ids,
        report.forecast_snapshot_ids,
        report.reasons + (
            "instrument_registry_exact_mapping:"
            + venue_id + ":" + market_scope + ":" + broker_symbol
            + ":contract_version=" + contract.contract_version,
        ),
        report.calendar_risk, report.trade_signal, report.execution_allowed,
    )
