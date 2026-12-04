"""Canonical instrument registry and point-in-time historical replay.

Offline contracts only: no symbols or venues are invented, no market feed is
connected, and replay cannot grant trading authority.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
from enum import Enum
import hashlib
import json
import re
from typing import Iterable, Mapping

from mgx.gfimac import (
    DataRecord, FreshnessPolicy, GFIMACError, SourceRegistry,
    _canonical, _utc, fuse_evidence,
)


class InstrumentStatus(str, Enum):
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    DELISTED = "DELISTED"
    UNVERIFIED = "UNVERIFIED"


def _positive_decimal(value: str, field: str) -> Decimal:
    if not isinstance(value, str) or not value.strip():
        raise GFIMACError(f"{field}_required_as_decimal_string")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise GFIMACError(f"{field}_invalid_decimal") from exc
    if not number.is_finite() or number <= 0:
        raise GFIMACError(f"{field}_must_be_finite_positive")
    return number


@dataclass(frozen=True)
class InstrumentContract:
    instrument_id: str
    asset_class: str
    instrument_type: str
    venue_id: str
    market_scope: str
    broker_symbol: str
    base_currency: str
    quote_currency: str
    price_increment: str
    pip_size: str
    contract_size: str
    lot_minimum: str
    lot_maximum: str
    lot_step: str
    quote_unit: str
    venue_timezone: str
    session_calendar_id: str
    contract_version: str
    status: InstrumentStatus = InstrumentStatus.UNVERIFIED

    def validate(self) -> None:
        required = (
            "instrument_id", "asset_class", "instrument_type", "venue_id",
            "market_scope", "broker_symbol", "quote_unit", "venue_timezone",
            "session_calendar_id", "contract_version",
        )
        for field in required:
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip():
                raise GFIMACError(f"{field}_required")
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9._:-]{1,63}", self.instrument_id):
            raise GFIMACError("instrument_id_must_be_canonical_uppercase")
        if not isinstance(self.status, InstrumentStatus):
            raise GFIMACError("instrument_status_must_use_supported_enum")
        for field in ("price_increment", "pip_size", "contract_size", "lot_minimum", "lot_maximum", "lot_step"):
            _positive_decimal(getattr(self, field), field)
        if Decimal(self.lot_minimum) > Decimal(self.lot_maximum):
            raise GFIMACError("lot_minimum_exceeds_lot_maximum")
        if Decimal(self.lot_minimum) > Decimal(self.lot_step) * Decimal(self.lot_maximum) / Decimal(self.lot_step):
            raise GFIMACError("invalid_lot_bounds")
        if self.base_currency and self.quote_currency and self.base_currency == self.quote_currency:
            raise GFIMACError("base_and_quote_currency_must_differ")


class InstrumentRegistry:
    """Versioned-by-contract catalogue; duplicate IDs and venue mappings fail closed."""

    def __init__(self, instruments: Iterable[InstrumentContract] = ()) -> None:
        self._by_id: dict[str, InstrumentContract] = {}
        self._venue_symbols: dict[tuple[str, str, str], str] = {}
        for instrument in instruments:
            self.register(instrument)

    def register(self, instrument: InstrumentContract) -> None:
        instrument.validate()
        if instrument.instrument_id in self._by_id:
            raise GFIMACError("instrument_id_already_registered")
        mapping = (instrument.venue_id, instrument.market_scope, instrument.broker_symbol)
        if mapping in self._venue_symbols:
            raise GFIMACError("venue_market_broker_symbol_mapping_already_registered")
        self._by_id[instrument.instrument_id] = instrument
        self._venue_symbols[mapping] = instrument.instrument_id

    def get(self, instrument_id: str) -> InstrumentContract:
        try:
            return self._by_id[instrument_id]
        except KeyError as exc:
            raise GFIMACError("instrument_not_registered") from exc

    def resolve(self, *, venue_id: str, market_scope: str, broker_symbol: str) -> InstrumentContract:
        key = (venue_id, market_scope, broker_symbol)
        try:
            return self._by_id[self._venue_symbols[key]]
        except KeyError as exc:
            raise GFIMACError("instrument_mapping_not_registered") from exc

    def snapshot(self) -> tuple[InstrumentContract, ...]:
        return tuple(self._by_id[key] for key in sorted(self._by_id))

    @property
    def snapshot_hash(self) -> str:
        payload = [
            {**asdict(item), "status": item.status.value}
            for item in self.snapshot()
        ]
        return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ReplaySnapshot:
    as_of_utc: str
    eligible_record_ids: tuple[str, ...]
    evidence_status: str
    evidence_hash: str
    snapshot_hash: str


def replay_as_of(
    records: Iterable[DataRecord],
    *,
    as_of_utc: str,
    policies: Mapping[str, FreshnessPolicy],
    sources: SourceRegistry,
    source_health_by_id: Mapping[str, str] | None = None,
    require_source_health: bool = True,
) -> ReplaySnapshot:
    """Rebuild evidence using only records fully available at the requested time.

    Both event and receive/processing timestamps must be <= as_of. This prevents
    late-arriving or future data from leaking into historical decisions.
    """
    as_of = _utc(as_of_utc, "as_of_utc")
    rows = tuple(records)
    eligible = tuple(sorted(
        (
            row for row in rows
            if _utc(row.event_time_utc, "event_time_utc") <= as_of
            and _utc(row.receive_time_utc, "receive_time_utc") <= as_of
            and _utc(row.processing_time_utc, "processing_time_utc") <= as_of
        ),
        key=lambda row: (_utc(row.event_time_utc, "event_time_utc"), row.record_id),
    ))
    fused = fuse_evidence(
        eligible, policies=policies, as_of_utc=as_of_utc,
        source_registry=sources,
        source_health_by_id=source_health_by_id,
        require_source_health=require_source_health,
    )
    ids = tuple(row.record_id for row in eligible)
    payload = {
        "as_of_utc": as_of_utc,
        "eligible_record_ids": ids,
        "evidence_status": fused.status,
        "evidence_hash": fused.evidence_hash,
    }
    digest = hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()
    return ReplaySnapshot(as_of_utc, ids, fused.status, fused.evidence_hash, digest)
