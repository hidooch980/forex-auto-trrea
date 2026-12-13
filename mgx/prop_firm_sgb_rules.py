"""Sarmayegozar Bartar (SGB) prop-firm rule definitions and evaluator.

Offline, deterministic rule model, used like mgx.ftmo_compliance. It never connects
to SGB, MT5 or a broker and never activates rules or execution
(execution_allowed is always False). Every number below was read from the
official SGB pages listed in OFFICIAL_SOURCES on RETRIEVED_AT_UTC; re-verify
before relying on it, because SGB states that only its written website rules
are authoritative and that they can change.

Important: SGB rules state that automated-trading expert advisors are NOT
permitted (money-management EAs are). The MGX EA therefore treats any SGB rule
set as monitor / money-management only and never originates entries on it.
"""
from __future__ import annotations

from math import isfinite
from typing import Mapping

SGB_FIRM_ID = "sarmayegozar_bartar"
RETRIEVED_AT_UTC = "2026-12-13T18:37:13Z"
OFFICIAL_SOURCES = {
    "general_rules": "https://sarmayegozarebartar.com/select-the-rules/",
    "plan_a_rules": "https://sarmayegozarebartar.com/rulesca/",
    "plan_b_rules": "https://sarmayegozarebartar.com/rulescb/",
    "faq": "https://sarmayegozarebartar.com/faq/",
    "plan_a_accounts": "https://sarmayegozarebartar.com/plan-a/",
    "plan_b_accounts": "https://sarmayegozarebartar.com/plan-b/",
}
# SHA-256 of the tag-stripped text extracted from each page at retrieval time.
SOURCE_TEXT_SHA256 = {
    "general_rules": "bf6aafdf58659d0f787a9c0092a2700e3dd4f5efe5a27155518711088b0bc035",
    "plan_a_rules": "be89f9bb1c50e777b2e5f432e3dc050abd05dfa8b0f6b08d9087e409721ed611",
    "plan_b_rules": "ab242a350403637887da4f7dc2b1874b20ba1d7e96dd533768e7564885576f58",
    "faq": "fb19768393a53373422d14b6f63ccd39e5b86aae50e5bcc51273789312376ea0",
}

ACCOUNT_SIZES = (1_000, 2_500, 5_000, 10_000, 25_000, 50_000, 100_000, 200_000)
# Website notice at retrieval: Plan A on sale 1k-10k, Plan B 1k-200k.
PLAN_SIZES_ON_SALE = {
    "plan_a": (1_000, 2_500, 5_000, 10_000),
    "plan_b": ACCOUNT_SIZES,
}

DAILY_DRAWDOWN_PCT = 5.0        # of balance at broker-server 00:00; balance AND equity
MAX_DRAWDOWN_PCT = 12.0         # of INITIAL balance, static; balance AND equity
OPEN_RISK_PCT_STANDARD = 3.0    # 1k, 2.5k, 5k, 10k, 25k, 50k
OPEN_RISK_PCT_LARGE = 2.0       # 100k, 200k
LARGE_ACCOUNT_SIZES = (100_000, 200_000)
# Misuse (account rolling, multiple accounts for gambling) can lead SGB to cut
# risk to 1% or leverage to 1:10. "This rule only applies to 50k, 100k, 200k."
ABUSE_PENALTY_SIZES = (50_000, 100_000, 200_000)
ABUSE_PENALTY_RISK_PCT = 1.0
ABUSE_PENALTY_LEVERAGE = 10
TICK_SCALP_MAX_SECONDS = 30     # profitable trades closed in under 30 s
TICK_SCALP_MAX_SHARE_OF_TARGET_PCT = 20.0
INACTIVITY_MAX_DAYS = 30        # first trade after order, and gap between trades
MAX_ACTIVE_ACCOUNTS = 2
MAX_ACTIVE_ALLOCATION_USD = 250_000
LEVERAGE = {"fx": 100, "metals": 100, "indices": 100, "dow_jones": 50, "oil": 20, "crypto": 10}

AUTOMATED_TRADING_EA_ALLOWED = False   # "استفاده از اکسپرت های معامله گر خودکار مجاز نمیباشد"
MONEY_MANAGEMENT_EA_ALLOWED = True
VPS_ALLOWED = False
COPY_TRADING_BETWEEN_OWN_ACCOUNTS_ALLOWED = True

PLANS = {
    "plan_a": {
        "profit_targets_pct": {"phase_1": 8.0, "phase_2": 4.0},
        "phase_deadline_days": {"phase_1": 30, "phase_2": 60},
        "phase_1_extension_days": 10,   # once, on request, phase 1 only
        "minimum_trading_days": 5,
        "profit_split": "80% for the first two months, up to 85% from month three",
    },
    "plan_b": {
        "profit_targets_pct": {"phase_1": 10.0, "phase_2": 5.0},
        "phase_deadline_days": {},
        "phase_1_extension_days": 0,
        "minimum_trading_days": 3,
        "profit_split": "75% first payout, 80% payouts 2-6, 90% from payout 7",
    },
}
PHASES = ("phase_1", "phase_2", "sgb_funded")

# Recommended MGX EA safety buffers (always stricter than the hard rules).
EA_BUFFER_DAILY_STOP_PCT = 4.0
EA_BUFFER_TOTAL_STOP_PCT = 10.0
EA_BUFFER_OPEN_RISK_PCT_STANDARD = 2.5
EA_BUFFER_OPEN_RISK_PCT_LARGE = 1.7


def _size(account_size: float) -> int:
    try:
        value = float(account_size)
    except (TypeError, ValueError) as exc:
        raise ValueError("account_size must be numeric") from exc
    if not isfinite(value) or int(value) != value or int(value) not in ACCOUNT_SIZES:
        raise ValueError(f"account_size must be one of {ACCOUNT_SIZES}")
    return int(value)


def _positive(value: float, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be numeric") from exc
    if not isfinite(number) or number <= 0:
        raise ValueError(f"{name} must be a finite positive number")
    return number


def open_risk_limit_pct(account_size: float, *, abuse_penalty: bool = False) -> float:
    size = _size(account_size)
    limit = OPEN_RISK_PCT_LARGE if size in LARGE_ACCOUNT_SIZES else OPEN_RISK_PCT_STANDARD
    if abuse_penalty and size in ABUSE_PENALTY_SIZES:
        limit = min(limit, ABUSE_PENALTY_RISK_PCT)
    return limit


def ea_open_risk_buffer_pct(account_size: float) -> float:
    size = _size(account_size)
    return EA_BUFFER_OPEN_RISK_PCT_LARGE if size in LARGE_ACCOUNT_SIZES else EA_BUFFER_OPEN_RISK_PCT_STANDARD


def daily_floor(day_start_balance: float, pct: float = DAILY_DRAWDOWN_PCT) -> float:
    return round(_positive(day_start_balance, "day_start_balance") * (1.0 - pct / 100.0), 2)


def total_floor(initial_balance: float, pct: float = MAX_DRAWDOWN_PCT) -> float:
    return round(_positive(initial_balance, "initial_balance") * (1.0 - pct / 100.0), 2)


def open_risk_floor(current_balance: float, account_size: float, *, abuse_penalty: bool = False) -> float:
    pct = open_risk_limit_pct(account_size, abuse_penalty=abuse_penalty)
    return round(_positive(current_balance, "balance") * (1.0 - pct / 100.0), 2)


def profit_target_amount(plan: str, phase: str, initial_balance: float) -> float | None:
    if plan not in PLANS:
        raise ValueError("plan must be plan_a or plan_b")
    if phase not in PHASES:
        raise ValueError(f"phase must be one of {PHASES}")
    pct = PLANS[plan]["profit_targets_pct"].get(phase)
    if pct is None:
        return None
    return round(_positive(initial_balance, "initial_balance") * pct / 100.0, 2)


def tick_scalp_profit_cap(plan: str, phase: str, initial_balance: float,
                          *, final_profit: float | None = None) -> float:
    """20% of the phase target, or of the withdrawable profit on the SGB account."""
    target = profit_target_amount(plan, phase, initial_balance)
    if target is None:
        if final_profit is None:
            raise ValueError("sgb_funded requires final_profit")
        target = max(0.0, float(final_profit))
    return round(target * TICK_SCALP_MAX_SHARE_OF_TARGET_PCT / 100.0, 2)


def is_tick_scalp(duration_seconds: float, profit: float) -> bool:
    return float(profit) > 0 and float(duration_seconds) < TICK_SCALP_MAX_SECONDS


def crypto_order_allowed(*, is_crypto: bool, global_market_open: bool) -> bool:
    """No crypto order activation while the global (FX) market is closed at the weekend."""
    return (not is_crypto) or bool(global_market_open)


def ea_mode_allowed(mode: str) -> bool:
    if mode == "automated_trading":
        return AUTOMATED_TRADING_EA_ALLOWED
    if mode == "money_management":
        return MONEY_MANAGEMENT_EA_ALLOWED
    raise ValueError("mode must be automated_trading or money_management")


def evaluate_account(plan: str, phase: str, snapshot: Mapping) -> dict:
    """Evaluate one SGB account snapshot.

    Required: initial_balance (an SGB size), balance, equity, day_start_balance.
    Optional: lowest_balance_today, lowest_equity_today, trading_days,
    days_since_first_trade, tick_scalp_profit, abuse_penalty.
    Touching 5% daily or 12% total is a breach even with slippage and even if
    the account recovers, so the lowest observed values are used when given.
    """
    if plan not in PLANS:
        raise ValueError("plan must be plan_a or plan_b")
    if phase not in PHASES:
        raise ValueError(f"phase must be one of {PHASES}")
    size = _size(snapshot.get("initial_balance"))
    initial = float(size)
    balance = _positive(snapshot.get("balance"), "balance")
    equity = _positive(snapshot.get("equity"), "equity")
    day_start = _positive(snapshot.get("day_start_balance"), "day_start_balance")
    low_balance = min(balance, float(snapshot.get("lowest_balance_today", balance)))
    low_equity = min(equity, float(snapshot.get("lowest_equity_today", equity)))
    lowest = min(low_balance, low_equity)
    abuse = bool(snapshot.get("abuse_penalty", False))

    d_floor = daily_floor(day_start)
    t_floor = total_floor(initial)
    r_pct = open_risk_limit_pct(size, abuse_penalty=abuse)
    r_floor = open_risk_floor(balance, size, abuse_penalty=abuse)

    violations: list[str] = []
    if lowest < d_floor:
        violations.append("DAILY_DRAWDOWN")
    if lowest < t_floor:
        violations.append("MAX_DRAWDOWN")
    review_flags: list[str] = []
    if equity < r_floor:
        # Breach unless caused by slippage; SGB reviews it at phase/payout request.
        review_flags.append("OPEN_RISK_LIMIT_EXCEEDED")

    rules = PLANS[plan]
    target_pct = rules["profit_targets_pct"].get(phase)
    target_amount = None if target_pct is None else round(initial * target_pct / 100.0, 2)
    target_reached = target_amount is not None and max(balance, equity) - initial >= target_amount

    deadline = rules["phase_deadline_days"].get(phase)
    days_used = snapshot.get("days_since_first_trade")
    deadline_expired = False
    if deadline is not None and days_used is not None:
        if float(days_used) < 0:
            raise ValueError("days_since_first_trade cannot be negative")
        deadline_expired = float(days_used) > deadline

    trading_days = int(snapshot.get("trading_days", 0))
    if trading_days < 0:
        raise ValueError("trading_days cannot be negative")
    min_days = rules["minimum_trading_days"] if phase != "sgb_funded" else 0

    tick_profit = float(snapshot.get("tick_scalp_profit", 0.0))
    tick_cap = None if target_amount is None else round(target_amount * TICK_SCALP_MAX_SHARE_OF_TARGET_PCT / 100.0, 2)
    if tick_cap is not None and tick_profit > tick_cap:
        review_flags.append("TICK_SCALP_SHARE_EXCEEDED")

    can_open = not violations and not review_flags and not target_reached and not deadline_expired
    return {
        "firm_id": SGB_FIRM_ID, "plan": plan, "phase": phase, "account_size": size,
        "breached": bool(violations), "violations": violations, "review_flags": review_flags,
        "daily_floor": d_floor, "total_floor": t_floor,
        "open_risk_limit_pct": r_pct, "open_risk_floor": r_floor,
        "profit_target_pct": target_pct, "profit_target_amount": target_amount,
        "target_reached_stop_trading": target_reached,
        "phase_deadline_days": deadline, "deadline_expired": deadline_expired,
        "minimum_trading_days": min_days, "trading_days": trading_days,
        "minimum_days_satisfied": trading_days >= min_days,
        "tick_scalp_profit_cap": tick_cap,
        "can_open_new_trade": can_open,
        "automated_trading_ea_allowed": AUTOMATED_TRADING_EA_ALLOWED,
        "execution_allowed": False,
        "rules_activated": False,
        "source": OFFICIAL_SOURCES["general_rules"],
        "retrieved_at_utc": RETRIEVED_AT_UTC,
    }
