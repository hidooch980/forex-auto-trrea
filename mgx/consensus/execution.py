"""Entry and exit planning with risk-percent position sizing (shadow plan only).

The plan is advisory data. It is never sent to a broker from this package. The
MQL5 port must size with OrderCalcProfit and re-validate broker stop levels.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

from mgx.consensus import indicators as ind
from mgx.consensus.market import MarketView
from mgx.consensus.model import ConsensusError, Side


@dataclass(frozen=True)
class SymbolSpec:
    symbol: str
    digits: int
    point: float
    value_per_price_unit_per_lot: float   # account currency per 1.00 price move per 1 lot
    volume_min: float
    volume_max: float
    volume_step: float
    stops_level_points: float = 0.0

    def validate(self) -> None:
        numbers = (self.point, self.value_per_price_unit_per_lot, self.volume_min,
                   self.volume_max, self.volume_step, self.stops_level_points)
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
               for v in numbers):
            raise ConsensusError("symbol_spec_numbers_must_be_finite")
        if (self.point <= 0 or self.value_per_price_unit_per_lot <= 0 or self.volume_step <= 0
                or self.volume_min <= 0 or self.volume_max < self.volume_min
                or self.stops_level_points < 0 or not 0 <= self.digits <= 8):
            raise ConsensusError("symbol_spec_invalid")


XAUUSD_REFERENCE_SPEC = SymbolSpec(
    symbol="XAUUSD", digits=2, point=0.01, value_per_price_unit_per_lot=100.0,
    volume_min=0.01, volume_max=100.0, volume_step=0.01, stops_level_points=0.0)


@dataclass(frozen=True)
class ExecutionParams:
    risk_pct: float = 0.25
    atr_period: int = 14
    sl_atr_mult: float = 1.5
    reward_risk: float = 2.0
    breakeven_at_r: float = 1.0
    trail_start_r: float = 1.5
    trail_atr_mult: float = 1.0
    time_stop_bars: int = 24

    def validate(self) -> None:
        values = (self.risk_pct, self.sl_atr_mult, self.reward_risk, self.breakeven_at_r,
                  self.trail_start_r, self.trail_atr_mult)
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0
               for v in values) or self.time_stop_bars < 1 or self.atr_period < 2:
            raise ConsensusError("execution_params_invalid")
        # Break-even and trail may start at the same R (v2 trails from +1R); both stay below target.
        if not self.breakeven_at_r <= self.trail_start_r < self.reward_risk:
            raise ConsensusError("exit_ladder_must_increase_breakeven_trail_target")


@dataclass(frozen=True)
class ExitPlan:
    stop_loss: float
    take_profit: float
    breakeven_trigger_price: float
    trail_start_price: float
    trail_distance: float
    time_stop_bars: int


@dataclass(frozen=True)
class ExecutionPlan:
    side: Side
    entry_price: float
    lots: float
    risk_pct: float
    risk_cash: float
    stop_distance: float
    exit: ExitPlan
    shadow_only: bool = True


def plan_execution(side: Side, view: MarketView, spec: SymbolSpec, equity: float,
                   params: ExecutionParams, risk_pct: float) -> tuple[ExecutionPlan | None, str]:
    """Return (plan, reason). A plan is never rounded up to the minimum lot."""
    spec.validate()
    params.validate()
    if (isinstance(equity, bool) or not isinstance(equity, (int, float))
            or not math.isfinite(equity) or equity <= 0):
        return None, "PLAN_EQUITY_INVALID"
    if not math.isfinite(risk_pct) or risk_pct <= 0:
        return None, "PLAN_RISK_ZERO"
    bars = view.execution_bars
    tr = ind.atr(bars.highs, bars.lows, bars.closes, params.atr_period)
    if tr is None or tr <= 0:
        return None, "PLAN_NO_ATR"
    spread_price = view.spread.current_points * view.spread.point_size if view.spread else 0.0
    entry = bars.closes[-1] + (spread_price if side is Side.LONG else 0.0)
    distance = params.sl_atr_mult * tr
    if distance < spec.stops_level_points * spec.point:
        return None, "PLAN_STOP_INSIDE_STOPS_LEVEL"
    sign = 1.0 if side is Side.LONG else -1.0
    risk_cash = equity * risk_pct / 100.0
    raw_lots = risk_cash / (distance * spec.value_per_price_unit_per_lot)
    lots = math.floor(round(min(raw_lots, spec.volume_max) / spec.volume_step, 9)) * spec.volume_step
    lots = round(lots, 8)
    if lots < spec.volume_min:
        return None, "PLAN_LOT_BELOW_MIN"
    q = lambda price: round(price, spec.digits)
    exit_plan = ExitPlan(
        stop_loss=q(entry - sign * distance),
        take_profit=q(entry + sign * distance * params.reward_risk),
        breakeven_trigger_price=q(entry + sign * distance * params.breakeven_at_r),
        trail_start_price=q(entry + sign * distance * params.trail_start_r),
        trail_distance=round(params.trail_atr_mult * tr, spec.digits),
        time_stop_bars=params.time_stop_bars)
    actual_cash = lots * distance * spec.value_per_price_unit_per_lot
    return ExecutionPlan(side, q(entry), lots, round(actual_cash / equity * 100.0, 6),
                         round(actual_cash, 2), round(distance, spec.digits + 2), exit_plan), "PLAN_OK"
