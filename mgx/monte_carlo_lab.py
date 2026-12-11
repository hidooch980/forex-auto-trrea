"""Reproducible, offline Monte Carlo scenario lab for one return stream.

This module resamples caller-supplied historical net returns with replacement.
It is a scenario distribution, not a forecast or trading signal. A portfolio
correlation/covariance model is deliberately outside this single-series engine.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Iterable


class MonteCarloError(ValueError):
    """Invalid or insufficient scenario assumptions."""


@dataclass(frozen=True)
class MonteCarloReport:
    status: str
    seed: int
    simulations: int
    horizon_periods: int
    historical_observations: int
    per_period_cost: float
    confidence_level: float
    terminal_return_mean: float
    terminal_return_median: float
    terminal_return_var: float
    terminal_return_cvar: float
    probability_of_loss: float
    probability_of_drawdown_breach: float
    max_drawdown_median: float
    max_drawdown_p95: float
    terminal_returns: tuple[float, ...]
    max_drawdowns: tuple[float, ...]
    assumptions: tuple[str, ...]
    human_review_required: bool = True
    execution_allowed: bool = False
    is_trade_signal: bool = False


def _finite(name: str, value: object, *, minimum: float | None = None,
            maximum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MonteCarloError(f"{name}_must_be_finite_number")
    number = float(value)
    if not math.isfinite(number):
        raise MonteCarloError(f"{name}_must_be_finite_number")
    if minimum is not None and number < minimum:
        raise MonteCarloError(f"{name}_below_minimum")
    if maximum is not None and number > maximum:
        raise MonteCarloError(f"{name}_above_maximum")
    return number


def _integer(name: str, value: object, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise MonteCarloError(f"{name}_out_of_range")
    return value


def _percentile(values: list[float], probability: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def run_monte_carlo(
    historical_net_returns: Iterable[float],
    *,
    seed: int,
    simulations: int = 5000,
    horizon_periods: int = 20,
    per_period_cost: float = 0.0,
    confidence_level: float = 0.95,
    drawdown_limit: float = 0.20,
) -> MonteCarloReport:
    """Bootstrap a single stream of historical net returns.

    Returns are simple decimal returns (0.01 = +1%). Costs are an explicit
    decimal return deduction per simulated period. The source must already
    have been cleaned and point-in-time validated by the canonical data gate.
    """
    if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
        raise MonteCarloError("seed_must_be_nonnegative_integer")
    simulations = _integer("simulations", simulations, 100, 100000)
    horizon_periods = _integer("horizon_periods", horizon_periods, 1, 10000)
    cost = _finite("per_period_cost", per_period_cost, minimum=0.0, maximum=1.0)
    confidence = _finite("confidence_level", confidence_level, minimum=0.80, maximum=0.999)
    dd_limit = _finite("drawdown_limit", drawdown_limit, minimum=0.001, maximum=1.0)

    raw = tuple(historical_net_returns)
    if len(raw) < 30:
        raise MonteCarloError("at_least_30_historical_returns_required")
    returns = tuple(_finite(f"historical_return_{i}", item, minimum=-0.999, maximum=10.0)
                    for i, item in enumerate(raw))
    if not any(item != 0.0 for item in returns):
        raise MonteCarloError("historical_returns_have_no_variation")

    rng = random.Random(seed)
    terminals: list[float] = []
    drawdowns: list[float] = []
    breaches = 0
    for _ in range(simulations):
        equity = peak = 1.0
        max_dd = 0.0
        for _period in range(horizon_periods):
            gross = returns[rng.randrange(len(returns))]
            net = gross - cost
            equity *= 1.0 + net
            if equity > peak:
                peak = equity
            dd = (peak - equity) / peak
            if dd > max_dd:
                max_dd = dd
        terminal = equity - 1.0
        terminals.append(terminal)
        drawdowns.append(max_dd)
        if max_dd >= dd_limit:
            breaches += 1

    var = _percentile(terminals, 1.0 - confidence)
    tail = [value for value in terminals if value <= var]
    cvar = sum(tail) / len(tail) if tail else var
    return MonteCarloReport(
        status="SCENARIO_COMPLETE",
        seed=seed,
        simulations=simulations,
        horizon_periods=horizon_periods,
        historical_observations=len(returns),
        per_period_cost=cost,
        confidence_level=confidence,
        terminal_return_mean=sum(terminals) / len(terminals),
        terminal_return_median=_percentile(terminals, 0.5),
        terminal_return_var=var,
        terminal_return_cvar=cvar,
        probability_of_loss=sum(value < 0 for value in terminals) / simulations,
        probability_of_drawdown_breach=breaches / simulations,
        max_drawdown_median=_percentile(drawdowns, 0.5),
        max_drawdown_p95=_percentile(drawdowns, 0.95),
        terminal_returns=tuple(terminals),
        max_drawdowns=tuple(drawdowns),
        assumptions=(
            "single_instrument_return_stream_only",
            "historical_returns_bootstrapped_with_replacement",
            "explicit_per_period_cost_deducted_from_each_draw",
            "iid_sampling_does_not_model_serial_dependence_or_regime_change",
            "no_portfolio_correlation_or_covariance_model",
            "scenario_distribution_is_not_a_forecast_or_trade_signal",
            "source_quality_and_point_in_time_validation_are_upstream_responsibilities",
        ),
    )
