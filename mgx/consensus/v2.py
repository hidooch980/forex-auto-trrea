"""Consensus engine v2: pre-registered entry filters and exit ladders (shadow research only).

v2 keeps the eight v1 voters, the v1 quorum and the Risk Gate veto unchanged and
adds, per variant, extra entry filters that can only REMOVE v1 entries, plus a
different exit ladder. Nothing here grants execution: a FinalDecision from this
module is always shadow_only=True / execution_allowed=False, exactly like v1.

The three variants below were frozen in a commit before any v2 result existed
(see mgx/docs/CONSENSUS_ENGINE_V2_PREREG.md). Do not edit them to chase results:
add a new, separately counted variant instead.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Sequence

from mgx.consensus import indicators as ind
from mgx.consensus.aggregator import ConsensusResult
from mgx.consensus.engine import ConsensusEngine, FinalAction, FinalDecision
from mgx.consensus.execution import ExecutionParams, SymbolSpec, plan_execution
from mgx.consensus.market import MarketView
from mgx.consensus.model import ConsensusError, Side

V2_VERSION = "consensus.v2-prereg-2026-12-13"


@dataclass(frozen=True)
class V2Filters:
    """Entry filters applied after the v1 quorum passed. Each one can only veto."""
    require_h4_trend: bool = True          # H4 EMA20/50 + close must point the trade's way (FLAT vetoes)
    h4_fast: int = 20
    h4_slow: int = 50
    skip_utc_hours: tuple[int, ...] = (21, 22, 23, 0)        # rollover / thin liquidity: no entries
    asia_utc_hours: tuple[int, ...] = (1, 2, 3, 4, 5, 6)     # Asia: entries only on a range breakout
    asia_breakout_lookback: int = 16                         # M15 bars (4 h) before the decision bar
    min_agree: int | None = None                             # stricter agree count than v1 (None = v1's)

    def validate(self) -> None:
        if any(not 0 <= h <= 23 for h in self.skip_utc_hours + self.asia_utc_hours):
            raise ConsensusError("v2_hours_out_of_range")
        if self.h4_fast < 2 or self.h4_slow <= self.h4_fast or self.asia_breakout_lookback < 2:
            raise ConsensusError("v2_filter_params_invalid")
        if self.min_agree is not None and not 1 <= self.min_agree <= 8:
            raise ConsensusError("v2_min_agree_out_of_range")


@dataclass(frozen=True)
class V2Variant:
    name: str
    filters: V2Filters
    execution: ExecutionParams


def h4_trend_state(view: MarketView, fast: int = 20, slow: int = 50) -> str:
    bars = view.bars.get("H4")
    if bars is None:
        return "NA"
    f, s = ind.ema_last(bars.closes, fast), ind.ema_last(bars.closes, slow)
    if f is None or s is None:
        return "NA"
    close = bars.closes[-1]
    if f > s and close > s:
        return "UP"
    if f < s and close < s:
        return "DOWN"
    return "FLAT"


def asia_breakout(view: MarketView, side: Side, lookback: int) -> bool:
    """Decision-bar close beyond the extreme of the previous lookback closed bars."""
    b = view.execution_bars
    if len(b) < lookback + 1:
        return False
    close = b.closes[-1]
    if side is Side.LONG:
        return close > max(b.highs[-1 - lookback:-1])
    return close < min(b.lows[-1 - lookback:-1])


def filter_reason(view: MarketView, side: Side, consensus: ConsensusResult | None,
                  filters: V2Filters) -> str | None:
    """Return the first veto reason, or None when every v2 filter passes."""
    filters.validate()
    if filters.min_agree is not None and (consensus is None or consensus.agree < filters.min_agree):
        return "V2_AGREE_BELOW_THRESHOLD"
    hour = view.decision_time_utc.hour
    if hour in filters.skip_utc_hours:
        return "V2_LOW_LIQUIDITY_HOUR"
    if hour in filters.asia_utc_hours and not asia_breakout(view, side, filters.asia_breakout_lookback):
        return "V2_ASIA_NO_BREAKOUT"
    if filters.require_h4_trend:
        state = h4_trend_state(view, filters.h4_fast, filters.h4_slow)
        if state != ("UP" if side is Side.LONG else "DOWN"):
            return "V2_AGAINST_OR_FLAT_H4_TREND"
    return None


_V1 = ExecutionParams()
# Shared by all v2 variants: stop 1.5 ATR (as v1), break-even at +1R, ATR trail starting at +1R,
# 48-bar (12 h) time stop so a wider target has room.
_LADDER = replace(_V1, breakeven_at_r=1.0, trail_start_r=1.0, trail_atr_mult=1.0, time_stop_bars=48)

VARIANTS: tuple[V2Variant, ...] = (
    V2Variant("v2a_rr3_trail_h4_liq", V2Filters(), replace(_LADDER, reward_risk=3.0)),
    V2Variant("v2b_rr3_trail_h4_liq_agree7", V2Filters(min_agree=7), replace(_LADDER, reward_risk=3.0)),
    V2Variant("v2c_rr2_trail_h4_liq", V2Filters(), replace(_LADDER, reward_risk=2.0)),
)


def variant(name: str) -> V2Variant:
    for v in VARIANTS:
        if v.name == name:
            return v
    raise ConsensusError("unknown_v2_variant")


class FilteredConsensusEngine:
    """v1 engine + one v2 variant. Still shadow-only: never returns execution_allowed=True."""

    def __init__(self, base: ConsensusEngine, chosen: V2Variant) -> None:
        chosen.filters.validate()
        chosen.execution.validate()
        self.base = base
        self.variant = chosen

    def decide(self, view: MarketView, spec: SymbolSpec, equity: float) -> FinalDecision:
        d = self.base.decide(view, spec, equity)
        if d.action is not FinalAction.SHADOW_WOULD_ENTER or d.plan is None:
            return d
        why = filter_reason(view, d.plan.side, d.consensus, self.variant.filters)
        if why is not None:
            return replace(d, action=FinalAction.NO_TRADE, reason=why, plan=None)
        plan, reason = plan_execution(d.plan.side, view, spec, equity, self.variant.execution,
                                      d.effective_risk_pct)
        if plan is None:
            return replace(d, action=FinalAction.NO_TRADE, reason=reason, plan=None)
        return replace(d, plan=plan)


def variant_names() -> Sequence[str]:
    return tuple(v.name for v in VARIANTS)
