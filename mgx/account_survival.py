"""MGX Real & Prop Account Survival Intelligence.

Pure, fail-closed account-control calculations. No broker connection, order
routing, custody, payout request, or automatic position liquidation exists here.
All money values use the account's base currency unless a field says otherwise.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timezone
from enum import Enum
from hashlib import sha256
import json
import math
from typing import Iterable, Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class AccountGuardError(ValueError):
    """Invalid or incomplete account-control input."""


class AccountType(str, Enum):
    DEMO = "DEMO"
    REAL = "REAL"
    PROP = "PROP"


class AccountProfileId(str, Enum):
    DEMO = "DEMO"
    PROP_CHALLENGE = "PROP_CHALLENGE"
    PROP_FUNDED = "PROP_FUNDED"
    PERSONAL_REAL = "PERSONAL_REAL"


class AccountPhase(str, Enum):
    NONE = "none"
    CHALLENGE = "challenge"
    VERIFICATION = "verification"
    FUNDED = "funded"


class AccountTradeMode(str, Enum):
    DEMO = "DEMO"
    CONTEST = "CONTEST"
    REAL = "REAL"
    UNKNOWN = "UNKNOWN"


class DrawdownMode(str, Enum):
    STATIC = "STATIC"
    TRAILING = "TRAILING"


class MeasurementBasis(str, Enum):
    BALANCE = "BALANCE"
    EQUITY = "EQUITY"


class LimitKind(str, Enum):
    AMOUNT = "AMOUNT"
    PERCENT = "PERCENT"


class PermissionStatus(str, Enum):
    APPROVED = "APPROVED"
    APPROVED_WITH_LIMITS = "APPROVED_WITH_LIMITS"
    WAIT = "WAIT"
    BLOCKED = "BLOCKED"
    RULE_UNVERIFIED = "RULE_UNVERIFIED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    EMERGENCY_LOCK = "EMERGENCY_LOCK"
    VALIDATION_ONLY = "VALIDATION_ONLY"


def _number(name: str, value: float, *, minimum: float = 0.0, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise AccountGuardError(f"{name}_must_be_finite_number")
    value = float(value)
    if value < minimum or (positive and value <= 0):
        raise AccountGuardError(f"{name}_out_of_range")
    return value


def _utc(value: str, name: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise AccountGuardError(f"{name}_required")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AccountGuardError(f"{name}_invalid_iso8601") from exc
    if dt.tzinfo is None or dt.utcoffset() != timezone.utc.utcoffset(dt):
        raise AccountGuardError(f"{name}_must_be_utc")
    return dt.astimezone(timezone.utc)


def _hash(value: object) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return sha256(raw).hexdigest()


@dataclass(frozen=True)
class AccountProfile:
    account_id: str
    account_type: AccountType
    broker_or_firm: str
    base_currency: str
    timezone_name: str
    daily_reset_local: str
    initial_balance: float
    leverage: float
    margin_call_level_pct: float
    ruleset_id: str | None = None
    profile_id: AccountProfileId | None = None
    phase: AccountPhase = AccountPhase.NONE
    expected_trade_mode: AccountTradeMode | None = None

    def validate(self) -> None:
        for name in ("account_id", "broker_or_firm", "base_currency", "timezone_name", "daily_reset_local"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name).strip():
                raise AccountGuardError(f"{name}_required")
        if not isinstance(self.account_type, AccountType):
            raise AccountGuardError("account_type_invalid")
        if self.profile_id is None:
            if self.phase is not AccountPhase.NONE or self.expected_trade_mode is not None:
                raise AccountGuardError("legacy_account_profile_cannot_set_profile_phase_or_trade_mode")
        else:
            if not isinstance(self.profile_id, AccountProfileId) or not isinstance(self.phase, AccountPhase):
                raise AccountGuardError("account_profile_identity_or_phase_invalid")
            if self.expected_trade_mode not in {
                AccountTradeMode.DEMO, AccountTradeMode.CONTEST, AccountTradeMode.REAL,
            }:
                raise AccountGuardError("account_profile_expected_trade_mode_required")
            if self.profile_id is AccountProfileId.DEMO:
                if (self.account_type is not AccountType.DEMO
                        or self.phase is not AccountPhase.NONE
                        or self.expected_trade_mode is not AccountTradeMode.DEMO):
                    raise AccountGuardError("demo_profile_configuration_mismatch")
            elif self.profile_id is AccountProfileId.PROP_CHALLENGE:
                if (self.account_type is not AccountType.PROP
                        or self.phase not in {AccountPhase.CHALLENGE, AccountPhase.VERIFICATION}):
                    raise AccountGuardError("prop_challenge_profile_configuration_mismatch")
            elif self.profile_id is AccountProfileId.PROP_FUNDED:
                if self.account_type is not AccountType.PROP or self.phase is not AccountPhase.FUNDED:
                    raise AccountGuardError("prop_funded_profile_configuration_mismatch")
            elif self.profile_id is AccountProfileId.PERSONAL_REAL:
                if (self.account_type is not AccountType.REAL
                        or self.phase is not AccountPhase.NONE
                        or self.expected_trade_mode is not AccountTradeMode.REAL):
                    raise AccountGuardError("personal_real_profile_configuration_mismatch")
        if len(self.base_currency) != 3 or not self.base_currency.isalpha():
            raise AccountGuardError("base_currency_must_be_three_letter_code")
        try:
            ZoneInfo(self.timezone_name)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise AccountGuardError("timezone_name_unknown") from exc
        try:
            parsed = time.fromisoformat(self.daily_reset_local)
        except ValueError as exc:
            raise AccountGuardError("daily_reset_local_must_be_HH_MM") from exc
        if parsed.second or parsed.microsecond:
            raise AccountGuardError("daily_reset_local_must_be_HH_MM")
        _number("initial_balance", self.initial_balance, positive=True)
        _number("leverage", self.leverage, positive=True)
        _number("margin_call_level_pct", self.margin_call_level_pct, minimum=0, positive=True)


@dataclass(frozen=True)
class AccountLimitPolicy:
    ruleset_id: str
    firm: str
    version: str
    official_source_url: str
    retrieved_at_utc: str
    effective_from_utc: str
    timezone_name: str
    daily_reset_local: str
    daily_limit_kind: LimitKind
    daily_limit_value: float
    daily_basis: MeasurementBasis
    max_dd_kind: LimitKind
    max_dd_value: float
    max_dd_basis: MeasurementBasis
    max_dd_mode: DrawdownMode
    verified_by: str

    def validate(self) -> None:
        for name in ("ruleset_id", "firm", "version", "official_source_url", "verified_by"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name).strip():
                raise AccountGuardError(f"ruleset_{name}_required")
        if not self.official_source_url.startswith("https://"):
            raise AccountGuardError("account_rules_require_https_source")
        _utc(self.retrieved_at_utc, "retrieved_at_utc")
        _utc(self.effective_from_utc, "effective_from_utc")
        if not isinstance(self.daily_limit_kind, LimitKind) or not isinstance(self.max_dd_kind, LimitKind):
            raise AccountGuardError("drawdown_limit_kind_invalid")
        if not isinstance(self.daily_basis, MeasurementBasis) or not isinstance(self.max_dd_basis, MeasurementBasis):
            raise AccountGuardError("drawdown_measurement_basis_invalid")
        if not isinstance(self.max_dd_mode, DrawdownMode):
            raise AccountGuardError("max_drawdown_mode_invalid")
        try:
            ZoneInfo(self.timezone_name)
            reset = time.fromisoformat(self.daily_reset_local)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise AccountGuardError("ruleset_timezone_or_reset_invalid") from exc
        if reset.second or reset.microsecond:
            raise AccountGuardError("ruleset_reset_must_be_HH_MM")
        _number("daily_limit_value", self.daily_limit_value, positive=True)
        _number("max_dd_value", self.max_dd_value, positive=True)
        if self.daily_limit_kind is LimitKind.PERCENT and self.daily_limit_value > 100:
            raise AccountGuardError("daily_limit_percent_over_100")
        if self.max_dd_kind is LimitKind.PERCENT and self.max_dd_value > 100:
            raise AccountGuardError("max_drawdown_percent_over_100")


@dataclass(frozen=True)
class PropRuleSet(AccountLimitPolicy):
    payout_minimum_days: int = 0
    payout_minimum_profit: float = 0.0
    payout_consistency_pct: float | None = None
    payout_wait_days: int = 0
    phase: AccountPhase = AccountPhase.NONE

    def validate(self) -> None:
        super().validate()
        if not isinstance(self.phase, AccountPhase):
            raise AccountGuardError("prop_ruleset_phase_invalid")
        _number("payout_minimum_profit", self.payout_minimum_profit, minimum=0)
        if isinstance(self.payout_minimum_days, bool) or not isinstance(self.payout_minimum_days, int) or self.payout_minimum_days < 0:
            raise AccountGuardError("payout_minimum_days_invalid")
        if isinstance(self.payout_wait_days, bool) or not isinstance(self.payout_wait_days, int) or self.payout_wait_days < 0:
            raise AccountGuardError("payout_wait_days_invalid")
        if self.payout_consistency_pct is not None:
            _number("payout_consistency_pct", self.payout_consistency_pct, minimum=0)
            if self.payout_consistency_pct > 100:
                raise AccountGuardError("payout_consistency_pct_over_100")


@dataclass(frozen=True)
class TerminalAccountEvidence:
    account_id: str
    trade_mode: AccountTradeMode
    terminal_instance_ref: str
    evidence_ref: str
    captured_at_utc: str
    reviewed_by: str

    def validate(self) -> None:
        for name in ("account_id", "terminal_instance_ref", "evidence_ref", "reviewed_by"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise AccountGuardError(f"terminal_evidence_{name}_required")
        if not isinstance(self.trade_mode, AccountTradeMode) or self.trade_mode is AccountTradeMode.UNKNOWN:
            raise AccountGuardError("terminal_evidence_trade_mode_invalid")
        _utc(self.captured_at_utc, "terminal_evidence_captured_at_utc")


@dataclass(frozen=True)
class AccountProfileAssessment:
    profile_id: AccountProfileId
    status: PermissionStatus
    observed_trade_mode: AccountTradeMode
    validation_eligible: bool
    execution_allowed: bool
    reason: str


def assess_account_profile(
    profile: AccountProfile,
    *,
    observed_trade_mode: AccountTradeMode | None,
    terminal_evidence: TerminalAccountEvidence | None = None,
    rules: AccountLimitPolicy | None = None,
    owner_policy: AccountLimitPolicy | None = None,
    demo_gates_passed: bool = False,
    owner_approved: bool = False,
) -> AccountProfileAssessment:
    """Offline profile classifier. It never grants execution permission."""
    profile.validate()
    if profile.profile_id is None:
        raise AccountGuardError("explicit_account_profile_id_required")
    if observed_trade_mode is None:
        observed_trade_mode = AccountTradeMode.UNKNOWN
    elif not isinstance(observed_trade_mode, AccountTradeMode):
        raise AccountGuardError("observed_account_trade_mode_invalid")
    for name, value in (
        ("demo_gates_passed", demo_gates_passed),
        ("owner_approved", owner_approved),
    ):
        if not isinstance(value, bool):
            raise AccountGuardError(f"{name}_must_be_boolean")
    def result(status: PermissionStatus, eligible: bool, reason: str) -> AccountProfileAssessment:
        return AccountProfileAssessment(
            profile.profile_id, status, observed_trade_mode, eligible, False, reason,
        )
    if observed_trade_mode is AccountTradeMode.UNKNOWN:
        return result(PermissionStatus.BLOCKED, False, "observed_account_trade_mode_unknown")
    if observed_trade_mode is not profile.expected_trade_mode:
        return result(PermissionStatus.BLOCKED, False, "observed_account_trade_mode_mismatch")
    if profile.profile_id is AccountProfileId.DEMO:
        if not isinstance(terminal_evidence, TerminalAccountEvidence):
            return result(PermissionStatus.INSUFFICIENT_DATA, False, "demo_terminal_evidence_missing")
        try:
            terminal_evidence.validate()
        except AccountGuardError:
            return result(PermissionStatus.INSUFFICIENT_DATA, False, "demo_terminal_evidence_invalid")
        if (terminal_evidence.account_id != profile.account_id
                or terminal_evidence.trade_mode is not observed_trade_mode):
            return result(PermissionStatus.INSUFFICIENT_DATA, False, "demo_terminal_evidence_identity_or_mode_mismatch")
        return result(PermissionStatus.VALIDATION_ONLY, True, "demo_profile_validation_only_execution_disabled")
    if profile.profile_id in {AccountProfileId.PROP_CHALLENGE, AccountProfileId.PROP_FUNDED}:
        if not isinstance(rules, PropRuleSet):
            return result(PermissionStatus.RULE_UNVERIFIED, False, "prop_ruleset_missing_or_unverified")
        try:
            rules.validate()
        except AccountGuardError:
            return result(PermissionStatus.RULE_UNVERIFIED, False, "prop_ruleset_validation_failed")
        if (rules.ruleset_id != profile.ruleset_id
                or rules.firm.casefold() != profile.broker_or_firm.casefold()
                or rules.phase is not profile.phase):
            return result(PermissionStatus.RULE_UNVERIFIED, False, "prop_ruleset_identity_or_phase_mismatch")
        if not demo_gates_passed:
            reason = "demo_gates_not_passed"
        elif not owner_approved:
            reason = "separate_owner_decision_missing"
        else:
            reason = "non_demo_profile_activation_out_of_scope_in_this_stage"
        return result(PermissionStatus.BLOCKED, False, reason)
    if profile.profile_id is AccountProfileId.PERSONAL_REAL:
        if not isinstance(owner_policy, AccountLimitPolicy) or isinstance(owner_policy, PropRuleSet):
            return result(PermissionStatus.BLOCKED, False, "owner_account_limit_policy_missing")
        try:
            owner_policy.validate()
        except AccountGuardError:
            return result(PermissionStatus.BLOCKED, False, "owner_account_limit_policy_invalid")
        if (owner_policy.ruleset_id != profile.ruleset_id
                or owner_policy.firm.casefold() != profile.broker_or_firm.casefold()
                or owner_policy.timezone_name != profile.timezone_name
                or owner_policy.daily_reset_local != profile.daily_reset_local):
            return result(PermissionStatus.BLOCKED, False, "owner_account_limit_policy_identity_mismatch")
        if not demo_gates_passed:
            reason = "demo_gates_not_passed"
        elif not owner_approved:
            reason = "separate_owner_decision_missing"
        else:
            reason = "personal_real_activation_out_of_scope_in_this_stage"
        return result(PermissionStatus.BLOCKED, False, reason)
    return result(PermissionStatus.BLOCKED, False, "account_profile_not_supported")



@dataclass(frozen=True)
class AccountSnapshot:
    account_id: str
    as_of_utc: str
    balance: float
    equity: float
    daily_reference_balance: float | None
    daily_reference_equity: float | None
    daily_reference_at_utc: str | None
    high_watermark_balance: float | None
    high_watermark_equity: float | None
    used_margin: float
    floating_pnl: float
    open_stop_risk: float
    consecutive_losses: int
    trading_days: int = 0
    last_payout_at_utc: str | None = None
    best_day_profit: float | None = None
    total_profit: float | None = None
    connection_healthy: bool = True

    def validate(self) -> None:
        if not isinstance(self.account_id, str) or not self.account_id.strip():
            raise AccountGuardError("snapshot_account_id_required")
        _utc(self.as_of_utc, "snapshot_as_of_utc")
        for name in ("balance", "equity"):
            _number(name, getattr(self, name), minimum=-float("inf"))
        for name in ("used_margin", "open_stop_risk"):
            _number(name, getattr(self, name), minimum=0)
        _number("floating_pnl", self.floating_pnl, minimum=-float("inf"))
        for name in ("daily_reference_balance", "daily_reference_equity", "high_watermark_balance", "high_watermark_equity", "best_day_profit", "total_profit"):
            value = getattr(self, name)
            if value is not None:
                _number(name, value, minimum=0)
        if self.daily_reference_at_utc is not None:
            _utc(self.daily_reference_at_utc, "daily_reference_at_utc")
        if self.last_payout_at_utc is not None:
            _utc(self.last_payout_at_utc, "last_payout_at_utc")
        if isinstance(self.consecutive_losses, bool) or not isinstance(self.consecutive_losses, int) or self.consecutive_losses < 0:
            raise AccountGuardError("consecutive_losses_invalid")
        if isinstance(self.trading_days, bool) or not isinstance(self.trading_days, int) or self.trading_days < 0:
            raise AccountGuardError("trading_days_invalid")
        if not isinstance(self.connection_healthy, bool):
            raise AccountGuardError("connection_health_invalid")


@dataclass(frozen=True)
class PositionRisk:
    position_id: str
    instrument_id: str
    correlation_group: str
    side: str
    stop_risk: float
    notional: float

    def validate(self) -> None:
        for name in ("position_id", "instrument_id", "correlation_group"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name).strip():
                raise AccountGuardError(f"{name}_required")
        if self.side not in {"BUY", "SELL"}:
            raise AccountGuardError("position_side_invalid")
        _number("position_stop_risk", self.stop_risk, minimum=0)
        _number("position_notional", self.notional, minimum=0)


@dataclass(frozen=True)
class AccountTwin:
    account_id: str
    as_of_utc: str
    current_equity: float
    current_balance: float
    floating_pnl: float
    daily_loss_remaining: float | None
    maximum_drawdown_remaining: float | None
    open_risk: float
    available_margin: float
    maximum_permitted_position_size: float | None
    consecutive_loss_exposure: int
    correlation_exposure: tuple[tuple[str, float], ...]
    rule_compliance_status: str
    payout_eligibility_status: str
    account_survival_status: str
    blockers: tuple[str, ...]


@dataclass(frozen=True)
class PositionSizeRequest:
    risk_budget: float
    stop_distance_price: float
    value_per_price_per_lot: float
    transaction_cost_per_lot: float
    margin_per_lot: float
    commission_per_lot: float = 0.0
    swap_per_lot: float = 0.0
    spread_cost_per_lot: float = 0.0
    slippage_cost_per_lot: float = 0.0
    funding_cost_per_lot: float = 0.0
    market_impact_cost_per_lot: float = 0.0
    volume_step: float = 0.01
    minimum_volume: float = 0.01
    maximum_volume: float = 100.0

    def validate(self) -> None:
        _number("risk_budget", self.risk_budget, positive=True)
        _number("stop_distance_price", self.stop_distance_price, positive=True)
        _number("value_per_price_per_lot", self.value_per_price_per_lot, positive=True)
        _number("transaction_cost_per_lot", self.transaction_cost_per_lot, minimum=0)
        _number("margin_per_lot", self.margin_per_lot, positive=True)
        for name in ("commission_per_lot", "swap_per_lot", "spread_cost_per_lot",
                     "slippage_cost_per_lot", "funding_cost_per_lot", "market_impact_cost_per_lot"):
            _number(name, getattr(self, name), minimum=0)
        _number("volume_step", self.volume_step, positive=True)
        _number("minimum_volume", self.minimum_volume, positive=True)
        _number("maximum_volume", self.maximum_volume, positive=True)
        if self.minimum_volume > self.maximum_volume:
            raise AccountGuardError("volume_bounds_invalid")


class AccountRegistry:
    def __init__(self) -> None:
        self._accounts: dict[str, AccountProfile] = {}
        self._rules: dict[str, AccountLimitPolicy] = {}

    def register_account(self, profile: AccountProfile) -> AccountProfile:
        profile.validate()
        key = profile.account_id.casefold()
        if key in self._accounts:
            raise AccountGuardError("account_id_already_registered")
        self._accounts[key] = profile
        return profile

    def register_ruleset(self, rules: AccountLimitPolicy) -> AccountLimitPolicy:
        rules.validate()
        if rules.ruleset_id in self._rules:
            raise AccountGuardError("ruleset_id_is_immutable")
        self._rules[rules.ruleset_id] = rules
        return rules

    def account(self, account_id: str) -> AccountProfile:
        try:
            return self._accounts[account_id.casefold()]
        except (KeyError, AttributeError) as exc:
            raise AccountGuardError("unknown_account") from exc

    def ruleset(self, ruleset_id: str) -> AccountLimitPolicy:
        try:
            return self._rules[ruleset_id]
        except KeyError as exc:
            raise AccountGuardError("unknown_ruleset") from exc

    @property
    def accounts(self) -> tuple[AccountProfile, ...]:
        return tuple(self._accounts[key] for key in sorted(self._accounts))


@dataclass(frozen=True)
class GuardResult:
    daily_loss_remaining: float | None
    maximum_drawdown_remaining: float | None
    daily_drawdown_used: float | None
    maximum_drawdown_used: float | None
    available_margin: float
    margin_level_pct: float | None
    open_risk: float
    correlation_exposure: tuple[tuple[str, float], ...]
    compliance_status: str
    blockers: tuple[str, ...]


def _limit_amount(kind: LimitKind, value: float, reference: float) -> float:
    return value if kind is LimitKind.AMOUNT else reference * value / 100.0


def _latest_reset_utc(now: datetime, timezone_name: str, reset_local: str) -> datetime:
    zone = ZoneInfo(timezone_name)
    local_now = now.astimezone(zone)
    reset = time.fromisoformat(reset_local)

    def resolve(day):
        naive = datetime.combine(day, reset)
        candidates = [naive.replace(tzinfo=zone, fold=fold) for fold in (0, 1)]
        valid = [
            candidate for candidate in candidates
            if candidate.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) == naive
        ]
        if not valid:
            raise AccountGuardError("daily_reset_local_time_nonexistent_due_to_dst")
        offsets = {candidate.utcoffset() for candidate in valid}
        if len(offsets) > 1:
            raise AccountGuardError("daily_reset_local_time_ambiguous_due_to_dst")
        return valid[0]

    candidate = resolve(local_now.date())
    if local_now < candidate:
        from datetime import timedelta
        candidate = resolve(local_now.date() - timedelta(days=1))
    return candidate.astimezone(timezone.utc)


def evaluate_account(
    profile: AccountProfile,
    snapshot: AccountSnapshot,
    *,
    rules: AccountLimitPolicy | None,
    positions: Iterable[PositionRisk] = (),
    max_snapshot_age_seconds: int = 30,
    evaluation_time_utc: str | None = None,
    max_rules_age_days: int = 90,
    position_size_request: PositionSizeRequest | None = None,
    account_risk_cap_pct: float | None = None,
    portfolio_remaining_risk: float | None = None,
) -> tuple[AccountTwin, GuardResult]:
    profile.validate()
    snapshot.validate()
    if snapshot.account_id != profile.account_id:
        raise AccountGuardError("account_snapshot_identity_mismatch")
    if profile.account_type is AccountType.DEMO:
        return _blocked_twin(profile, snapshot, "demo_profile_is_validation_only_and_never_execution_authorized")
    if profile.profile_id in {AccountProfileId.PROP_CHALLENGE, AccountProfileId.PROP_FUNDED}:
        if not isinstance(rules, PropRuleSet) or rules.phase is not profile.phase:
            return _blocked_twin(profile, snapshot, "prop_rules_unverified_or_phase_mismatch")
    if profile.account_type is AccountType.PROP and not isinstance(rules, PropRuleSet):
        return _blocked_twin(profile, snapshot, "prop_rules_unverified")
    if profile.account_type is AccountType.REAL and rules is None:
        return _blocked_twin(profile, snapshot, "account_risk_policy_missing")
    if profile.account_type is AccountType.REAL and rules is not None and not isinstance(rules, AccountLimitPolicy):
        raise AccountGuardError("real_account_policy_type_invalid")
    if rules is not None:
        rules.validate()
        if isinstance(max_rules_age_days, bool) or not isinstance(max_rules_age_days, int) or max_rules_age_days < 0:
            raise AccountGuardError("max_rules_age_days_invalid")
        if rules.firm.casefold() != profile.broker_or_firm.casefold():
            raise AccountGuardError("ruleset_account_firm_mismatch")
        if profile.ruleset_id != rules.ruleset_id:
            return _blocked_twin(profile, snapshot, "ruleset_version_not_pinned_to_account")
        if profile.timezone_name != rules.timezone_name or profile.daily_reset_local != rules.daily_reset_local:
            return _blocked_twin(profile, snapshot, "account_timezone_reset_mismatch")
        if _utc(snapshot.as_of_utc, "snapshot_as_of_utc") < _utc(rules.effective_from_utc, "rules_effective_from_utc"):
            return _blocked_twin(profile, snapshot, "ruleset_not_yet_effective")
        rules_age = (_utc(snapshot.as_of_utc, "snapshot_as_of_utc") - _utc(rules.retrieved_at_utc, "rules_retrieved_at_utc")).total_seconds()
        if rules_age < 0 or rules_age > max_rules_age_days * 86400:
            return _blocked_twin(profile, snapshot, "ruleset_review_stale_or_future")
    now = _utc(snapshot.as_of_utc, "snapshot_as_of_utc")
    if isinstance(max_snapshot_age_seconds, bool) or not isinstance(max_snapshot_age_seconds, int) or max_snapshot_age_seconds < 0:
        raise AccountGuardError("max_snapshot_age_seconds_invalid")
    if not snapshot.connection_healthy:
        return _blocked_twin(profile, snapshot, "broker_connection_unhealthy")
    rows = tuple(positions)
    for row in rows:
        row.validate()
    if len({x.position_id for x in rows}) != len(rows):
        raise AccountGuardError("duplicate_position_id")
    open_risk = max(snapshot.open_stop_risk, sum(x.stop_risk for x in rows))
    groups: dict[str, float] = {}
    for row in rows:
        groups[row.correlation_group] = groups.get(row.correlation_group, 0.0) + row.stop_risk
    corr = tuple(sorted(groups.items()))
    available_margin = max(0.0, snapshot.equity - snapshot.used_margin)
    margin_level = (snapshot.equity / snapshot.used_margin * 100.0) if snapshot.used_margin > 0 else None
    blockers: list[str] = []
    daily_remaining = daily_used = max_remaining = max_used = None
    if evaluation_time_utc is None:
        blockers.append("evaluation_time_missing")
    else:
        evaluated_at = _utc(evaluation_time_utc, "evaluation_time_utc")
        age = (evaluated_at - now).total_seconds()
        if age < 0 or age > max_snapshot_age_seconds:
            blockers.append("snapshot_stale_or_future")
    if rules is not None:
        try:
            reset_at = _latest_reset_utc(now, rules.timezone_name, rules.daily_reset_local)
        except AccountGuardError:
            reset_at = None
            blockers.append("daily_reset_dst_ambiguous_or_nonexistent")
        if reset_at is None:
            pass
        elif snapshot.daily_reference_at_utc is None or _utc(snapshot.daily_reference_at_utc, "daily_reference_at_utc") < reset_at:
            blockers.append("daily_reference_missing_or_before_reset")
        else:
            reference = snapshot.daily_reference_equity if rules.daily_basis is MeasurementBasis.EQUITY else snapshot.daily_reference_balance
            current = snapshot.equity if rules.daily_basis is MeasurementBasis.EQUITY else snapshot.balance
            if reference is None:
                blockers.append("daily_reference_basis_missing")
            else:
                daily_used = max(0.0, reference - current)
                daily_limit = _limit_amount(rules.daily_limit_kind, rules.daily_limit_value, reference)
                daily_remaining = max(0.0, daily_limit - daily_used)
        if rules.max_dd_mode is DrawdownMode.STATIC:
            anchor = profile.initial_balance
        else:
            anchor = snapshot.high_watermark_equity if rules.max_dd_basis is MeasurementBasis.EQUITY else snapshot.high_watermark_balance
            if anchor is None:
                blockers.append("trailing_high_watermark_missing")
        current = snapshot.equity if rules.max_dd_basis is MeasurementBasis.EQUITY else snapshot.balance
        if anchor is not None and anchor < current:
            blockers.append("trailing_high_watermark_below_current_value")
        elif anchor is not None:
            max_used = max(0.0, anchor - current)
            max_limit = _limit_amount(rules.max_dd_kind, rules.max_dd_value, anchor)
            max_remaining = max(0.0, max_limit - max_used)
        if daily_remaining is not None and daily_remaining <= 0:
            blockers.append("daily_drawdown_limit_reached")
        if max_remaining is not None and max_remaining <= 0:
            blockers.append("maximum_drawdown_limit_reached")
    margin_level_pct = margin_level
    if margin_level_pct is not None and margin_level_pct <= profile.margin_call_level_pct:
        blockers.append("margin_call_threshold_reached")
    if snapshot.equity <= 0:
        blockers.append("non_positive_equity")
    compliance = "BLOCKED" if blockers else ("PASS" if profile.account_type is AccountType.REAL else "PASS_VERIFIED_RULESET")
    survival = "CRITICAL" if blockers else ("WARNING" if margin_level_pct is not None and margin_level_pct < profile.margin_call_level_pct * 1.5 else "HEALTHY")
    guard = GuardResult(daily_remaining, max_remaining, daily_used, max_used,
        available_margin, margin_level_pct, open_risk, corr, compliance, tuple(sorted(set(blockers))))
    max_position_size = None
    if position_size_request is not None:
        if account_risk_cap_pct is None or portfolio_remaining_risk is None:
            raise AccountGuardError("position_size_requires_account_and_portfolio_risk_caps")
        max_position_size = calculate_position_size(
            profile, snapshot, guard, position_size_request,
            account_risk_cap_pct=account_risk_cap_pct,
            portfolio_remaining_risk=portfolio_remaining_risk,
        )
    twin = AccountTwin(
        profile.account_id, snapshot.as_of_utc, snapshot.equity, snapshot.balance,
        snapshot.floating_pnl, daily_remaining, max_remaining, open_risk,
        available_margin, max_position_size, snapshot.consecutive_losses, corr,
        compliance, "NOT_ASSESSED", survival, tuple(sorted(set(blockers))),
    )
    return twin, guard


def _blocked_twin(profile: AccountProfile, snapshot: AccountSnapshot, reason: str) -> tuple[AccountTwin, GuardResult]:
    blockers = (reason,)
    twin = AccountTwin(profile.account_id, snapshot.as_of_utc, snapshot.equity,
        snapshot.balance, snapshot.floating_pnl, None, None, snapshot.open_stop_risk,
        max(0.0, snapshot.equity - snapshot.used_margin), None,
        snapshot.consecutive_losses, (), "BLOCKED", "NOT_ASSESSED", "CRITICAL", blockers)
    guard = GuardResult(None, None, None, None, twin.available_margin, None,
        snapshot.open_stop_risk, (), "BLOCKED", blockers)
    return twin, guard


def calculate_position_size(
    profile: AccountProfile,
    snapshot: AccountSnapshot,
    guard: GuardResult,
    request: PositionSizeRequest,
    *,
    account_risk_cap_pct: float,
    portfolio_remaining_risk: float,
    daily_loss_used: float | None = None,
    daily_loss_limit: float | None = None,
    spread_points: float | None = None,
    max_spread_points: float | None = None,
) -> float:
    """Size a position; optional throttles mirror the EA dynamic risk sizing.

    When daily_loss_used/daily_loss_limit are supplied the remaining risk is
    scaled by daily_drawdown_throttle; when spread_points/max_spread_points are
    supplied it is scaled by spread_risk_multiplier. Each pair is all-or-none.
    """
    request.validate()
    if (daily_loss_used is None) != (daily_loss_limit is None):
        raise AccountGuardError("daily_loss_throttle_inputs_must_be_paired")
    if (spread_points is None) != (max_spread_points is None):
        raise AccountGuardError("spread_throttle_inputs_must_be_paired")
    throttle = 1.0
    if daily_loss_used is not None:
        throttle *= daily_drawdown_throttle(daily_loss_used, daily_loss_limit)
    if spread_points is not None:
        throttle *= spread_risk_multiplier(spread_points, max_spread_points)
    account_risk_cap_pct = _number("account_risk_cap_pct", account_risk_cap_pct, positive=True)
    if account_risk_cap_pct > 100:
        raise AccountGuardError("account_risk_cap_pct_over_100")
    portfolio_remaining_risk = _number("portfolio_remaining_risk", portfolio_remaining_risk, minimum=0)
    if guard.compliance_status == "BLOCKED" or guard.blockers:
        return 0.0
    risk_cap = snapshot.equity * account_risk_cap_pct / 100.0
    remaining_caps = [request.risk_budget, risk_cap, portfolio_remaining_risk]
    if guard.daily_loss_remaining is not None:
        remaining_caps.append(guard.daily_loss_remaining)
    if guard.maximum_drawdown_remaining is not None:
        remaining_caps.append(guard.maximum_drawdown_remaining)
    remaining = (min(remaining_caps) - guard.open_risk) * throttle
    total_cost_per_lot = (request.transaction_cost_per_lot + request.commission_per_lot
        + request.swap_per_lot + request.spread_cost_per_lot + request.slippage_cost_per_lot
        + request.funding_cost_per_lot + request.market_impact_cost_per_lot)
    risk_per_lot = request.stop_distance_price * request.value_per_price_per_lot + total_cost_per_lot
    if risk_per_lot <= 0:
        raise AccountGuardError("risk_per_lot_must_be_positive")
    risk_lots = max(0.0, remaining) / risk_per_lot
    margin_lots = guard.available_margin / request.margin_per_lot
    raw = min(risk_lots, margin_lots, request.maximum_volume)
    stepped = math.floor((raw + 1e-12) / request.volume_step) * request.volume_step
    if stepped + 1e-12 < request.minimum_volume:
        return 0.0
    return round(stepped, 8)


@dataclass(frozen=True)
class TradeProposal:
    order_id: str
    account_id: str
    instrument_id: str
    side: str
    requested_volume: float
    stop_distance_price: float
    value_per_price_per_lot: float
    transaction_cost_per_lot: float
    margin_per_lot: float
    correlation_group: str
    trigger_confirmed: bool
    source_data_valid: bool
    commission_per_lot: float = 0.0
    swap_per_lot: float = 0.0
    spread_cost_per_lot: float = 0.0
    slippage_cost_per_lot: float = 0.0
    funding_cost_per_lot: float = 0.0
    market_impact_cost_per_lot: float = 0.0


@dataclass(frozen=True)
class PermissionDecision:
    order_id: str
    status: PermissionStatus
    maximum_volume: float
    reason: str
    request_hash: str
    requires_human_approval: bool = True


class TradePermissionGateway:
    """Pre-trade policy gate only; it never sends, modifies or closes orders."""
    def __init__(self) -> None:
        self._decisions: dict[str, PermissionDecision] = {}
        self._emergency_locks: set[str] = set()

    def set_emergency_lock(self, account_id: str, *, enabled: bool) -> None:
        if not isinstance(account_id, str) or not account_id.strip() or not isinstance(enabled, bool):
            raise AccountGuardError("emergency_lock_input_invalid")
        if enabled:
            self._emergency_locks.add(account_id.casefold())
        else:
            self._emergency_locks.discard(account_id.casefold())

    def evaluate(
        self, proposal: TradeProposal, *, profile: AccountProfile,
        snapshot: AccountSnapshot, guard: GuardResult,
        maximum_volume: float, rules: AccountLimitPolicy | None,
        max_rules_age_days: int = 90,
    ) -> PermissionDecision:
        if not isinstance(proposal, TradeProposal):
            raise AccountGuardError("trade_proposal_required")
        profile.validate()
        snapshot.validate()
        if isinstance(max_rules_age_days, bool) or not isinstance(max_rules_age_days, int) or max_rules_age_days < 0:
            raise AccountGuardError("max_rules_age_days_invalid")
        for name in ("stop_distance_price", "value_per_price_per_lot", "margin_per_lot"):
            _number(name, getattr(proposal, name), positive=True)
        for name in ("transaction_cost_per_lot", "commission_per_lot", "swap_per_lot",
                     "spread_cost_per_lot", "slippage_cost_per_lot",
                     "funding_cost_per_lot", "market_impact_cost_per_lot"):
            _number(name, getattr(proposal, name), minimum=0)
        if not isinstance(proposal.trigger_confirmed, bool) or not isinstance(proposal.source_data_valid, bool):
            raise AccountGuardError("proposal_validation_flags_must_be_boolean")
        if not isinstance(proposal.correlation_group, str) or not proposal.correlation_group.strip():
            raise AccountGuardError("proposal_correlation_group_required")
        payload = {
            "order_id": proposal.order_id, "account_id": proposal.account_id,
            "instrument_id": proposal.instrument_id, "side": proposal.side,
            "requested_volume": proposal.requested_volume,
            "stop_distance_price": proposal.stop_distance_price,
            "value_per_price_per_lot": proposal.value_per_price_per_lot,
            "transaction_cost_per_lot": proposal.transaction_cost_per_lot,
            "margin_per_lot": proposal.margin_per_lot,
            "correlation_group": proposal.correlation_group,
            "commission_per_lot": proposal.commission_per_lot,
            "swap_per_lot": proposal.swap_per_lot,
            "spread_cost_per_lot": proposal.spread_cost_per_lot,
            "slippage_cost_per_lot": proposal.slippage_cost_per_lot,
            "funding_cost_per_lot": proposal.funding_cost_per_lot,
            "market_impact_cost_per_lot": proposal.market_impact_cost_per_lot,
            "trigger_confirmed": proposal.trigger_confirmed,
            "source_data_valid": proposal.source_data_valid,
        }
        request_hash = _hash(payload)
        key = proposal.order_id
        if not isinstance(key, str) or not key.strip():
            raise AccountGuardError("order_id_required")
        prior = self._decisions.get(key)
        if prior:
            if prior.request_hash != request_hash:
                return PermissionDecision(key, PermissionStatus.BLOCKED, 0.0,
                    "duplicate_order_id_payload_mismatch", request_hash)
            return prior
        def finish(status: PermissionStatus, volume: float, reason: str) -> PermissionDecision:
            decision = PermissionDecision(key, status, volume, reason, request_hash)
            self._decisions[key] = decision
            return decision
        if proposal.account_id != profile.account_id or snapshot.account_id != profile.account_id:
            return finish(PermissionStatus.BLOCKED, 0.0, "account_identity_mismatch")
        if key in self._emergency_locks or profile.account_id.casefold() in self._emergency_locks:
            return finish(PermissionStatus.EMERGENCY_LOCK, 0.0, "account_emergency_lock_active")
        if profile.account_type is AccountType.DEMO:
            return finish(PermissionStatus.BLOCKED, 0.0, "demo_account_execution_disabled")
        if profile.profile_id is not None:
            return finish(PermissionStatus.BLOCKED, 0.0, "account_profile_execution_disabled_in_this_stage")
        if profile.account_type is AccountType.PROP and not isinstance(rules, PropRuleSet):
            return finish(PermissionStatus.RULE_UNVERIFIED, 0.0, "official_prop_rules_not_verified")
        if profile.account_type is AccountType.REAL and not isinstance(rules, AccountLimitPolicy):
            return finish(PermissionStatus.INSUFFICIENT_DATA, 0.0, "account_risk_policy_missing")
        if rules is not None:
            try:
                rules.validate()
            except AccountGuardError:
                return finish(PermissionStatus.RULE_UNVERIFIED, 0.0, "account_rules_validation_failed")
            rules_age = (_utc(snapshot.as_of_utc, "snapshot_as_of_utc") - _utc(rules.retrieved_at_utc, "rules_retrieved_at_utc")).total_seconds()
            if (rules.ruleset_id != profile.ruleset_id
                    or rules.firm.casefold() != profile.broker_or_firm.casefold()
                    or rules.timezone_name != profile.timezone_name
                    or rules.daily_reset_local != profile.daily_reset_local
                    or _utc(snapshot.as_of_utc, "snapshot_as_of_utc") < _utc(rules.effective_from_utc, "rules_effective_from_utc")
                    or rules_age < 0 or rules_age > max_rules_age_days * 86400):
                return finish(PermissionStatus.RULE_UNVERIFIED, 0.0, "account_rules_not_pinned_current_or_fresh")
        if guard.compliance_status == "BLOCKED" or guard.blockers:
            return finish(PermissionStatus.BLOCKED, 0.0, "account_guard_blocked")
        if not proposal.source_data_valid:
            return finish(PermissionStatus.INSUFFICIENT_DATA, 0.0, "market_data_not_validated")
        if not proposal.trigger_confirmed:
            return finish(PermissionStatus.WAIT, 0.0, "entry_trigger_not_confirmed")
        if proposal.side not in {"BUY", "SELL"}:
            return finish(PermissionStatus.BLOCKED, 0.0, "trade_side_invalid")
        requested = _number("requested_volume", proposal.requested_volume, positive=True)
        max_vol = _number("maximum_volume", maximum_volume, minimum=0)
        if max_vol <= 0:
            return finish(PermissionStatus.BLOCKED, 0.0, "no_permissible_position_size")
        if requested > max_vol:
            return finish(PermissionStatus.APPROVED_WITH_LIMITS, max_vol, "volume_reduced_to_guard_limit")
        return finish(PermissionStatus.APPROVED, requested, "all_pre_trade_guards_passed_human_approval_still_required")


def assess_payout_eligibility(rules: PropRuleSet, snapshot: AccountSnapshot, *, now_utc: str) -> str:
    rules.validate()
    snapshot.validate()
    now = _utc(now_utc, "now_utc")
    if snapshot.total_profit is None or snapshot.trading_days < rules.payout_minimum_days:
        return "NOT_ELIGIBLE_INSUFFICIENT_DATA_OR_TRADING_DAYS"
    if snapshot.total_profit < rules.payout_minimum_profit:
        return "NOT_ELIGIBLE_MINIMUM_PROFIT_NOT_MET"
    if rules.payout_consistency_pct is not None:
        if snapshot.best_day_profit is None or snapshot.total_profit <= 0:
            return "NOT_ELIGIBLE_CONSISTENCY_DATA_MISSING"
        if snapshot.best_day_profit / snapshot.total_profit * 100.0 > rules.payout_consistency_pct:
            return "NOT_ELIGIBLE_CONSISTENCY_RULE"
    if snapshot.last_payout_at_utc is not None:
        from datetime import timedelta
        if (now - _utc(snapshot.last_payout_at_utc, "last_payout_at_utc")).days < rules.payout_wait_days:
            return "WAIT_PAYOUT_WINDOW"
    return "ELIGIBILITY_CANDIDATE_SUBJECT_TO_FIRM_CONFIRMATION"


def aggregate_multi_account_risk(account_risks: Mapping[str, float], *, correlation_groups: Mapping[str, str]) -> tuple[float, tuple[tuple[str, float], ...]]:
    if set(account_risks) != set(correlation_groups):
        raise AccountGuardError("multi_account_risk_and_correlation_keys_must_match")
    groups: dict[str, float] = {}
    total = 0.0
    for account_id, value in account_risks.items():
        risk = _number(f"risk_{account_id}", value, minimum=0)
        group = correlation_groups[account_id]
        if not isinstance(group, str) or not group.strip():
            raise AccountGuardError("correlation_group_required")
        total += risk
        groups[group] = groups.get(group, 0.0) + risk
    return total, tuple(sorted(groups.items()))


def emergency_protection_state(*, pause_new_orders: bool, emergency_close_reviewed: bool) -> dict[str, bool]:
    """Separate new-order lock from human-reviewed emergency-close authorization."""
    if not isinstance(pause_new_orders, bool) or not isinstance(emergency_close_reviewed, bool):
        raise AccountGuardError("emergency_protection_flags_must_be_boolean")
    return {
        "new_orders_paused": pause_new_orders,
        "emergency_close_reviewed": emergency_close_reviewed,
        "automatic_liquidation_enabled": False,
    }


def persist_account_twin(
    journal: object, twin: AccountTwin, *, actor_ref: str,
    recorded_at_utc: str, event_id: str, idempotency_key: str,
):
    """Persist an immutable account snapshot into the local Phase 3 journal."""
    from dataclasses import asdict
    from mgx.phase3_runtime import Phase3Journal
    if not isinstance(journal, Phase3Journal):
        raise AccountGuardError("phase3_journal_required")
    if not isinstance(twin, AccountTwin):
        raise AccountGuardError("account_twin_required")
    payload = asdict(twin)
    payload["correlation_exposure"] = [list(row) for row in twin.correlation_exposure]
    payload["blockers"] = list(twin.blockers)
    return journal.append(
        event_id=event_id, event_type="account_twin_snapshot",
        subject_id=twin.account_id, actor_ref=actor_ref,
        recorded_at_utc=recorded_at_utc, idempotency_key=idempotency_key,
        payload=payload,
    )



# ---------------------------------------------------------------------------
# Dynamic risk throttle shared with MGX_Risk_Manager.mq5 (parity-tested).
# ---------------------------------------------------------------------------

DAILY_DD_THROTTLE_REDUCE_AT = 0.50   # fraction of profile daily-loss limit used
DAILY_DD_THROTTLE_BLOCK_AT = 0.80
DAILY_DD_THROTTLE_REDUCED_MULTIPLIER = 0.50
SPREAD_THROTTLE_START_RATIO = 0.50   # spread / max spread where reduction starts
SPREAD_THROTTLE_FLOOR_MULTIPLIER = 0.50  # multiplier when spread == max spread

# Mirrors MGX_ProfileLimits() in the EA. Non-DEMO rows are inert placeholders:
# they stay BLOCKED until a versioned PropRuleSet / AccountLimitPolicy exists.
EA_PROFILE_LIMITS: dict[str, dict[str, float | int | bool]] = {
    "DEMO": {"eligible": True, "max_risk_pct": 0.50, "daily_loss_pct": 1.0, "max_dd_pct": 5.0, "max_positions": 3},
    "PROP_CHALLENGE": {"eligible": False, "max_risk_pct": 0.25, "daily_loss_pct": 2.0, "max_dd_pct": 4.0, "max_positions": 2},
    "PROP_FUNDED": {"eligible": False, "max_risk_pct": 0.25, "daily_loss_pct": 2.0, "max_dd_pct": 4.0, "max_positions": 2},
    "PERSONAL_REAL": {"eligible": False, "max_risk_pct": 0.25, "daily_loss_pct": 1.0, "max_dd_pct": 5.0, "max_positions": 2},
}


def daily_drawdown_throttle(daily_loss_used: float, daily_loss_limit: float) -> float:
    """1.0 below 50% of the daily-loss limit, 0.5 from 50% to <80%, 0.0 at >=80%.

    Invalid or non-positive limits fail closed to 0.0.
    """
    try:
        used = float(daily_loss_used)
        limit = float(daily_loss_limit)
    except (TypeError, ValueError):
        return 0.0
    if isinstance(daily_loss_used, bool) or isinstance(daily_loss_limit, bool) \
            or not math.isfinite(used) or not math.isfinite(limit) or limit <= 0:
        return 0.0
    ratio = max(0.0, used) / limit
    if ratio >= DAILY_DD_THROTTLE_BLOCK_AT:
        return 0.0
    if ratio >= DAILY_DD_THROTTLE_REDUCE_AT:
        return DAILY_DD_THROTTLE_REDUCED_MULTIPLIER
    return 1.0


def spread_risk_multiplier(spread_points: float, max_spread_points: float) -> float:
    """1.0 up to 50% of max spread, linear down to 0.5 at max spread, 0.0 above."""
    try:
        spread = float(spread_points)
        maximum = float(max_spread_points)
    except (TypeError, ValueError):
        return 0.0
    if isinstance(spread_points, bool) or isinstance(max_spread_points, bool) \
            or not math.isfinite(spread) or not math.isfinite(maximum) or maximum <= 0 or spread < 0:
        return 0.0
    ratio = spread / maximum
    if ratio > 1.0:
        return 0.0
    if ratio <= SPREAD_THROTTLE_START_RATIO:
        return 1.0
    span = 1.0 - SPREAD_THROTTLE_START_RATIO
    return 1.0 - (ratio - SPREAD_THROTTLE_START_RATIO) / span * (1.0 - SPREAD_THROTTLE_FLOOR_MULTIPLIER)


def dynamic_risk_multiplier(*, daily_loss_used: float, daily_loss_limit: float,
                            spread_points: float, max_spread_points: float) -> float:
    return daily_drawdown_throttle(daily_loss_used, daily_loss_limit) * spread_risk_multiplier(spread_points, max_spread_points)

