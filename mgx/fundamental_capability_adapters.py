"""Macro/fundamental context adapter for the single MGXCore.

Consumes only operator-supplied, provenance-bearing local snapshots. It does not
fetch calendars or prices, forecast missing values, create trade signals, or
authorize orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from math import isfinite
from typing import Mapping, Sequence

from mgx.economic_calendar import (
    EconomicCalendar, evaluate_event_risk, validate_calendar_source_registry,
)
from mgx.orchestrator import CapabilityBinding, ResearchRequest
from mgx.think_tank import EvidencePacket, Stance


@dataclass(frozen=True)
class FundamentalResearchContext:
    source_id: str
    dataset_id: str
    observations: tuple[Mapping[str, object], ...]
    max_age_hours: float = 24.0


@dataclass(frozen=True)
class EconomicCalendarResearchContext:
    calendar: EconomicCalendar
    approved_sources: Mapping[str, Sequence[str]]
    currencies: tuple[str, ...]
    max_calendar_age_hours: int = 72
    max_event_age_hours: int = 72


def _utc(value: object, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{field}_must_be_iso8601")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field}_must_be_iso8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field}_must_be_timezone_aware")
    return parsed.astimezone(timezone.utc)


def _digest(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False,
                         separators=(",", ":"), default=str, allow_nan=False)
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _fundamental_context(request: ResearchRequest) -> FundamentalResearchContext:
    context = request.fundamental_context
    if not isinstance(context, FundamentalResearchContext):
        raise ValueError("fundamental_research_context_missing_or_invalid")
    if (not isinstance(context.source_id, str) or not context.source_id.strip()
            or not isinstance(context.dataset_id, str) or not context.dataset_id.strip()):
        raise ValueError("fundamental_source_or_dataset_identity_missing")
    if not isinstance(context.observations, tuple) or not context.observations:
        raise ValueError("fundamental_observations_missing")
    age_limit = context.max_age_hours
    if (isinstance(age_limit, bool) or not isinstance(age_limit, (int, float))
            or not isfinite(float(age_limit)) or age_limit <= 0):
        raise ValueError("fundamental_max_age_hours_invalid")

    as_of = _utc(request.as_of_utc, "request_asof")
    instrument = request.instrument_id.strip().upper()
    if len(instrument) < 6 or not instrument[:6].isalnum():
        raise ValueError("fundamental_instrument_identity_invalid")
    relevant_currencies = {instrument[:3], instrument[3:6]}
    normalized = []
    seen_event_ids = set()
    for index, raw in enumerate(context.observations):
        if not isinstance(raw, Mapping):
            raise ValueError(f"fundamental_observation_{index}_invalid")
        event_id = raw.get("event_id")
        event_name = raw.get("event_name")
        currency = raw.get("currency")
        importance = raw.get("importance")
        if not all(isinstance(value, str) and value.strip()
                   for value in (event_id, event_name, currency, importance)):
            raise ValueError(f"fundamental_observation_{index}_identity_missing")
        normalized_event_id = event_id.strip()
        if normalized_event_id in seen_event_ids:
            raise ValueError(f"fundamental_observation_{index}_duplicate_event_id")
        seen_event_ids.add(normalized_event_id)
        if currency.upper() not in {"USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "XAU"}:
            raise ValueError(f"fundamental_observation_{index}_currency_invalid")
        if importance.lower() not in {"low", "medium", "high", "unknown"}:
            raise ValueError(f"fundamental_observation_{index}_importance_invalid")
        published = _utc(raw.get("published_at_utc"), f"observation_{index}_published_at")
        event_time = _utc(raw.get("event_time_utc"), f"observation_{index}_event_time")
        age_hours = (as_of - published).total_seconds() / 3600.0
        if age_hours < 0 or age_hours > age_limit:
            raise ValueError(f"fundamental_observation_{index}_stale_or_future")
        values = {}
        for field in ("actual", "forecast", "previous"):
            value = raw.get(field)
            if value is not None:
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(float(value)):
                    raise ValueError(f"fundamental_observation_{index}_{field}_invalid")
                values[field] = float(value)
            else:
                values[field] = None
        if all(value is None for value in values.values()):
            raise ValueError(f"fundamental_observation_{index}_has_no_reported_values")
        if values["actual"] is not None and event_time > as_of:
            raise ValueError(f"fundamental_observation_{index}_actual_before_event_time")
        if currency.upper() not in relevant_currencies:
            continue
        normalized.append({
            "event_id": event_id.strip(),
            "event_name": event_name.strip(),
            "currency": currency.upper(),
            "importance": importance.lower(),
            "published_at_utc": published.isoformat(),
            "event_time_utc": event_time.isoformat(),
            **values,
        })
    if not normalized:
        raise ValueError("fundamental_observations_not_relevant_to_instrument")
    return FundamentalResearchContext(
        source_id=context.source_id.strip(),
        dataset_id=context.dataset_id.strip(),
        observations=tuple(normalized),
        max_age_hours=float(age_limit),
    )


def _macro_fundamental_context(request: ResearchRequest) -> EvidencePacket:
    context = _fundamental_context(request)
    evidence_ids = [_digest({
        "dataset_id": context.dataset_id,
        "observations": context.observations,
    })]
    source_ids = {context.source_id}
    datasets = [context.dataset_id]
    limitations = [
        "operator_supplied_snapshot_only_no_live_calendar_or_macro_feed",
        "actual_forecast_previous_are_recorded_only_when_explicitly_supplied",
        "macro_context_is_not_a_standalone_trade_signal",
        "no_forecast_or_missing_value_imputation",
    ]
    quality_status = "PASS"
    calendar_context = request.calendar_context
    if calendar_context is not None:
        if not isinstance(calendar_context, EconomicCalendarResearchContext):
            raise ValueError("economic_calendar_context_missing_or_invalid")
        accepted_sources = validate_calendar_source_registry(
            calendar_context.calendar, calendar_context.approved_sources,
        )
        # The caller may not silently omit one side of the instrument's
        # economic exposure. Scope the calendar to every supported fiat
        # currency in the requested pair; XAU/crypto assets do not have
        # central-bank release calendars of their own.
        instrument = request.instrument_id.strip().upper()
        if len(instrument) < 6 or not instrument[:6].isalnum():
            raise ValueError("economic_calendar_instrument_identity_invalid")
        supported_fiat = {"USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD"}
        required_currencies = {instrument[:3], instrument[3:6]} & supported_fiat
        supplied_currencies = calendar_context.currencies
        if (not isinstance(supplied_currencies, tuple)
                or any(not isinstance(item, str) or not item.strip()
                       for item in supplied_currencies)):
            raise ValueError("economic_calendar_currency_scope_invalid")
        normalized_currencies = tuple(sorted({item.strip().upper() for item in supplied_currencies}))
        if (not required_currencies
                or set(normalized_currencies) != required_currencies
                or len(normalized_currencies) != len(supplied_currencies)):
            raise ValueError("economic_calendar_currency_scope_must_cover_instrument")
        report = evaluate_event_risk(
            calendar_context.calendar,
            as_of_utc=request.as_of_utc,
            currencies=normalized_currencies,
            max_calendar_age_hours=calendar_context.max_calendar_age_hours,
            max_event_age_hours=calendar_context.max_event_age_hours,
        )
        evidence_ids.append(_digest({
            "calendar_sha256": calendar_context.calendar.raw_sha256,
            "event_risk_report": report,
        }))
        source_ids.update(accepted_sources)
        datasets.append("economic-calendar:" + calendar_context.calendar.raw_sha256)
        limitations.extend((
            "economic_calendar_is_operator_import_only_not_live_or_authenticated",
            "economic_event_windows_are_research_veto_context_not_trade_signals",
            "economic_calendar_disposition:" + report.disposition,
            "economic_calendar_event_count:" + str(len(report.event_risks)),
        ))
        if report.disposition != "NO_ACTIVE_EVENT_WINDOW":
            quality_status = "FAIL"
    return EvidencePacket(
        packet_id=f"{request.request_id}:macro-fundamental-context",
        department_id="D05",
        specialist_role_id="T02",
        stance=Stance.NO_VIEW,
        evidence_ids=tuple(evidence_ids),
        source_ids=tuple(sorted(source_ids)),
        dataset_id="+".join(datasets),
        as_of_utc=request.as_of_utc,
        quality_status=quality_status,
        limitations=tuple(limitations),
    )


def build_fundamental_capabilities() -> tuple[CapabilityBinding, ...]:
    """Register macro/fundamental evidence as a subordinate MGX capability."""
    return (
        CapabilityBinding("macro_fundamental_context", "D05",
                          _macro_fundamental_context),
    )
