"""Point-in-time account-currency valuation using explicit FX conversion quotes.

No market data is fetched and no missing currency path is inferred. Every
conversion records the exact quote IDs used. Multiple shortest paths fail
closed rather than silently selecting a potentially inconsistent rate.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Iterable


class AccountCurrencyValuationError(ValueError):
    pass


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise AccountCurrencyValuationError(field + "_required")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise AccountCurrencyValuationError(field + "_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise AccountCurrencyValuationError(field + "_timezone_required")
    return parsed.astimezone(timezone.utc)


def _decimal(
    value: str, field: str, *, allow_zero: bool = False, allow_negative: bool = False
) -> Decimal:
    if not isinstance(value, str) or not value.strip():
        raise AccountCurrencyValuationError(field + "_must_be_decimal_string")
    try:
        parsed = Decimal(value)
    except InvalidOperation as exc:
        raise AccountCurrencyValuationError(field + "_invalid_decimal") from exc
    invalid_sign = (parsed < 0 if allow_zero else parsed <= 0) if not allow_negative else False
    if not parsed.is_finite() or invalid_sign:
        raise AccountCurrencyValuationError(field + "_must_be_finite_in_allowed_range")
    return parsed


def _currency(value: str, field: str) -> str:
    if (not isinstance(value, str) or len(value) != 3
            or not value.isascii() or not value.isalpha() or value.upper() != value):
        raise AccountCurrencyValuationError(field + "_must_be_uppercase_iso_code")
    return value


@dataclass(frozen=True)
class FXConversionQuote:
    quote_id: str
    instrument_id: str
    base_currency: str
    quote_currency: str
    bid: str
    ask: str
    as_of_utc: str
    source_id: str

    def validate(self) -> None:
        for field in ("quote_id", "instrument_id", "source_id"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip():
                raise AccountCurrencyValuationError(field + "_required")
        _currency(self.base_currency, "base_currency")
        _currency(self.quote_currency, "quote_currency")
        if self.base_currency == self.quote_currency:
            raise AccountCurrencyValuationError("conversion_pair_currencies_must_differ")
        bid = _decimal(self.bid, "bid")
        ask = _decimal(self.ask, "ask")
        if bid > ask:
            raise AccountCurrencyValuationError("conversion_bid_exceeds_ask")
        _utc(self.as_of_utc, "quote_as_of_utc")


@dataclass(frozen=True)
class CurrencyAccountValuation:
    currency: str
    long_units: str
    short_units: str
    long_value_account: str
    short_liability_account: str
    net_value_account: str
    gross_value_account: str
    long_quote_path_ids: tuple[str, ...]
    short_quote_path_ids: tuple[str, ...]


@dataclass(frozen=True)
class AccountCurrencyValuationReport:
    account_currency: str
    as_of_utc: str
    currency_count: int
    net_value_account: str
    gross_value_account: str
    valuations: tuple[CurrencyAccountValuation, ...]
    quote_ids: tuple[str, ...]
    source_ids: tuple[str, ...]
    instrument_ids: tuple[str, ...]
    disposition: str = "RESEARCH_ONLY"
    trade_signal: str = "NO_TRADE"
    execution_allowed: bool = False


@dataclass(frozen=True)
class _Edge:
    target: str
    rate: Decimal
    quote_id: str


def _conversion_rate(
    origin: str,
    target: str,
    quotes: tuple[FXConversionQuote, ...],
    *,
    liability: bool,
    max_hops: int,
) -> tuple[Decimal, tuple[str, ...]]:
    if origin == target:
        return Decimal(1), ()
    graph: dict[str, list[_Edge]] = {}
    for quote in quotes:
        bid = Decimal(quote.bid)
        ask = Decimal(quote.ask)
        # Long currency holdings are liquidated at bid; liabilities are
        # closed conservatively at ask. Reverse conversion uses reciprocal
        # of the opposite executable side.
        base_to_quote = ask if liability else bid
        quote_to_base = (Decimal(1) / bid) if liability else (Decimal(1) / ask)
        graph.setdefault(quote.base_currency, []).append(
            _Edge(quote.quote_currency, base_to_quote, quote.quote_id)
        )
        graph.setdefault(quote.quote_currency, []).append(
            _Edge(quote.base_currency, quote_to_base, quote.quote_id)
        )

    frontier: list[tuple[str, Decimal, tuple[str, ...], frozenset[str]]] = [
        (origin, Decimal(1), (), frozenset((origin,)))
    ]
    for _depth in range(1, max_hops + 1):
        next_frontier = []
        matches = []
        for currency, rate, path_ids, visited in frontier:
            for edge in sorted(graph.get(currency, ()), key=lambda item: (item.target, item.quote_id)):
                if edge.target in visited:
                    continue
                new_rate = rate * edge.rate
                new_ids = path_ids + (edge.quote_id,)
                if edge.target == target:
                    matches.append((new_rate, new_ids))
                else:
                    next_frontier.append((edge.target, new_rate, new_ids, visited | {edge.target}))
        if matches:
            if len(matches) != 1:
                raise AccountCurrencyValuationError(
                    "ambiguous_shortest_conversion_paths:" + origin + ":" + target
                )
            return matches[0]
        frontier = next_frontier
    raise AccountCurrencyValuationError("conversion_path_missing:" + origin + ":" + target)


def value_portfolio_in_account_currency(
    exposure_report,
    quotes: Iterable[FXConversionQuote],
    *,
    account_currency: str,
    as_of_utc: str,
    max_quote_age_seconds: int = 60,
    max_exposure_age_seconds: int = 60,
    max_conversion_hops: int = 3,
) -> AccountCurrencyValuationReport:
    """Value each currency's long and short units in account currency.

    All quote observations must be point-in-time, fresh and no later than
    as_of_utc. Longs use executable bid-side conversion; short liabilities
    use conservative ask-side conversion. A missing or ambiguous path blocks
    the complete valuation. This function never authorizes execution.
    """
    from mgx.portfolio_currency_exposure import PortfolioCurrencyExposureReport

    if not isinstance(exposure_report, PortfolioCurrencyExposureReport):
        raise AccountCurrencyValuationError("portfolio_exposure_report_required")
    if (exposure_report.execution_allowed or exposure_report.trade_signal != "NO_TRADE"
            or exposure_report.disposition != "RESEARCH_ONLY"):
        raise AccountCurrencyValuationError("portfolio_exposure_safety_contract_invalid")
    if (isinstance(exposure_report.position_count, bool)
            or not isinstance(exposure_report.position_count, int)
            or exposure_report.position_count < 0):
        raise AccountCurrencyValuationError("portfolio_position_count_invalid")
    account = _currency(account_currency, "account_currency")
    now = _utc(as_of_utc, "as_of_utc")
    exposure_time = _utc(exposure_report.as_of_utc, "exposure_report_as_of_utc")
    if exposure_time > now:
        raise AccountCurrencyValuationError("exposure_report_from_future")
    if (isinstance(max_exposure_age_seconds, bool)
            or not isinstance(max_exposure_age_seconds, int)
            or not 0 <= max_exposure_age_seconds <= 86400):
        raise AccountCurrencyValuationError("max_exposure_age_seconds_invalid")
    if (now - exposure_time).total_seconds() > max_exposure_age_seconds:
        raise AccountCurrencyValuationError("exposure_report_stale")
    if (isinstance(max_quote_age_seconds, bool) or not isinstance(max_quote_age_seconds, int)
            or not 0 <= max_quote_age_seconds <= 86400):
        raise AccountCurrencyValuationError("max_quote_age_seconds_invalid")
    if (isinstance(max_conversion_hops, bool) or not isinstance(max_conversion_hops, int)
            or not 1 <= max_conversion_hops <= 6):
        raise AccountCurrencyValuationError("max_conversion_hops_invalid")

    quote_rows = tuple(quotes)
    if not quote_rows:
        raise AccountCurrencyValuationError("conversion_quotes_required")
    seen_ids = set()
    seen_pairs = set()
    for quote in quote_rows:
        if not isinstance(quote, FXConversionQuote):
            raise AccountCurrencyValuationError("conversion_quote_type_invalid")
        quote.validate()
        if quote.quote_id in seen_ids:
            raise AccountCurrencyValuationError("duplicate_conversion_quote_id")
        seen_ids.add(quote.quote_id)
        pair = (quote.base_currency, quote.quote_currency)
        if pair in seen_pairs:
            raise AccountCurrencyValuationError("duplicate_conversion_pair")
        seen_pairs.add(pair)
        quote_time = _utc(quote.as_of_utc, "quote_as_of_utc")
        age = (now - quote_time).total_seconds()
        if age < 0:
            raise AccountCurrencyValuationError("conversion_quote_from_future")
        if age > max_quote_age_seconds:
            raise AccountCurrencyValuationError("conversion_quote_stale")

    exposures = tuple(exposure_report.exposures)
    currencies = [row.currency for row in exposures]
    if len(currencies) != len(set(currencies)):
        raise AccountCurrencyValuationError("duplicate_exposure_currency")
    total_net = Decimal(0)
    total_gross = Decimal(0)
    valuations = []
    used_quote_ids: set[str] = set()
    used_source_ids: set[str] = set()
    used_instrument_ids: set[str] = set()
    for row in sorted(exposures, key=lambda item: item.currency):
        currency = _currency(row.currency, "exposure_currency")
        long_units = _decimal(row.long_units, "exposure_long_units", allow_zero=True)
        short_units = _decimal(row.short_units, "exposure_short_units", allow_zero=True)
        net_units = _decimal(row.net_units, "exposure_net_units", allow_negative=True)
        gross_units = _decimal(row.gross_units, "exposure_gross_units", allow_zero=True)
        if long_units - short_units != net_units or long_units + short_units != gross_units:
            raise AccountCurrencyValuationError("exposure_arithmetic_inconsistent:" + currency)
        long_rate, long_path = _conversion_rate(
            currency, account, quote_rows, liability=False, max_hops=max_conversion_hops
        )
        short_rate, short_path = _conversion_rate(
            currency, account, quote_rows, liability=True, max_hops=max_conversion_hops
        )
        long_value = long_units * long_rate
        short_value = short_units * short_rate
        net_value = long_value - short_value
        gross_value = long_value + short_value
        total_net += net_value
        total_gross += gross_value
        path_ids = set(long_path) | set(short_path)
        used_quote_ids.update(path_ids)
        for quote in quote_rows:
            if quote.quote_id in path_ids:
                used_source_ids.add(quote.source_id)
                used_instrument_ids.add(quote.instrument_id)
        valuations.append(CurrencyAccountValuation(
            currency, format(long_units, "f"), format(short_units, "f"),
            format(long_value, "f"), format(short_value, "f"),
            format(net_value, "f"), format(gross_value, "f"),
            long_path, short_path,
        ))

    return AccountCurrencyValuationReport(
        account, now.isoformat().replace("+00:00", "Z"), len(valuations),
        format(total_net, "f"), format(total_gross, "f"), tuple(valuations),
        tuple(sorted(used_quote_ids)), tuple(sorted(used_source_ids)),
        tuple(sorted(used_instrument_ids)),
    )


@dataclass(frozen=True)
class AccountCurrencyRiskPolicy:
    policy_id: str
    version: str
    account_currency: str
    maximum_absolute_net_value: str
    maximum_gross_value: str
    source_ref: str
    approved_by: str
    created_at_utc: str

    def validate(self) -> None:
        for field in ("policy_id", "version", "source_ref", "approved_by"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip():
                raise AccountCurrencyValuationError(field + "_required")
        _currency(self.account_currency, "policy_account_currency")
        _decimal(self.maximum_absolute_net_value, "maximum_absolute_net_value", allow_zero=True)
        _decimal(self.maximum_gross_value, "maximum_gross_value", allow_zero=True)
        _utc(self.created_at_utc, "policy_created_at_utc")


@dataclass(frozen=True)
class AccountCurrencyRiskDecision:
    policy_id: str
    policy_version: str
    account_currency: str
    evaluated_at_utc: str
    status: str
    net_value_account: str
    gross_value_account: str
    net_limit_account: str
    gross_limit_account: str
    blockers: tuple[str, ...]
    trade_signal: str = "NO_TRADE"
    execution_allowed: bool = False


def evaluate_account_currency_risk(
    report: AccountCurrencyValuationReport,
    policy: AccountCurrencyRiskPolicy,
    *,
    evaluated_at_utc: str,
    max_report_age_seconds: int = 60,
    max_policy_age_days: int = 90,
) -> AccountCurrencyRiskDecision:
    """Apply approved account-currency net/gross caps to a fresh valuation."""
    if not isinstance(report, AccountCurrencyValuationReport):
        raise AccountCurrencyValuationError("account_currency_valuation_report_required")
    if not isinstance(policy, AccountCurrencyRiskPolicy):
        raise AccountCurrencyValuationError("account_currency_risk_policy_required")
    policy.validate()
    now = _utc(evaluated_at_utc, "risk_evaluated_at_utc")
    report_time = _utc(report.as_of_utc, "valuation_report_as_of_utc")
    policy_time = _utc(policy.created_at_utc, "risk_policy_created_at_utc")
    if (report.execution_allowed or report.trade_signal != "NO_TRADE"
            or report.disposition != "RESEARCH_ONLY"):
        raise AccountCurrencyValuationError("account_currency_report_safety_contract_invalid")
    if report.account_currency != policy.account_currency:
        raise AccountCurrencyValuationError("account_currency_policy_mismatch")
    for name, value in (("max_report_age_seconds", max_report_age_seconds),
                        ("max_policy_age_days", max_policy_age_days)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise AccountCurrencyValuationError(name + "_invalid")
    if report_time > now:
        return AccountCurrencyRiskDecision(
            policy.policy_id, policy.version, policy.account_currency,
            now.isoformat().replace("+00:00", "Z"), "INSUFFICIENT_DATA",
            report.net_value_account, report.gross_value_account,
            policy.maximum_absolute_net_value, policy.maximum_gross_value,
            ("valuation_report_from_future",),
        )
    if (now - report_time).total_seconds() > max_report_age_seconds:
        return AccountCurrencyRiskDecision(
            policy.policy_id, policy.version, policy.account_currency,
            now.isoformat().replace("+00:00", "Z"), "STALE",
            report.net_value_account, report.gross_value_account,
            policy.maximum_absolute_net_value, policy.maximum_gross_value,
            ("account_currency_valuation_stale",),
        )
    if policy_time > now or (now - policy_time).total_seconds() > max_policy_age_days * 86400:
        return AccountCurrencyRiskDecision(
            policy.policy_id, policy.version, policy.account_currency,
            now.isoformat().replace("+00:00", "Z"), "INSUFFICIENT_DATA",
            report.net_value_account, report.gross_value_account,
            policy.maximum_absolute_net_value, policy.maximum_gross_value,
            ("account_currency_policy_stale_or_future",),
        )
    net = _decimal(report.net_value_account, "net_value_account", allow_negative=True)
    gross = _decimal(report.gross_value_account, "gross_value_account", allow_zero=True)
    net_cap = _decimal(policy.maximum_absolute_net_value, "maximum_absolute_net_value", allow_zero=True)
    gross_cap = _decimal(policy.maximum_gross_value, "maximum_gross_value", allow_zero=True)
    if gross < abs(net):
        raise AccountCurrencyValuationError("account_currency_gross_below_absolute_net")
    blockers = []
    if abs(net) > net_cap:
        blockers.append("account_currency_net_limit_exceeded")
    if gross > gross_cap:
        blockers.append("account_currency_gross_limit_exceeded")
    return AccountCurrencyRiskDecision(
        policy.policy_id, policy.version, policy.account_currency,
        now.isoformat().replace("+00:00", "Z"),
        "BLOCKED" if blockers else "PASS",
        format(net, "f"), format(gross, "f"), format(net_cap, "f"),
        format(gross_cap, "f"), tuple(blockers),
    )
