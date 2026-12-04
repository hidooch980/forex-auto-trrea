"""Deterministic IANA-timezone trading-session calendar.

This is a schedule evaluator, not an exchange-holiday feed or broker clock.
All evaluation instants must be timezone-aware; UTC is the comparison basis.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class SessionCalendarError(ValueError):
    """Invalid session definition or ambiguous/nonexistent local boundary."""


def _parse_time(value: str) -> time:
    try:
        parsed = time.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise SessionCalendarError("session_time_must_be_iso_local_time") from exc
    if parsed.tzinfo is not None:
        raise SessionCalendarError("session_time_must_not_include_timezone")
    return parsed


def _local_boundary(day: date, clock: time, zone: ZoneInfo, fold: int | None) -> datetime:
    naive = datetime.combine(day, clock)
    candidate0 = naive.replace(tzinfo=zone, fold=0)
    candidate1 = naive.replace(tzinfo=zone, fold=1)
    ambiguous = candidate0.utcoffset() != candidate1.utcoffset()
    if ambiguous and fold is None:
        raise SessionCalendarError("session_boundary_ambiguous_or_nonexistent_for_dst")
    selected_fold = fold if ambiguous else 0
    aware = naive.replace(tzinfo=zone, fold=selected_fold)
    round_trip = aware.astimezone(timezone.utc).astimezone(zone)
    if round_trip.replace(tzinfo=None) != naive or (ambiguous and round_trip.fold != selected_fold):
        raise SessionCalendarError("session_boundary_ambiguous_or_nonexistent_for_dst")
    return aware.astimezone(timezone.utc)


@dataclass(frozen=True)
class SessionDefinition:
    session_id: str
    timezone_name: str
    weekdays: tuple[int, ...]
    open_local: str
    close_local: str
    version: str
    holidays: tuple[str, ...] = ()
    open_fold: int | None = None
    close_fold: int | None = None

    def validate(self) -> None:
        if not self.session_id.strip() or not self.version.strip():
            raise SessionCalendarError("session_id_and_version_required")
        try:
            zone = ZoneInfo(self.timezone_name)
        except (ZoneInfoNotFoundError, TypeError) as exc:
            raise SessionCalendarError("iana_timezone_required") from exc
        if not self.weekdays or len(set(self.weekdays)) != len(self.weekdays):
            raise SessionCalendarError("weekdays_must_be_nonempty_and_unique")
        if any(isinstance(day, bool) or not isinstance(day, int) or day not in range(7) for day in self.weekdays):
            raise SessionCalendarError("weekday_out_of_range")
        if self.open_fold not in (None, 0, 1) or self.close_fold not in (None, 0, 1):
            raise SessionCalendarError("dst_fold_must_be_none_zero_or_one")
        opening, closing = _parse_time(self.open_local), _parse_time(self.close_local)
        try:
            holiday_dates = tuple(date.fromisoformat(item) for item in self.holidays)
        except (TypeError, ValueError) as exc:
            raise SessionCalendarError("holiday_must_be_iso_date") from exc
        if len(set(holiday_dates)) != len(holiday_dates):
            raise SessionCalendarError("duplicate_holiday")
        # Validate representative ordinary dates; DST boundaries are checked
        # at evaluation time for the actual calendar date.
        _local_boundary(date(2026, 1, 5), opening, zone, self.open_fold)
        _local_boundary(date(2026, 1, 5), closing, zone, self.close_fold)

    def is_open(self, as_of: datetime) -> bool:
        self.validate()
        if as_of.tzinfo is None or as_of.utcoffset() is None:
            raise SessionCalendarError("as_of_must_be_timezone_aware")
        zone = ZoneInfo(self.timezone_name)
        instant = as_of.astimezone(timezone.utc)
        local_day = instant.astimezone(zone).date()
        holidays = {date.fromisoformat(item) for item in self.holidays}
        opening = _parse_time(self.open_local)
        closing = _parse_time(self.close_local)
        # Check today and yesterday to support sessions crossing midnight.
        for start_day in (local_day - timedelta(days=1), local_day):
            if start_day.weekday() not in self.weekdays or start_day in holidays:
                continue
            end_day = start_day + timedelta(days=1) if closing <= opening else start_day
            start_utc = _local_boundary(start_day, opening, zone, self.open_fold)
            end_utc = _local_boundary(end_day, closing, zone, self.close_fold)
            if start_utc <= instant < end_utc:
                return True
        return False


@dataclass(frozen=True)
class SessionSnapshot:
    as_of_utc: str
    session_version: str
    open_session_ids: tuple[str, ...]


def evaluate_sessions(definitions: Iterable[SessionDefinition], as_of: datetime) -> SessionSnapshot:
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise SessionCalendarError("as_of_must_be_timezone_aware")
    instant = as_of.astimezone(timezone.utc)
    opened = []
    versions = []
    seen = set()
    for definition in definitions:
        if definition.session_id in seen:
            raise SessionCalendarError("duplicate_session_id")
        seen.add(definition.session_id)
        if definition.is_open(instant):
            opened.append(definition.session_id)
        versions.append((definition.session_id, definition.version))
    version = "|".join(f"{key}:{value}" for key, value in sorted(versions))
    return SessionSnapshot(
        as_of_utc=instant.isoformat().replace("+00:00", "Z"),
        session_version=version,
        open_session_ids=tuple(sorted(opened)),
    )
