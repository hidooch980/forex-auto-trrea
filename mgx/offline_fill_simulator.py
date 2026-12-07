"""Conservative offline OHLC bid/ask fill simulation.

This is a deterministic research simulator over caller-supplied historical
quotes. It is not a broker fill model, does not fetch prices, and cannot
authorize or submit orders. Ambiguous stop/target touches are resolved
conservatively as stop-first.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from typing import Iterable

from mgx.strategy_validation import StrategyTradeResult


class FillSimulationError(ValueError):
    """Invalid historical quote, trade plan or fill simulation."""


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise FillSimulationError(f"{field}_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise FillSimulationError(f"{field}_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise FillSimulationError(f"{field}_must_be_utc")
    return parsed.astimezone(timezone.utc)


def _number(value: float, field: str, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise FillSimulationError(f"{field}_must_be_finite")
    result = float(value)
    if positive and result <= 0:
        raise FillSimulationError(f"{field}_must_be_positive")
    if not positive and result < 0:
        raise FillSimulationError(f"{field}_must_be_nonnegative")
    return result


@dataclass(frozen=True)
class QuoteBar:
    bar_id: str
    instrument_id: str
    dataset_id: str
    dataset_hash: str
    start_time_utc: str
    end_time_utc: str
    bid_open: float
    bid_high: float
    bid_low: float
    bid_close: float
    ask_open: float
    ask_high: float
    ask_low: float
    ask_close: float
    source_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]

    def validate(self) -> None:
        for name in ("bar_id", "instrument_id", "dataset_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise FillSimulationError(f"{name}_required")
        if not isinstance(self.dataset_hash, str) or len(self.dataset_hash) != 64:
            raise FillSimulationError("dataset_hash_must_be_sha256")
        try:
            int(self.dataset_hash, 16)
        except ValueError as exc:
            raise FillSimulationError("dataset_hash_must_be_sha256") from exc
        start, end = _utc(self.start_time_utc, "bar_start_time_utc"), _utc(self.end_time_utc, "bar_end_time_utc")
        if end <= start:
            raise FillSimulationError("bar_end_must_follow_start")
        for side in ("bid", "ask"):
            opened = _number(getattr(self, f"{side}_open"), f"{side}_open", positive=True)
            high = _number(getattr(self, f"{side}_high"), f"{side}_high", positive=True)
            low = _number(getattr(self, f"{side}_low"), f"{side}_low", positive=True)
            close = _number(getattr(self, f"{side}_close"), f"{side}_close", positive=True)
            if high < max(opened, close) or low > min(opened, close) or high < low:
                raise FillSimulationError(f"{side}_ohlc_inconsistent")
        for suffix in ("open", "high", "low", "close"):
            if getattr(self, f"ask_{suffix}") < getattr(self, f"bid_{suffix}"):
                raise FillSimulationError(f"crossed_{suffix}_quote")
        for name in ("source_ids", "evidence_ids"):
            values = getattr(self, name)
            if (not isinstance(values, tuple) or not values
                    or any(not isinstance(item, str) or not item.strip() for item in values)
                    or len(values) != len(set(values))):
                raise FillSimulationError(f"{name}_required_unique_tuple")


@dataclass(frozen=True)
class BacktestTradePlan:
    trade_id: str
    strategy_id: str
    instrument_id: str
    side: str
    signal_time_utc: str
    pnl_currency: str
    position_units: float
    contract_multiplier: float
    stop_loss: float
    take_profit: float
    max_holding_bars: int
    max_entry_delay_seconds: int
    commission_per_unit_per_side: float = 0.0
    slippage_price_per_side: float = 0.0
    market_impact_price_per_side: float = 0.0
    swap_cost_per_unit_per_day: float = 0.0
    funding_cost_per_unit_per_day: float = 0.0

    def validate(self) -> None:
        for name in ("trade_id", "strategy_id", "instrument_id", "pnl_currency"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise FillSimulationError(f"{name}_required")
        if len(self.pnl_currency) != 3 or not self.pnl_currency.isalpha():
            raise FillSimulationError("pnl_currency_must_be_three_letter_code")
        if self.side not in {"BUY", "SELL"}:
            raise FillSimulationError("side_must_be_BUY_or_SELL")
        _utc(self.signal_time_utc, "signal_time_utc")
        _number(self.position_units, "position_units", positive=True)
        _number(self.contract_multiplier, "contract_multiplier", positive=True)
        _number(self.stop_loss, "stop_loss", positive=True)
        _number(self.take_profit, "take_profit", positive=True)
        for name in ("max_holding_bars", "max_entry_delay_seconds"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise FillSimulationError(f"{name}_must_be_positive_integer")
        for name in ("commission_per_unit_per_side", "slippage_price_per_side",
                     "market_impact_price_per_side", "swap_cost_per_unit_per_day",
                     "funding_cost_per_unit_per_day"):
            _number(getattr(self, name), name)


@dataclass(frozen=True)
class FillSimulationResult:
    trade: StrategyTradeResult
    entry_fill_price: float
    exit_fill_price: float
    exit_reason: str
    bars_examined: int
    stop_target_ambiguous: bool
    model_assumptions: tuple[str, ...]
    simulation_hash: str
    human_approval_required: bool = True
    execution_allowed: bool = False


def simulate_trade(plan: BacktestTradePlan, bars: Iterable[QuoteBar]) -> FillSimulationResult:
    """Simulate one market-entry trade using only bars strictly after signal time.

    If stop and target are both touched in one OHLC bar, stop is assumed first.
    Stop gaps fill at the worse bar open; target gaps do not receive price
    improvement. Slippage and impact are fixed per-side price offsets.
    """
    if not isinstance(plan, BacktestTradePlan):
        raise FillSimulationError("backtest_trade_plan_required")
    plan.validate()
    rows = tuple(bars)
    if not rows:
        raise FillSimulationError("historical_quote_bars_required")
    previous_end = None
    dataset_identity = None
    for row in rows:
        if not isinstance(row, QuoteBar):
            raise FillSimulationError("bars_must_be_quote_bar_records")
        row.validate()
        if row.instrument_id != plan.instrument_id:
            raise FillSimulationError("bar_instrument_mismatch")
        start, end = _utc(row.start_time_utc, "bar_start_time_utc"), _utc(row.end_time_utc, "bar_end_time_utc")
        if previous_end is not None and start < previous_end:
            raise FillSimulationError("bars_must_be_chronological_and_non_overlapping")
        previous_end = end
        identity = (row.dataset_id, row.dataset_hash)
        if dataset_identity is None:
            dataset_identity = identity
        elif identity != dataset_identity:
            raise FillSimulationError("one_simulation_must_use_one_dataset_revision")

    signal_time = _utc(plan.signal_time_utc, "signal_time_utc")
    eligible = [
        (index, row) for index, row in enumerate(rows)
        if _utc(row.start_time_utc, "bar_start_time_utc") >= signal_time
    ]
    if not eligible:
        raise FillSimulationError("no_quote_bar_starts_after_signal_time")
    entry_index, entry_bar = eligible[0]
    entry_time = _utc(entry_bar.start_time_utc, "entry_time_utc")
    delay = (entry_time - signal_time).total_seconds()
    if delay > plan.max_entry_delay_seconds:
        raise FillSimulationError("entry_quote_arrived_after_maximum_delay")

    buy = plan.side == "BUY"
    direction = 1.0 if buy else -1.0
    units = float(plan.position_units)
    multiplier = float(plan.contract_multiplier)
    entry_spread = entry_bar.ask_open - entry_bar.bid_open
    entry_mid = (entry_bar.ask_open + entry_bar.bid_open) / 2.0
    side_entry = entry_bar.ask_open if buy else entry_bar.bid_open
    side_entry_fill = side_entry + plan.slippage_price_per_side + plan.market_impact_price_per_side if buy else side_entry - plan.slippage_price_per_side - plan.market_impact_price_per_side
    if side_entry_fill <= 0:
        raise FillSimulationError("entry_fill_price_nonpositive")

    if buy and not plan.stop_loss < entry_mid < plan.take_profit:
        raise FillSimulationError("buy_stop_and_target_must_bracket_entry_mid")
    if not buy and not plan.take_profit < entry_mid < plan.stop_loss:
        raise FillSimulationError("sell_stop_and_target_must_bracket_entry_mid")

    used = rows[entry_index:entry_index + plan.max_holding_bars]
    exit_reason = "MAX_HOLDING_BARS"
    exit_index = len(used) - 1
    exit_bar = used[-1]
    exit_side_price = exit_spread = exit_mid = None
    ambiguous = False

    for offset, bar in enumerate(used):
        if buy:
            stop_open = bar.bid_open <= plan.stop_loss
            target_open = bar.bid_open >= plan.take_profit
            stop_touch = bar.bid_low <= plan.stop_loss
            target_touch = bar.bid_high >= plan.take_profit
            if stop_open:
                exit_reason, exit_side_price = "STOP_GAP", min(plan.stop_loss, bar.bid_open)
                exit_spread = bar.ask_open - bar.bid_open
            elif target_open:
                exit_reason, exit_side_price = "TAKE_PROFIT_GAP", plan.take_profit
                exit_spread = bar.ask_open - bar.bid_open
            elif stop_touch and target_touch:
                ambiguous = True
                exit_reason, exit_side_price = "STOP_AMBIGUOUS_BAR", plan.stop_loss
                exit_spread = bar.ask_low - bar.bid_low
            elif stop_touch:
                exit_reason, exit_side_price = "STOP_LOSS", plan.stop_loss
                exit_spread = bar.ask_low - bar.bid_low
            elif target_touch:
                exit_reason, exit_side_price = "TAKE_PROFIT", plan.take_profit
                exit_spread = bar.ask_high - bar.bid_high
        else:
            stop_open = bar.ask_open >= plan.stop_loss
            target_open = bar.ask_open <= plan.take_profit
            stop_touch = bar.ask_high >= plan.stop_loss
            target_touch = bar.ask_low <= plan.take_profit
            if stop_open:
                exit_reason, exit_side_price = "STOP_GAP", max(plan.stop_loss, bar.ask_open)
                exit_spread = bar.ask_open - bar.bid_open
            elif target_open:
                exit_reason, exit_side_price = "TAKE_PROFIT_GAP", plan.take_profit
                exit_spread = bar.ask_open - bar.bid_open
            elif stop_touch and target_touch:
                ambiguous = True
                exit_reason, exit_side_price = "STOP_AMBIGUOUS_BAR", plan.stop_loss
                exit_spread = bar.ask_high - bar.bid_high
            elif stop_touch:
                exit_reason, exit_side_price = "STOP_LOSS", plan.stop_loss
                exit_spread = bar.ask_high - bar.bid_high
            elif target_touch:
                exit_reason, exit_side_price = "TAKE_PROFIT", plan.take_profit
                exit_spread = bar.ask_low - bar.bid_low
        if exit_side_price is not None:
            exit_index, exit_bar = offset, bar
            break

    if exit_side_price is None:
        exit_bar = used[-1]
        exit_index = len(used) - 1
        if buy:
            exit_side_price = exit_bar.bid_close
            exit_spread = exit_bar.ask_close - exit_bar.bid_close
        else:
            exit_side_price = exit_bar.ask_close
            exit_spread = exit_bar.ask_close - exit_bar.bid_close

    if exit_spread is None or exit_spread < 0:
        raise FillSimulationError("exit_quote_spread_invalid")
    exit_mid = exit_side_price + exit_spread / 2.0 if buy else exit_side_price - exit_spread / 2.0
    exit_fill = (
        exit_side_price - plan.slippage_price_per_side - plan.market_impact_price_per_side
        if buy else
        exit_side_price + plan.slippage_price_per_side + plan.market_impact_price_per_side
    )
    exit_time = _utc(exit_bar.end_time_utc, "exit_time_utc")
    holding_days = max(0.0, (exit_time - entry_time).total_seconds() / 86400.0)
    gross = direction * (exit_mid - entry_mid) * units * multiplier
    spread_cost = ((entry_spread + exit_spread) / 2.0) * units * multiplier
    commission_cost = plan.commission_per_unit_per_side * units * 2.0
    slippage_cost = plan.slippage_price_per_side * units * multiplier * 2.0
    impact_cost = plan.market_impact_price_per_side * units * multiplier * 2.0
    swap_cost = plan.swap_cost_per_unit_per_day * units * holding_days
    funding_cost = plan.funding_cost_per_unit_per_day * units * holding_days
    costs = (gross, spread_cost, commission_cost, slippage_cost, impact_cost, swap_cost, funding_cost)
    if not all(math.isfinite(value) for value in costs):
        raise FillSimulationError("simulation_result_overflow")

    used_bars = used[:exit_index + 1]
    source_ids = tuple(sorted({source for bar in used_bars for source in bar.source_ids}))
    evidence_ids = tuple(sorted({evidence for bar in used_bars for evidence in bar.evidence_ids}))
    if exit_fill <= 0:
        raise FillSimulationError("exit_fill_price_nonpositive")
    trade = StrategyTradeResult(
        trade_id=plan.trade_id,
        strategy_id=plan.strategy_id,
        instrument_id=plan.instrument_id,
        side=plan.side,
        entry_time_utc=entry_time.isoformat().replace("+00:00", "Z"),
        exit_time_utc=exit_time.isoformat().replace("+00:00", "Z"),
        feature_as_of_utc=signal_time.isoformat().replace("+00:00", "Z"),
        pnl_currency=plan.pnl_currency.upper(),
        gross_pnl=gross,
        spread_cost=spread_cost,
        commission_cost=commission_cost,
        swap_cost=swap_cost,
        funding_cost=funding_cost,
        slippage_cost=slippage_cost,
        market_impact_cost=impact_cost,
        dataset_id=entry_bar.dataset_id,
        dataset_hash=entry_bar.dataset_hash,
        source_ids=source_ids,
        evidence_ids=evidence_ids,
    )
    if not math.isfinite(trade.total_cost) or not math.isfinite(trade.net_pnl):
        raise FillSimulationError("net_result_overflow")
    audit = {
        "trade_id": plan.trade_id,
        "dataset_id": entry_bar.dataset_id,
        "dataset_hash": entry_bar.dataset_hash,
        "entry_time_utc": trade.entry_time_utc,
        "exit_time_utc": trade.exit_time_utc,
        "exit_reason": exit_reason,
        "bars_examined": len(used_bars),
        "stop_target_ambiguous": ambiguous,
        "gross_pnl": gross,
        "total_cost": trade.total_cost,
        "net_pnl": trade.net_pnl,
        "execution_allowed": False,
    }
    digest = hashlib.sha256(json.dumps(audit, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return FillSimulationResult(
        trade=trade,
        entry_fill_price=side_entry_fill,
        exit_fill_price=exit_fill,
        exit_reason=exit_reason,
        bars_examined=len(used_bars),
        stop_target_ambiguous=ambiguous,
        model_assumptions=(
            "OHLC-only; no tick-level intrabar ordering",
            "stop-first when stop and target are both touched in one bar",
            "stop gaps fill at the worse bar open; target gaps receive no price improvement",
            "spread is represented by bid/ask OHLC; commission, slippage and impact are explicit",
            "swap and funding use linear elapsed-day charges; broker rollover schedules are not modeled",
            "partial fills, queue position, latency, market depth and broker rejection are not modeled",
        ),
        simulation_hash=digest,
    )
