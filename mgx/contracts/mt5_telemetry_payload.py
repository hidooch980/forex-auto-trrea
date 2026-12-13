"""Strict read-only payload validation for MT5 telemetry entering the single MGX Core.

This validates shape and values only. It does not authenticate the EA/Gateway,
verify provenance, grant trust, authorize commands, or permit order execution.
"""
from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite
import re
from typing import Any, Mapping

_MAX_POSITIONS = 500
_MAX_QUOTES = 2000
_SYMBOL = re.compile(r"^[A-Za-z0-9._-]{1,32}$")
_CURRENCY = re.compile(r"^[A-Z0-9]{3,12}$")
_MARGIN_MODES = {"RETAIL_HEDGING", "RETAIL_NETTING", "EXCHANGE", "UNKNOWN"}
_TRADE_MODES = {"DEMO", "CONTEST", "REAL", "UNKNOWN"}


def _object(value: Any, required: set[str], field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping) or set(value) != required:
        raise ValueError(f"{field}_fields_invalid")
    return value


def _number(value: Any, field: str, *, minimum: float | None = None,
            strictly_positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field}_must_be_numeric")
    try:
        result = float(value)
    except (OverflowError, ValueError):
        raise ValueError(f"{field}_must_be_finite") from None
    if not isfinite(result):
        raise ValueError(f"{field}_must_be_finite")
    if strictly_positive and result <= 0:
        raise ValueError(f"{field}_must_be_positive")
    if minimum is not None and result < minimum:
        raise ValueError(f"{field}_below_minimum")
    return result


def _integer(value: Any, field: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{field}_must_be_integer")
    return value


def _timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field}_must_be_utc_timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field}_must_be_utc_timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field}_must_be_timezone_aware")
    return parsed.astimezone(timezone.utc)


def validate_mt5_telemetry_payload(
    payload: Mapping[str, Any],
    *,
    now: datetime | None = None,
    max_age_seconds: float = 120.0,
    max_future_skew_seconds: float = 10.0,
) -> dict[str, Any]:
    """Validate a bounded MT5 read-only telemetry snapshot.

    Account login/password, broker credentials, strategy signals, order
    requests, execution permissions and owner approvals are intentionally
    absent from this payload contract.
    """
    top = _object(
        payload,
        {"schema_version", "captured_at_utc", "account_state", "positions", "quotes"},
        "telemetry",
    )
    if not isinstance(top["schema_version"], int) or isinstance(top["schema_version"], bool) or top["schema_version"] != 1:
        raise ValueError("unsupported_telemetry_schema_version")

    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("now_must_be_timezone_aware")
    current = current.astimezone(timezone.utc)
    if (not isinstance(max_age_seconds, (int, float)) or isinstance(max_age_seconds, bool)
            or not isfinite(max_age_seconds) or max_age_seconds <= 0):
        raise ValueError("max_age_seconds_invalid")
    if (not isinstance(max_future_skew_seconds, (int, float))
            or isinstance(max_future_skew_seconds, bool)
            or not isfinite(max_future_skew_seconds) or max_future_skew_seconds < 0):
        raise ValueError("max_future_skew_seconds_invalid")
    captured = _timestamp(top["captured_at_utc"], "captured_at_utc")
    age = (current - captured).total_seconds()
    if age < -max_future_skew_seconds:
        raise ValueError("telemetry_timestamp_in_future")
    if age > max_age_seconds:
        raise ValueError("telemetry_stale")

    account = _object(
        top["account_state"],
        {
            "balance", "equity", "margin", "free_margin", "margin_level_percent",
            "currency", "leverage", "margin_mode", "trade_mode",
            "account_trade_allowed", "terminal_connected", "terminal_trade_allowed",
        },
        "account_state",
    )
    for field in ("balance", "equity", "margin", "free_margin"):
        _number(account[field], field, minimum=0)
    if account["margin_level_percent"] is not None:
        _number(account["margin_level_percent"], "margin_level_percent", minimum=0)
    if not isinstance(account["currency"], str) or not _CURRENCY.fullmatch(account["currency"]):
        raise ValueError("account_currency_invalid")
    _integer(account["leverage"], "leverage", minimum=1)
    if not isinstance(account["margin_mode"], str) or account["margin_mode"] not in _MARGIN_MODES:
        raise ValueError("margin_mode_invalid")
    if not isinstance(account["trade_mode"], str) or account["trade_mode"] not in _TRADE_MODES:
        raise ValueError("trade_mode_invalid")
    for field in ("account_trade_allowed", "terminal_connected", "terminal_trade_allowed"):
        if not isinstance(account[field], bool):
            raise ValueError(f"{field}_must_be_boolean")

    positions = top["positions"]
    if not isinstance(positions, list) or len(positions) > _MAX_POSITIONS:
        raise ValueError("positions_count_invalid")
    seen_tickets: set[int] = set()
    seen_identifiers: set[int] = set()
    position_fields = {
        "ticket", "position_identifier", "symbol", "side", "volume",
        "open_price", "stop_loss", "take_profit", "profit", "swap",
        "magic", "time_msc",
    }
    for index, raw in enumerate(positions):
        field = f"positions_{index}"
        item = _object(raw, position_fields, field)
        ticket = _integer(item["ticket"], f"{field}_ticket", minimum=1)
        identifier = _integer(item["position_identifier"], f"{field}_position_identifier", minimum=1)
        if ticket in seen_tickets or identifier in seen_identifiers:
            raise ValueError("duplicate_position_identity")
        seen_tickets.add(ticket)
        seen_identifiers.add(identifier)
        if not isinstance(item["symbol"], str) or not _SYMBOL.fullmatch(item["symbol"]):
            raise ValueError(f"{field}_symbol_invalid")
        if not isinstance(item["side"], str) or item["side"] not in {"BUY", "SELL"}:
            raise ValueError(f"{field}_side_invalid")
        _number(item["volume"], f"{field}_volume", strictly_positive=True)
        _number(item["open_price"], f"{field}_open_price", strictly_positive=True)
        _number(item["stop_loss"], f"{field}_stop_loss", minimum=0)
        _number(item["take_profit"], f"{field}_take_profit", minimum=0)
        _number(item["profit"], f"{field}_profit")
        _number(item["swap"], f"{field}_swap")
        _integer(item["magic"], f"{field}_magic", minimum=0)
        _integer(item["time_msc"], f"{field}_time_msc", minimum=1)

    quotes = top["quotes"]
    if not isinstance(quotes, list) or len(quotes) > _MAX_QUOTES:
        raise ValueError("quotes_count_invalid")
    seen_symbols: set[str] = set()
    quote_fields = {"symbol", "bid", "ask", "last", "time_msc", "digits", "point", "tick_size"}
    for index, raw in enumerate(quotes):
        field = f"quotes_{index}"
        item = _object(raw, quote_fields, field)
        symbol = item["symbol"]
        if not isinstance(symbol, str) or not _SYMBOL.fullmatch(symbol):
            raise ValueError(f"{field}_symbol_invalid")
        if symbol in seen_symbols:
            raise ValueError("duplicate_quote_symbol")
        seen_symbols.add(symbol)
        bid = _number(item["bid"], f"{field}_bid", strictly_positive=True)
        ask = _number(item["ask"], f"{field}_ask", strictly_positive=True)
        _number(item["last"], f"{field}_last", minimum=0)
        if ask < bid:
            raise ValueError(f"{field}_crossed_quote")
        _integer(item["time_msc"], f"{field}_time_msc", minimum=1)
        _integer(item["digits"], f"{field}_digits", minimum=0)
        if item["digits"] > 12:
            raise ValueError(f"{field}_digits_invalid")
        _number(item["point"], f"{field}_point", strictly_positive=True)
        _number(item["tick_size"], f"{field}_tick_size", strictly_positive=True)

    return dict(top)
