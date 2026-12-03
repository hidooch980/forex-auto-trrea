"""Deterministic research utilities for MGX Intelligence League and Crisis Lab.

No price feed, execution, or market prediction is performed here.
"""
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class CrisisScenario:
    scenario_id: str
    name: str
    required_checks: tuple[str, ...]
    severity: str = "high"


CRISIS_SCENARIOS = (
    CrisisScenario("FX-CB-SHOCK", "Central-bank policy shock",
                   ("event_source_verified", "spread_stress", "currency_exposure")),
    CrisisScenario("LIQUIDITY-GAP", "Liquidity disappearance",
                   ("stale_quote_guard", "depth_quality", "slippage_stress")),
    CrisisScenario("STABLECOIN-DEPEG", "Stablecoin depeg",
                   ("peg_deviation_source", "venue_dispersion", "redemption_risk")),
    CrisisScenario("EXCHANGE-FAILURE", "Exchange outage or failure",
                   ("venue_status_verified", "counterparty_exposure", "withdrawal_status")),
    CrisisScenario("CORRELATION-BREAK", "Correlation regime breakdown",
                   ("correlation_window", "stress_correlation", "portfolio_concentration")),
    CrisisScenario("DATA-OUTAGE", "Market-data provider outage",
                   ("heartbeat", "last_event_time", "fail_closed_decision")),
)


def brier_score(probability: float, outcome: int) -> float:
    """Binary Brier score; lower is better. Outcome must be exactly 0 or 1."""
    if isinstance(probability, bool) or not isinstance(probability, (int, float)):
        raise ValueError("probability must be numeric")
    if not isfinite(probability) or not 0.0 <= probability <= 1.0:
        raise ValueError("probability must be finite and between 0 and 1")
    if isinstance(outcome, bool) or not isinstance(outcome, int) or outcome not in (0, 1):
        raise ValueError("outcome must be integer 0 or 1")
    return (float(probability) - outcome) ** 2


def validate_forecast_record(record: dict) -> None:
    """Require traceable forecast metadata before it enters the league."""
    required = ("forecast_id", "asset_id", "model_version", "as_of_utc",
                "horizon", "probability", "source_ids")
    if not isinstance(record, dict):
        raise ValueError("forecast record must be a dictionary")
    missing = [key for key in required if key not in record]
    if missing:
        raise ValueError(f"missing forecast fields: {missing}")
    for key in ("forecast_id", "asset_id", "model_version", "as_of_utc", "horizon"):
        if not isinstance(record[key], str) or not record[key].strip():
            raise ValueError(f"{key} must be a non-empty string")
    if not isinstance(record["source_ids"], list) or not record["source_ids"]:
        raise ValueError("source_ids must be a non-empty list")
    p = record["probability"]
    if isinstance(p, bool) or not isinstance(p, (int, float)) or not isfinite(p) or not 0 <= p <= 1:
        raise ValueError("probability must be finite and between 0 and 1")
