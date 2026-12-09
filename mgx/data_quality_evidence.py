"""Fail-closed evidence contracts for DQ-03, DQ-04 and DQ-06.

Offline/manual evidence only. These validators do not fetch feeds, authenticate
publishers, infer broker specifications, or grant trading authority.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import re
from typing import Iterable, Mapping
from urllib.parse import urlsplit

from mgx.economic_calendar import EconomicCalendar
from mgx.session_calendar import SessionCalendarError, SessionDefinition


class EvidenceContractError(ValueError):
    """Invalid or insufficient operator/publisher/broker evidence."""


def _required(value: str, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise EvidenceContractError(field + "_required")
    return value.strip()


def _utc(value: str, field: str) -> datetime:
    raw = _required(value, field)
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise EvidenceContractError(field + "_invalid_datetime") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise EvidenceContractError(field + "_must_be_timezone_aware")
    return parsed.astimezone(timezone.utc)


def _https_reference(value: str, field: str) -> str:
    raw = _required(value, field)
    parsed = urlsplit(raw)
    if (parsed.scheme.lower() != "https" or not parsed.hostname
            or parsed.username or parsed.password or parsed.port not in (None, 443)):
        raise EvidenceContractError(field + "_must_be_https_reference")
    return raw


class MaintenanceStatus(str, Enum):
    KNOWN = "KNOWN"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class MaintenanceWindow:
    start_utc: str
    end_utc: str

    def validate(self) -> None:
        start, end = _utc(self.start_utc, "maintenance_start_utc"), _utc(self.end_utc, "maintenance_end_utc")
        if end <= start:
            raise EvidenceContractError("maintenance_window_must_be_nonempty")


@dataclass(frozen=True)
class CoverageManifest:
    manifest_id: str
    broker_server_id: str
    symbol: str
    timeframe: str
    effective_from_utc: str
    effective_until_utc: str
    timezone_name: str
    session_definition_version: str
    session_windows: tuple[SessionDefinition, ...]
    holiday_dates: tuple[str, ...]
    holiday_evidence_refs: tuple[str, ...]
    maintenance_status: MaintenanceStatus
    maintenance_windows: tuple[MaintenanceWindow, ...]
    expected_bar_cadence_seconds: int
    coverage_owner: str
    declared_at_utc: str
    broker_schedule_evidence_refs: tuple[str, ...]
    review_status: str = "UNVERIFIED"
    reviewed_by: str | None = None
    reviewed_at_utc: str | None = None

    def validate(self) -> str:
        for field in ("manifest_id", "broker_server_id", "symbol", "timeframe",
                      "timezone_name", "session_definition_version", "coverage_owner"):
            _required(getattr(self, field), field)
        if self.timeframe not in {"M5", "M15", "M30", "H1", "H4", "D1", "W1"}:
            raise EvidenceContractError("timeframe_unsupported")
        cadence = {"M5": 300, "M15": 900, "M30": 1800, "H1": 3600,
                   "H4": 14400, "D1": 86400, "W1": 604800}[self.timeframe]
        if (isinstance(self.expected_bar_cadence_seconds, bool)
                or self.expected_bar_cadence_seconds != cadence):
            raise EvidenceContractError("expected_bar_cadence_does_not_match_timeframe")
        start, end = _utc(self.effective_from_utc, "effective_from_utc"), _utc(self.effective_until_utc, "effective_until_utc")
        declared = _utc(self.declared_at_utc, "declared_at_utc")
        if end <= start or declared < start:
            raise EvidenceContractError("coverage_effective_interval_invalid")
        if not isinstance(self.session_windows, tuple) or not self.session_windows:
            raise EvidenceContractError("session_windows_required")
        for session in self.session_windows:
            if not isinstance(session, SessionDefinition):
                raise EvidenceContractError("session_definition_invalid")
            try:
                session.validate()
            except SessionCalendarError as exc:
                raise EvidenceContractError("session_definition_invalid:" + str(exc)) from exc
            if session.timezone_name != self.timezone_name or session.version != self.session_definition_version:
                raise EvidenceContractError("session_timezone_or_version_mismatch")
        if len(set(self.holiday_dates)) != len(self.holiday_dates):
            raise EvidenceContractError("duplicate_holiday_date")
        for day in self.holiday_dates:
            try:
                if datetime.strptime(day, "%Y-%m-%d").strftime("%Y-%m-%d") != day:
                    raise ValueError
            except (TypeError, ValueError) as exc:
                raise EvidenceContractError("holiday_date_must_be_yyyy_mm_dd") from exc
        if self.holiday_dates and not self.holiday_evidence_refs:
            raise EvidenceContractError("holiday_evidence_required")
        if not isinstance(self.maintenance_status, MaintenanceStatus):
            raise EvidenceContractError("maintenance_status_invalid")
        if self.maintenance_status == MaintenanceStatus.UNKNOWN and self.maintenance_windows:
            raise EvidenceContractError("unknown_maintenance_cannot_have_windows")
        if self.maintenance_status == MaintenanceStatus.KNOWN and not self.maintenance_windows:
            raise EvidenceContractError("known_maintenance_requires_windows")
        for window in self.maintenance_windows:
            window.validate()
        if not self.broker_schedule_evidence_refs:
            raise EvidenceContractError("broker_schedule_evidence_required")
        if self.review_status not in {"UNVERIFIED", "REVIEWED"}:
            raise EvidenceContractError("coverage_review_status_invalid")
        if self.review_status == "REVIEWED":
            if self.maintenance_status != MaintenanceStatus.KNOWN:
                raise EvidenceContractError("reviewed_coverage_requires_known_maintenance")
            if not self.holiday_evidence_refs:
                raise EvidenceContractError("reviewed_holiday_calendar_evidence_required")
            _required(self.reviewed_by or "", "coverage_reviewed_by")
            reviewed_at = _utc(self.reviewed_at_utc or "", "coverage_reviewed_at_utc")
            if reviewed_at < declared:
                raise EvidenceContractError("coverage_review_precedes_declaration")
            return "BROKER_SCHEDULE_AND_HOLIDAYS_REVIEWED"
        return "OPERATOR_DECLARED_UNVERIFIED"


    def is_covered(self, as_of_utc: str) -> bool:
        """Evaluate declared coverage; unknown maintenance/holidays fail closed."""
        if self.validate() != "BROKER_SCHEDULE_AND_HOLIDAYS_REVIEWED":
            return False
        instant = _utc(as_of_utc, "as_of_utc")
        reviewed_at = _utc(self.reviewed_at_utc or "", "coverage_reviewed_at_utc")
        if reviewed_at > instant:
            raise EvidenceContractError("coverage_review_after_evaluation_time")
        if not (_utc(self.effective_from_utc, "effective_from_utc") <= instant
                < _utc(self.effective_until_utc, "effective_until_utc")):
            return False
        from zoneinfo import ZoneInfo
        local_day = instant.astimezone(ZoneInfo(self.timezone_name)).date().isoformat()
        if local_day in self.holiday_dates:
            return False
        if self.maintenance_status != MaintenanceStatus.KNOWN:
            return False
        if any(_utc(w.start_utc, "maintenance_start_utc") <= instant < _utc(w.end_utc, "maintenance_end_utc")
               for w in self.maintenance_windows):
            return False
        return any(session.is_open(instant) for session in self.session_windows)


class CompletenessReview(str, Enum):
    NOT_REVIEWED = "NOT_REVIEWED"
    MATCHED_TO_PUBLISHER = "MATCHED_TO_PUBLISHER"
    INCOMPLETE_OR_CONFLICTED = "INCOMPLETE_OR_CONFLICTED"


@dataclass(frozen=True)
class CalendarSnapshotEnvelope:
    snapshot_id: str
    source_id: str
    publisher_name: str
    publisher_snapshot_version: str
    publisher_published_at_utc: str
    captured_at_utc: str
    source_url: str
    raw_sha256: str
    reported_period_start_utc: str
    reported_period_end_utc: str
    expected_event_count: int | None
    imported_event_count: int
    pagination_or_page_count: str
    revision_reference: str
    capture_method: str
    operator_id: str
    completeness_review: CompletenessReview
    review_evidence_ref: str | None = None
    reviewed_by: str | None = None
    reviewed_at_utc: str | None = None

    def validate_against(self, calendar: EconomicCalendar) -> str:
        for field in ("snapshot_id", "source_id", "publisher_name", "publisher_snapshot_version",
                      "publisher_published_at_utc", "pagination_or_page_count", "revision_reference",
                      "capture_method", "operator_id"):
            _required(getattr(self, field), field)
        if self.capture_method not in {"MANUAL_DOWNLOAD", "MANUAL_TRANSCRIPTION"}:
            raise EvidenceContractError("capture_method_invalid")
        _https_reference(self.source_url, "source_url")
        if not re.fullmatch(r"[a-fA-F0-9]{64}", self.raw_sha256):
            raise EvidenceContractError("raw_sha256_invalid")
        if self.raw_sha256.lower() != calendar.raw_sha256.lower():
            raise EvidenceContractError("snapshot_hash_does_not_match_imported_bytes")
        if self.source_id not in {event.source_id for event in calendar.events}:
            raise EvidenceContractError("snapshot_source_id_mismatch")
        start, end = _utc(self.reported_period_start_utc, "reported_period_start_utc"), _utc(self.reported_period_end_utc, "reported_period_end_utc")
        captured = _utc(self.captured_at_utc, "captured_at_utc")
        imported_at = _utc(calendar.imported_at_utc, "calendar_imported_at_utc")
        if end <= start or captured > imported_at:
            raise EvidenceContractError("snapshot_period_or_capture_time_invalid")
        if self.publisher_published_at_utc != "UNKNOWN":
            published_at = _utc(self.publisher_published_at_utc, "publisher_published_at_utc")
            if published_at > captured:
                raise EvidenceContractError("publisher_publication_after_capture")
        for event in calendar.events:
            event_time = _utc(event.release_at_utc, "event_release_at_utc")
            if not (start <= event_time <= end):
                raise EvidenceContractError("event_outside_reported_snapshot_period")
            if event.source_url != self.source_url:
                raise EvidenceContractError("snapshot_source_url_mismatch")
        if isinstance(self.imported_event_count, bool) or self.imported_event_count != calendar.event_count:
            raise EvidenceContractError("imported_event_count_mismatch")
        if self.expected_event_count is not None:
            if isinstance(self.expected_event_count, bool) or self.expected_event_count < 0:
                raise EvidenceContractError("expected_event_count_invalid")
            if self.expected_event_count != self.imported_event_count:
                raise EvidenceContractError("publisher_event_count_mismatch")
        if not isinstance(self.completeness_review, CompletenessReview):
            raise EvidenceContractError("completeness_review_invalid")
        if self.completeness_review == CompletenessReview.MATCHED_TO_PUBLISHER:
            _required(self.review_evidence_ref or "", "review_evidence_ref")
            _required(self.reviewed_by or "", "reviewed_by")
            _utc(self.reviewed_at_utc or "", "reviewed_at_utc")
            return "MANUALLY_MATCHED_TO_PUBLISHER"
        return "CALENDAR_COMPLETENESS_UNKNOWN"


class CurrencyCodeType(str, Enum):
    ISO4217_CURRENCY = "ISO4217_CURRENCY"
    METAL_CODE = "METAL_CODE"


@dataclass(frozen=True)
class CurrencyDefinition:
    code: str
    code_type: CurrencyCodeType
    display_name: str
    authority_reference: str
    review_status: str


class CurrencyRegistry:
    """Explicit, versioned subset; no built-in claim of complete ISO coverage."""

    def __init__(self, version: str, entries: Iterable[CurrencyDefinition] = ()) -> None:
        self.version = _required(version, "registry_version")
        self._entries: dict[str, CurrencyDefinition] = {}
        for entry in entries:
            self.register(entry)

    def register(self, entry: CurrencyDefinition) -> None:
        code = _required(entry.code, "currency_code").upper()
        if not isinstance(entry.code_type, CurrencyCodeType):
            raise EvidenceContractError("currency_code_type_invalid")
        pattern = r"[A-Z]{3}" if entry.code_type == CurrencyCodeType.ISO4217_CURRENCY else r"X[A-Z0-9]{2}"
        if not re.fullmatch(pattern, code):
            raise EvidenceContractError("currency_code_format_invalid")
        _required(entry.display_name, "currency_display_name")
        _https_reference(entry.authority_reference, "authority_reference")
        if entry.review_status not in {"UNVERIFIED", "REVIEWED", "REJECTED"}:
            raise EvidenceContractError("currency_review_status_invalid")
        if code in self._entries:
            raise EvidenceContractError("currency_code_duplicate")
        self._entries[code] = entry

    def require_reviewed(self, code: str) -> CurrencyDefinition:
        entry = self._entries.get(_required(code, "currency_code").upper())
        if entry is None or entry.review_status != "REVIEWED":
            raise EvidenceContractError("currency_unknown_or_unreviewed")
        return entry


@dataclass(frozen=True)
class InstrumentIdentity:
    instrument_id: str
    instrument_type: str
    canonical_symbol: str
    base_code: str
    quote_code: str
    registry_version: str
    authority_reference: str
    review_status: str


@dataclass(frozen=True)
class BrokerSymbolAlias:
    broker_server_id: str
    exact_broker_symbol: str
    instrument_id: str
    broker_contract_spec_reference: str | None
    observed_at_utc: str
    operator_id: str
    mapping_status: str


class InstrumentIdentityRegistry:
    def __init__(self, version: str, currencies: CurrencyRegistry) -> None:
        self.version = _required(version, "registry_version")
        self.currencies = currencies
        self._instruments: dict[str, InstrumentIdentity] = {}
        self._aliases: dict[tuple[str, str], BrokerSymbolAlias] = {}

    def register_instrument(self, item: InstrumentIdentity) -> None:
        _required(item.instrument_id, "instrument_id")
        _required(item.instrument_type, "instrument_type")
        _required(item.canonical_symbol, "canonical_symbol")
        if item.registry_version != self.version:
            raise EvidenceContractError("instrument_registry_version_mismatch")
        if item.instrument_type == "FX_SPOT":
            if item.base_code == item.quote_code:
                raise EvidenceContractError("base_and_quote_must_differ")
            self.currencies.require_reviewed(item.base_code)
            self.currencies.require_reviewed(item.quote_code)
        _https_reference(item.authority_reference, "instrument_authority_reference")
        if item.review_status not in {"UNVERIFIED", "REVIEWED", "REJECTED"}:
            raise EvidenceContractError("instrument_review_status_invalid")
        if item.instrument_id in self._instruments:
            raise EvidenceContractError("instrument_id_duplicate")
        self._instruments[item.instrument_id] = item

    def register_alias(self, alias: BrokerSymbolAlias) -> None:
        _required(alias.broker_server_id, "broker_server_id")
        _required(alias.exact_broker_symbol, "exact_broker_symbol")
        _required(alias.operator_id, "operator_id")
        _utc(alias.observed_at_utc, "observed_at_utc")
        item = self._instruments.get(alias.instrument_id)
        if item is None:
            raise EvidenceContractError("alias_instrument_unknown")
        if alias.mapping_status not in {"UNVERIFIED", "REVIEWED", "REJECTED"}:
            raise EvidenceContractError("alias_mapping_status_invalid")
        if alias.mapping_status == "REVIEWED":
            _https_reference(alias.broker_contract_spec_reference or "", "broker_contract_spec_reference")
            if item.review_status != "REVIEWED":
                raise EvidenceContractError("alias_cannot_be_reviewed_against_unreviewed_instrument")
        key = (alias.broker_server_id, alias.exact_broker_symbol)
        if key in self._aliases:
            raise EvidenceContractError("broker_symbol_alias_duplicate")
        self._aliases[key] = alias

    def resolve_reviewed_alias(self, broker_server_id: str, exact_broker_symbol: str) -> InstrumentIdentity:
        alias = self._aliases.get((broker_server_id, exact_broker_symbol))
        if alias is None or alias.mapping_status != "REVIEWED":
            raise EvidenceContractError("instrument_mapping_unknown_or_unreviewed")
        return self._instruments[alias.instrument_id]



def resolve_reviewed_broker_instrument(
    registry,
    currencies: CurrencyRegistry,
    *,
    venue_id: str,
    market_scope: str,
    exact_broker_symbol: str,
):
    """Bridge DQ-06 to the canonical InstrumentRegistry without symbol guessing."""
    from mgx.instrument_registry import InstrumentRegistry, InstrumentStatus
    if not isinstance(registry, InstrumentRegistry):
        raise EvidenceContractError("canonical_instrument_registry_required")
    if not isinstance(currencies, CurrencyRegistry):
        raise EvidenceContractError("reviewed_currency_registry_required")
    _required(venue_id, "venue_id")
    _required(market_scope, "market_scope")
    _required(exact_broker_symbol, "exact_broker_symbol")
    try:
        instrument = registry.resolve(
            venue_id=venue_id,
            market_scope=market_scope,
            broker_symbol=exact_broker_symbol,
        )
    except Exception as exc:
        raise EvidenceContractError("instrument_mapping_unknown_or_unreviewed") from exc
    if instrument.status != InstrumentStatus.ACTIVE:
        raise EvidenceContractError("instrument_contract_not_active")
    if instrument.asset_class.upper() == "FX":
        currencies.require_reviewed(instrument.base_currency)
        currencies.require_reviewed(instrument.quote_currency)
    return instrument
