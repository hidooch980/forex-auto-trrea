from dataclasses import dataclass
from math import isfinite


@dataclass
class GuardInput:
    confidence: float
    spread_ok: bool
    news_clear: bool
    daily_loss_fraction: float
    emergency_stop: bool
    data_fresh: bool
    stop_loss_present: bool


def _finite_number(value):
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and isfinite(value)
    )


def permit_signal(g: GuardInput, threshold=0.65, daily_limit=0.01):
    """Research-only gate; malformed policy/data values always deny."""
    reasons = []
    if not isinstance(g, GuardInput):
        return {"allowed": False, "reasons": ["invalid_guard_input"]}
    if not _finite_number(g.confidence) or not 0 <= g.confidence <= 1:
        reasons.append("invalid_confidence")
    if not _finite_number(threshold) or not 0 <= threshold <= 1:
        reasons.append("invalid_confidence_threshold")
    if not _finite_number(g.daily_loss_fraction) or g.daily_loss_fraction < 0:
        reasons.append("invalid_daily_loss_fraction")
    if not _finite_number(daily_limit) or not 0 < daily_limit <= 1:
        reasons.append("invalid_daily_loss_limit")
    for field in ("spread_ok", "news_clear", "emergency_stop", "data_fresh", "stop_loss_present"):
        if type(getattr(g, field)) is not bool:
            reasons.append(f"invalid_{field}_type")
    if g.emergency_stop is True:
        reasons.append("emergency_stop")
    if g.data_fresh is not True:
        reasons.append("stale_data")
    if g.spread_ok is not True:
        reasons.append("spread_filter")
    if g.news_clear is not True:
        reasons.append("news_block")
    if _finite_number(g.daily_loss_fraction) and _finite_number(daily_limit):
        if g.daily_loss_fraction >= daily_limit:
            reasons.append("daily_loss_limit")
    if _finite_number(g.confidence) and _finite_number(threshold):
        if g.confidence < threshold:
            reasons.append("low_confidence")
    if g.stop_loss_present is not True:
        reasons.append("missing_stop_loss")
    return {"allowed": not reasons, "reasons": reasons}
