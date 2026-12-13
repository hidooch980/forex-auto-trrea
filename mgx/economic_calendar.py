"""Offline economic-calendar intake and deterministic event-risk windows.

The module consumes operator-supplied CSV from reviewed publishers. It does
not fetch feeds, infer event values, forecast price moves, or authorize trades.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import csv
import hashlib
import io
import re
from urllib.parse import urlsplit
from typing import Iterable, Mapping, Sequence

SCHEMA_VERSION = "MGX_ECONOMIC_CALENDAR_V1"
SOURCE_ID = "MGX_ECONOMIC_CALENDAR_OPERATOR_IMPORT"
MAX_EVENTS = 20_000
IMPACTS = {"LOW", "MEDIUM", "HIGH", "CRITICAL"}
STATUSES = {"SCHEDULED", "RELEASED", "CANCELLED", "RESCHEDULED"}
REQUIRED_COLUMNS = (
    "event_id", "source_id", "source_name", "source_url", "country",
    "currency", "event_name", "impact", "release_at_utc", "status",
    "observed_at_utc",
)
OPTIONAL_COLUMNS = (
    "previous", "forecast", "actual", "unit", "revision",
)


class EconomicCalendarError(ValueError):
    """Invalid calendar row, provenance, or risk-evaluation input."""


@dataclass(frozen=True)
class EconomicEvent:
    event_id: str
    source_id: str
    source_name: str
    source_url: str
    country: str
    currencies: tuple[str, ...]
    event_name: str
    impact: str
    release_at_utc: str
    status: str
    observed_at_utc: str
    previous: str | None
    forecast: str | None
    actual: str | None
    unit: str
    revision: str

    @property
    def surprise(self) -> str | None:
        """Actual minus forecast in the publisher-supplied unit; no normalization."""
        if self.actual is None or self.forecast is None:
            return None
        return format(Decimal(self.actual) - Decimal(self.forecast), "f")

    @property
    def surprise_direction(self) -> str:
        value = self.surprise
        if value is None:
            return "UNAVAILABLE"
        amount = Decimal(value)
        return "ABOVE_FORECAST" if amount > 0 else "BELOW_FORECAST" if amount < 0 else "IN_LINE"


@dataclass(frozen=True)
class EconomicCalendar:
    events: tuple[EconomicEvent, ...]
    raw_sha256: str
    imported_at_utc: str
    event_count: int
    provenance_status: str = "UNVERIFIED_IMPORT"
    trade_signal: str = "NO_TRADE"
    execution_allowed: bool = False


@dataclass(frozen=True)
class EventRisk:
    event_id: str
    event_name: str
    impact: str
    release_at_utc: str
    minutes_to_release: float
    affected_currencies: tuple[str, ...]
    disposition: str
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class CalendarRiskReport:
    as_of_utc: str
    event_risks: tuple[EventRisk, ...]
    high_impact_active: bool
    disposition: str
    trade_signal: str = "NO_TRADE"
    execution_allowed: bool = False


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise EconomicCalendarError(field + "_required")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise EconomicCalendarError(field + "_invalid_iso_datetime") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise EconomicCalendarError(field + "_must_be_timezone_aware")
    return parsed.astimezone(timezone.utc)


def _decimal(value: str, field: str) -> str | None:
    if value is None or not value.strip():
        return None
    try:
        number = Decimal(value.strip())
    except (InvalidOperation, AttributeError) as exc:
        raise EconomicCalendarError(field + "_must_be_decimal") from exc
    if not number.is_finite():
        raise EconomicCalendarError(field + "_must_be_finite") 
    return format(number, "f")


def _currencies(value: str) -> tuple[str, ...]:
    values = tuple(sorted({item.strip().upper() for item in value.split(";") if item.strip()}))
    if not values or any(re.fullmatch(r"[A-Z0-9]{3,8}", item) is None for item in values):
        raise EconomicCalendarError("currency_must_be_semicolon_separated_codes")
    return values


def _required(row: dict[str, str], field: str) -> str:
    value = row.get(field)
    if not isinstance(value, str) or not value.strip():
        raise EconomicCalendarError(field + "_required")
    return value.strip()


def _parse_row(row: dict[str, str]) -> EconomicEvent:
    event_id = _required(row, "event_id")
    source_id = _required(row, "source_id")
    source_name = _required(row, "source_name")
    source_url = _required(row, "source_url")
    if not source_url.startswith("https://"):
        raise EconomicCalendarError("source_url_must_be_https")
    country = _required(row, "country").upper()
    if country != "GLOBAL" and re.fullmatch(r"[A-Z]{2}", country) is None:
        raise EconomicCalendarError("country_must_be_iso2_or_GLOBAL")
    impact = _required(row, "impact").upper()
    if impact not in IMPACTS:
        raise EconomicCalendarError("impact_invalid")
    status = _required(row, "status").upper()
    if status not in STATUSES:
        raise EconomicCalendarError("status_invalid")
    release = _utc(_required(row, "release_at_utc"), "release_at_utc")
    observed = _utc(_required(row, "observed_at_utc"), "observed_at_utc")
    previous = _decimal(row.get("previous", ""), "previous")
    forecast = _decimal(row.get("forecast", ""), "forecast")
    actual = _decimal(row.get("actual", ""), "actual")
    if status != "RELEASED" and actual is not None:
        raise EconomicCalendarError("actual_value_requires_released_status")
    if status == "RELEASED" and observed < release:
        raise EconomicCalendarError("released_event_observed_before_release_time")
    return EconomicEvent(
        event_id=event_id, source_id=source_id, source_name=source_name,
        source_url=source_url, country=country,
        currencies=_currencies(_required(row, "currency")),
        event_name=_required(row, "event_name"), impact=impact,
        release_at_utc=release.isoformat().replace("+00:00", "Z"),
        status=status,
        observed_at_utc=observed.isoformat().replace("+00:00", "Z"),
        previous=previous, forecast=forecast, actual=actual,
        unit=(row.get("unit") or "").strip()[:40],
        revision=(row.get("revision") or "").strip()[:80],
    )


def validate_calendar_source_registry(
    calendar: EconomicCalendar,
    approved_sources: Mapping[str, Sequence[str]],
) -> tuple[str, ...]:
    """Validate manually reviewed source-ID to exact-host mappings.

    This is an operator governance check, not publisher authentication. It
    never promotes an import beyond UNVERIFIED_IMPORT.
    """
    if not isinstance(calendar, EconomicCalendar):
        raise EconomicCalendarError("calendar_required")
    if not isinstance(approved_sources, Mapping) or not approved_sources:
        raise EconomicCalendarError("approved_source_registry_required")
    failures = []
    for event in calendar.events:
        allowed_hosts = approved_sources.get(event.source_id)
        parsed = urlsplit(event.source_url)
        host = (parsed.hostname or "").lower().rstrip(".")
        if (not allowed_hosts or parsed.scheme.lower() != "https"
                or not host or parsed.username or parsed.password
                or parsed.port not in (None, 443)
                or host not in {str(item).lower().rstrip(".") for item in allowed_hosts}):
            failures.append(event.event_id)
    if failures:
        raise EconomicCalendarError(
            "calendar_source_registry_mismatch:" + ",".join(sorted(failures))
        )
    return tuple(sorted({event.source_id for event in calendar.events}))


def import_economic_calendar_csv(
    content: str | bytes, *, imported_at_utc: str,
) -> EconomicCalendar:
    """Parse an operator-provided CSV; retain source provenance and fail closed."""
    imported = _utc(imported_at_utc, "imported_at_utc")
    if isinstance(content, bytes):
        try:
            raw = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise EconomicCalendarError("csv_must_be_utf8") from exc
        raw_bytes = content
    elif isinstance(content, str):
        raw = content.lstrip("\ufeff")
        raw_bytes = content.encode("utf-8")
    else:
        raise EconomicCalendarError("csv_must_be_text_or_bytes")
    if not raw.strip():
        raise EconomicCalendarError("csv_empty")
    reader = csv.DictReader(io.StringIO(raw, newline=""))
    if reader.fieldnames is None or len(reader.fieldnames) != len(set(reader.fieldnames)):
        raise EconomicCalendarError("csv_header_missing_or_duplicate")
    if set(REQUIRED_COLUMNS) - set(reader.fieldnames):
        raise EconomicCalendarError("csv_required_columns_missing")
    if set(reader.fieldnames) - set(REQUIRED_COLUMNS) - set(OPTIONAL_COLUMNS):
        raise EconomicCalendarError("csv_unknown_columns")
    events = []
    seen = set()
    for row_number, row in enumerate(reader, start=2):
        if row is None or None in row:
            raise EconomicCalendarError("csv_row_shape_invalid_at_" + str(row_number))
        event = _parse_row(row)
        if _utc(event.observed_at_utc, "observed_at_utc") > imported:
            raise EconomicCalendarError("observed_at_after_import_time")
        if event.status == "RESCHEDULED" and not event.revision:
            raise EconomicCalendarError("rescheduled_event_requires_revision")
        if event.event_id in seen:
            raise EconomicCalendarError("duplicate_event_id")
        seen.add(event.event_id)
        events.append(event)
        if len(events) > MAX_EVENTS:
            raise EconomicCalendarError("event_limit_exceeded")
    if not events:
        raise EconomicCalendarError("calendar_has_no_events")
    return EconomicCalendar(
        events=tuple(events),
        raw_sha256=hashlib.sha256(raw_bytes).hexdigest(),
        imported_at_utc=imported.isoformat().replace("+00:00", "Z"),
        event_count=len(events),
    )


def evaluate_event_risk(
    calendar: EconomicCalendar, *, as_of_utc: str,
    currencies: Iterable[str] = (),
    high_impact_minutes_before: int = 60,
    high_impact_minutes_after: int = 30,
    medium_impact_minutes_before: int = 15,
    medium_impact_minutes_after: int = 10,
    max_calendar_age_hours: int = 72,
    max_event_age_hours: int = 72,
) -> CalendarRiskReport:
    """Evaluate explicit event windows; this is a conservative research veto only."""
    if not isinstance(calendar, EconomicCalendar):
        raise EconomicCalendarError("calendar_required")
    if (calendar.provenance_status != "UNVERIFIED_IMPORT"
            or calendar.trade_signal != "NO_TRADE"
            or calendar.execution_allowed is not False):
        raise EconomicCalendarError("unsafe_calendar_state")
    windows = (
        high_impact_minutes_before, high_impact_minutes_after,
        medium_impact_minutes_before, medium_impact_minutes_after,
    )
    if any(isinstance(x, bool) or not isinstance(x, int) or x < 0 or x > 10080 for x in windows):
        raise EconomicCalendarError("risk_windows_must_be_integer_minutes_0_to_10080")
    instant = _utc(as_of_utc, "as_of_utc")
    if (isinstance(max_calendar_age_hours, bool) or not isinstance(max_calendar_age_hours, int)
            or max_calendar_age_hours <= 0 or max_calendar_age_hours > 24 * 365):
        raise EconomicCalendarError("max_calendar_age_hours_invalid")
    imported = _utc(calendar.imported_at_utc, "imported_at_utc")
    if imported > instant:
        raise EconomicCalendarError("calendar_import_time_is_in_future")
    if instant - imported > timedelta(hours=max_calendar_age_hours):
        return CalendarRiskReport(
            as_of_utc=instant.isoformat().replace("+00:00", "Z"),
            event_risks=(), high_impact_active=True,
            disposition="WAIT_CALENDAR_STALE",
        )
    if (isinstance(max_event_age_hours, bool) or not isinstance(max_event_age_hours, int)
            or max_event_age_hours <= 0 or max_event_age_hours > 24 * 365):
        raise EconomicCalendarError("max_event_age_hours_invalid")
    requested = {str(item).strip().upper() for item in currencies}
    if any(re.fullmatch(r"[A-Z0-9]{3,8}", item) is None for item in requested):
        raise EconomicCalendarError("requested_currency_invalid")
    risks = []
    high_active = False
    medium_active = False
    for event in calendar.events:
        if event.status == "CANCELLED":
            continue
        if requested and not requested.intersection(event.currencies):
            continue
        release = _utc(event.release_at_utc, "release_at_utc")
        delta = (release - instant).total_seconds() / 60.0
        if event.status in {"SCHEDULED", "RESCHEDULED"}:
            observed = _utc(event.observed_at_utc, "observed_at_utc")
            if instant - observed > timedelta(hours=max_event_age_hours):
                risks.append(EventRisk(
                    event_id=event.event_id, event_name=event.event_name,
                    impact=event.impact, release_at_utc=event.release_at_utc,
                    minutes_to_release=delta,
                    affected_currencies=event.currencies,
                    disposition="WAIT_EVENT_STATUS_STALE",
                    reasons=("event_observation_is_stale",),
                ))
                high_active = True
                continue
        if event.impact in {"HIGH", "CRITICAL"}:
            before, after = high_impact_minutes_before, high_impact_minutes_after
        elif event.impact == "MEDIUM":
            before, after = medium_impact_minutes_before, medium_impact_minutes_after
        else:
            before, after = 0, 0
        if event.status in {"SCHEDULED", "RESCHEDULED"} and delta < -after:
            risks.append(EventRisk(
                event_id=event.event_id, event_name=event.event_name,
                impact=event.impact, release_at_utc=event.release_at_utc,
                minutes_to_release=delta,
                affected_currencies=event.currencies,
                disposition="WAIT_EVENT_STATUS_STALE",
                reasons=("scheduled_event_timestamp_is_past_post_release_window",),
            ))
            high_active = True
            continue
        if -after <= delta <= before and event.impact in {"HIGH", "CRITICAL"}:
            disposition = "HIGH_IMPACT_EVENT_WINDOW"
            reasons = ("high_impact_event_inside_configured_window",)
            high_active = True
        elif -after <= delta <= before and event.impact == "MEDIUM":
            disposition = "MEDIUM_IMPACT_EVENT_WINDOW"
            reasons = ("medium_impact_event_inside_configured_window",)
            medium_active = True
        else:
            continue
        risks.append(EventRisk(
            event_id=event.event_id, event_name=event.event_name,
            impact=event.impact, release_at_utc=event.release_at_utc,
            minutes_to_release=delta, affected_currencies=event.currencies,
            disposition=disposition, reasons=reasons,
        ))
    risks.sort(key=lambda item: (item.minutes_to_release, item.event_id))
    stale_event = any(item.disposition == "WAIT_EVENT_STATUS_STALE" for item in risks)
    disposition = (
        "WAIT_EVENT_STATUS_STALE" if stale_event else
        "WAIT_HIGH_IMPACT_EVENT" if high_active else
        "CAUTION_MEDIUM_IMPACT_EVENT" if medium_active else
        "NO_ACTIVE_EVENT_WINDOW"
    )
    return CalendarRiskReport(
        as_of_utc=instant.isoformat().replace("+00:00", "Z"),
        event_risks=tuple(risks), high_impact_active=high_active,
        disposition=disposition,
    )
