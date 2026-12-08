"""Fail-closed native-unit currency concentration policy gate.

Limits are denominated in each currency's own units. They are not account-
currency risk values and must not be interpreted as interchangeable amounts.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Iterable

from mgx.portfolio_currency_exposure import PortfolioCurrencyExposureReport


class CurrencyRiskPolicyError(ValueError):
    pass


def _time(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise CurrencyRiskPolicyError(field + "_required")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise CurrencyRiskPolicyError(field + "_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise CurrencyRiskPolicyError(field + "_timezone_required")
    return parsed.astimezone(timezone.utc)


def _amount(value: str, field: str, *, allow_negative: bool = False) -> Decimal:
    if not isinstance(value, str) or not value.strip():
        raise CurrencyRiskPolicyError(field + "_must_be_decimal_string")
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise CurrencyRiskPolicyError(field + "_invalid") from exc
    if not result.is_finite() or (not allow_negative and result < 0):
        raise CurrencyRiskPolicyError(field + ("_must_be_finite" if allow_negative else "_must_be_finite_nonnegative"))
    return result


@dataclass(frozen=True)
class CurrencyExposureLimit:
    currency: str
    maximum_absolute_net_units: str
    maximum_gross_units: str

    def validate(self) -> None:
        if (not isinstance(self.currency, str) or len(self.currency) != 3
                or not self.currency.isalpha() or self.currency.upper() != self.currency):
            raise CurrencyRiskPolicyError("limit_currency_must_be_uppercase_iso_code")
        _amount(self.maximum_absolute_net_units, "maximum_absolute_net_units")
        _amount(self.maximum_gross_units, "maximum_gross_units")


@dataclass(frozen=True)
class CurrencyExposurePolicy:
    policy_id: str
    version: str
    source_ref: str
    approved_by: str
    created_at_utc: str
    limits: tuple[CurrencyExposureLimit, ...]

    def validate(self) -> None:
        for field in ("policy_id", "version", "source_ref", "approved_by"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip():
                raise CurrencyRiskPolicyError(field + "_required")
        _time(self.created_at_utc, "created_at_utc")
        if not isinstance(self.limits, tuple) or not self.limits:
            raise CurrencyRiskPolicyError("currency_limits_required")
        for limit in self.limits:
            if not isinstance(limit, CurrencyExposureLimit):
                raise CurrencyRiskPolicyError("currency_limit_type_invalid")
            limit.validate()
        currencies = [limit.currency for limit in self.limits]
        if len(currencies) != len(set(currencies)):
            raise CurrencyRiskPolicyError("duplicate_currency_limit")


@dataclass(frozen=True)
class CurrencyRiskMeasurement:
    currency: str
    net_units: str
    gross_units: str
    net_limit_units: str
    gross_limit_units: str
    within_limits: bool


@dataclass(frozen=True)
class CurrencyExposureRiskDecision:
    policy_id: str
    policy_version: str
    evaluated_at_utc: str
    status: str
    measurements: tuple[CurrencyRiskMeasurement, ...]
    blockers: tuple[str, ...]
    trade_signal: str = "NO_TRADE"
    execution_allowed: bool = False


def evaluate_currency_exposure_policy(
    report: PortfolioCurrencyExposureReport,
    policy: CurrencyExposurePolicy,
    *,
    evaluated_at_utc: str,
    max_report_age_seconds: int = 60,
    max_policy_age_days: int = 90,
) -> CurrencyExposureRiskDecision:
    """Compare every reported currency to explicit, fresh, native-unit limits."""
    if not isinstance(report, PortfolioCurrencyExposureReport):
        raise CurrencyRiskPolicyError("portfolio_exposure_report_required")
    if not isinstance(policy, CurrencyExposurePolicy):
        raise CurrencyRiskPolicyError("currency_exposure_policy_required")
    policy.validate()
    now = _time(evaluated_at_utc, "evaluated_at_utc")
    report_time = _time(report.as_of_utc, "report_as_of_utc")
    policy_time = _time(policy.created_at_utc, "policy_created_at_utc")
    for name, value in (("max_report_age_seconds", max_report_age_seconds),
                        ("max_policy_age_days", max_policy_age_days)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise CurrencyRiskPolicyError(name + "_invalid")
    if not report.exposures and report.position_count:
        raise CurrencyRiskPolicyError("report_exposures_missing")
    if report.execution_allowed or report.trade_signal != "NO_TRADE":
        raise CurrencyRiskPolicyError("report_execution_safety_contract_invalid")
    if report_time > now:
        return CurrencyExposureRiskDecision(policy.policy_id, policy.version,
            now.isoformat().replace("+00:00", "Z"), "INSUFFICIENT_DATA", (),
            ("exposure_report_from_future",))
    if (now - report_time).total_seconds() > max_report_age_seconds:
        return CurrencyExposureRiskDecision(policy.policy_id, policy.version,
            now.isoformat().replace("+00:00", "Z"), "STALE", (),
            ("exposure_report_stale",))
    if policy_time > now or (now - policy_time).total_seconds() > max_policy_age_days * 86400:
        return CurrencyExposureRiskDecision(policy.policy_id, policy.version,
            now.isoformat().replace("+00:00", "Z"), "INSUFFICIENT_DATA", (),
            ("currency_exposure_policy_stale_or_future",))

    limits = {limit.currency: limit for limit in policy.limits}
    measurements = []
    blockers = []
    for exposure in report.exposures:
        if exposure.currency not in limits:
            blockers.append("currency_limit_missing:" + exposure.currency)
            continue
        limit = limits[exposure.currency]
        net = _amount(exposure.net_units, "exposure_net_units", allow_negative=True)
        gross = _amount(exposure.gross_units, "exposure_gross_units")
        net_cap = _amount(limit.maximum_absolute_net_units, "maximum_absolute_net_units")
        gross_cap = _amount(limit.maximum_gross_units, "maximum_gross_units")
        within = abs(net) <= net_cap and gross <= gross_cap
        if not within:
            blockers.append("currency_exposure_limit_exceeded:" + exposure.currency)
        measurements.append(CurrencyRiskMeasurement(
            exposure.currency, format(net, "f"), format(gross, "f"),
            format(net_cap, "f"), format(gross_cap, "f"), within,
        ))
    status = "BLOCKED" if blockers else "PASS"
    return CurrencyExposureRiskDecision(
        policy.policy_id, policy.version, now.isoformat().replace("+00:00", "Z"),
        status, tuple(measurements), tuple(sorted(blockers)),
    )
