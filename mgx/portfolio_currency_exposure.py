"""Point-in-time FX currency exposure from exact registered contracts.

This is a research/risk measurement only. It does not convert exposures into
account currency, infer missing broker mappings, or grant trading authority.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Iterable

from mgx.instrument_registry import InstrumentRegistry, InstrumentStatus


class CurrencyExposureError(ValueError):
    pass


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise CurrencyExposureError(field + "_required")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise CurrencyExposureError(field + "_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise CurrencyExposureError(field + "_timezone_required")
    return parsed.astimezone(timezone.utc)


def _decimal(value: str, field: str) -> Decimal:
    if not isinstance(value, str) or not value.strip():
        raise CurrencyExposureError(field + "_required_as_decimal_string")
    try:
        parsed = Decimal(value)
    except InvalidOperation as exc:
        raise CurrencyExposureError(field + "_invalid_decimal") from exc
    if not parsed.is_finite() or parsed <= 0:
        raise CurrencyExposureError(field + "_must_be_finite_positive")
    return parsed


@dataclass(frozen=True)
class FXExposurePosition:
    position_id: str
    venue_id: str
    market_scope: str
    broker_symbol: str
    side: str
    base_units: str
    mark_price: str
    mark_as_of_utc: str
    source_id: str

    def validate(self) -> None:
        for field in ("position_id", "venue_id", "market_scope", "broker_symbol", "source_id"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip():
                raise CurrencyExposureError(field + "_required")
        if self.side not in {"BUY", "SELL"}:
            raise CurrencyExposureError("position_side_invalid")
        _decimal(self.base_units, "base_units")
        _decimal(self.mark_price, "mark_price")
        _utc(self.mark_as_of_utc, "mark_as_of_utc")


@dataclass(frozen=True)
class CurrencyExposure:
    currency: str
    net_units: str
    gross_units: str
    long_units: str
    short_units: str


@dataclass(frozen=True)
class PortfolioCurrencyExposureReport:
    as_of_utc: str
    position_count: int
    exposures: tuple[CurrencyExposure, ...]
    instrument_ids: tuple[str, ...]
    source_ids: tuple[str, ...]
    reasons: tuple[str, ...]
    disposition: str = "RESEARCH_ONLY"
    trade_signal: str = "NO_TRADE"
    execution_allowed: bool = False


def calculate_portfolio_currency_exposure(
    positions: Iterable[FXExposurePosition],
    *,
    registry: InstrumentRegistry,
    as_of_utc: str,
    max_mark_age_seconds: int = 60,
) -> PortfolioCurrencyExposureReport:
    """Aggregate signed base/quote units using exact active FX registry mappings.

    BUY means long base/short quote; SELL means short base/long quote.
    Mark prices are operator-supplied quote-per-base observations. Missing,
    future, stale, duplicate, or non-FX mappings fail closed for the whole report.
    """
    if not isinstance(registry, InstrumentRegistry):
        raise CurrencyExposureError("instrument_registry_required")
    now = _utc(as_of_utc, "as_of_utc")
    if (isinstance(max_mark_age_seconds, bool) or not isinstance(max_mark_age_seconds, int)
            or max_mark_age_seconds < 0 or max_mark_age_seconds > 86400):
        raise CurrencyExposureError("max_mark_age_seconds_invalid")
    rows = tuple(positions)
    if len({row.position_id for row in rows}) != len(rows):
        raise CurrencyExposureError("duplicate_position_id")

    totals: dict[str, dict[str, Decimal]] = {}
    instruments: set[str] = set()
    sources: set[str] = set()
    for row in rows:
        row.validate()
        mark_time = _utc(row.mark_as_of_utc, "mark_as_of_utc")
        age = (now - mark_time).total_seconds()
        if age < 0:
            raise CurrencyExposureError("mark_timestamp_future")
        if age > max_mark_age_seconds:
            raise CurrencyExposureError("mark_timestamp_stale")
        try:
            contract = registry.resolve(
                venue_id=row.venue_id, market_scope=row.market_scope,
                broker_symbol=row.broker_symbol,
            )
            contract.validate()
        except (ValueError, TypeError) as exc:
            raise CurrencyExposureError("instrument_registry_mapping_missing_or_invalid") from exc
        if contract.status is not InstrumentStatus.ACTIVE or contract.asset_class.upper() != "FX":
            raise CurrencyExposureError("instrument_contract_not_active_fx")

        base_amount = _decimal(row.base_units, "base_units")
        quote_amount = base_amount * _decimal(row.mark_price, "mark_price")
        sign = Decimal(1) if row.side == "BUY" else Decimal(-1)
        for currency, amount in ((contract.base_currency, sign * base_amount),
                                 (contract.quote_currency, -sign * quote_amount)):
            item = totals.setdefault(currency, {
                "net": Decimal(0), "gross": Decimal(0),
                "long": Decimal(0), "short": Decimal(0),
            })
            item["net"] += amount
            item["gross"] += abs(amount)
            if amount >= 0:
                item["long"] += amount
            else:
                item["short"] += abs(amount)
        instruments.add(contract.instrument_id)
        sources.add(row.source_id)

    exposures = tuple(
        CurrencyExposure(
            currency=currency,
            net_units=format(values["net"], "f"),
            gross_units=format(values["gross"], "f"),
            long_units=format(values["long"], "f"),
            short_units=format(values["short"], "f"),
        )
        for currency, values in sorted(totals.items())
    )
    return PortfolioCurrencyExposureReport(
        as_of_utc=now.isoformat().replace("+00:00", "Z"),
        position_count=len(rows), exposures=exposures,
        instrument_ids=tuple(sorted(instruments)),
        source_ids=tuple(sorted(sources)),
        reasons=("exposure_is_in_currency_units_not_account_currency_value",
                 "all_marks_must_be_point_in_time_and_fresh"),
    )
