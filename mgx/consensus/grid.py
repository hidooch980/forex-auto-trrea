"""Fixed parameter grid for the G3 walk-forward run.

The grid is frozen here, before any out-of-sample data is looked at. Its size
is the number of trials a G3 report must disclose
(mgx.strategy_validation.ValidationPolicy.trials_tested). Widening the grid
after seeing out-of-sample results invalidates that run.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import itertools
import json

from mgx.consensus.aggregator import ConsensusConfig
from mgx.consensus.engine import ConsensusEngine
from mgx.consensus.execution import ExecutionParams
from mgx.consensus.risk_gate import RiskGate
from mgx.consensus.voters import (
    DxyCorrelationVoter, MarketStructureVoter, MomentumVoter, MultiTimeframeTrendVoter,
    NewsWindowVoter, SessionVoter, SpreadLiquidityVoter, TrendParams, VolatilityRegimeVoter,
)

PARAMETER_GRID = {
    "min_agree": (5, 6, 7),
    "trend_ema": ((20, 50), (34, 89)),
    "sl_atr_mult": (1.5, 2.0),
}


@dataclass(frozen=True)
class GridPoint:
    min_agree: int
    trend_fast: int
    trend_slow: int
    sl_atr_mult: float


def grid_points() -> tuple[GridPoint, ...]:
    return tuple(GridPoint(a, f, s, m) for a, (f, s), m in itertools.product(
        PARAMETER_GRID["min_agree"], PARAMETER_GRID["trend_ema"], PARAMETER_GRID["sl_atr_mult"]))


def trials_tested() -> int:
    return len(grid_points())


def grid_sha256() -> str:
    text = json.dumps(PARAMETER_GRID, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_engine(point: GridPoint, gate: RiskGate) -> ConsensusEngine:
    if point not in grid_points():
        raise ValueError("point_not_in_frozen_grid")
    voters = (
        MultiTimeframeTrendVoter(TrendParams(fast=point.trend_fast, slow=point.trend_slow)),
        MomentumVoter(), MarketStructureVoter(), DxyCorrelationVoter(),
        VolatilityRegimeVoter(), SessionVoter(), SpreadLiquidityVoter(), NewsWindowVoter(),
    )
    return ConsensusEngine(
        gate, voters,
        ConsensusConfig(min_agree=point.min_agree, min_participation=point.min_agree),
        ExecutionParams(sl_atr_mult=point.sl_atr_mult))
