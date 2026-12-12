"""Point-in-time multi-timeframe price-level confluence research.

Only levels already emitted by evidence-bound ChartViewSpec overlays are used.
This module measures cross-timeframe proximity; it does not rank trades or
assign calibrated probabilities.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import math
from typing import Mapping

from mgx.visual_contracts import ChartViewSpec, VisualContractError


@dataclass(frozen=True)
class LevelObservation:
    symbol: str
    timeframe: str
    overlay_id: str
    overlay_type: str
    level: float
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class ConfluenceCluster:
    symbol: str
    level: float
    lower_bound: float
    upper_bound: float
    timeframes: tuple[str, ...]
    observations: tuple[LevelObservation, ...]
    evidence_ids: tuple[str, ...]
    status: str = "DESCRIPTIVE_ONLY"


@dataclass(frozen=True)
class MultiTimeframeReport:
    symbol: str
    as_of_utc: str
    clusters: tuple[ConfluenceCluster, ...]
    warnings: tuple[str, ...] = ()


_TIMEFRAME_ORDER = {"M1": 1, "M5": 2, "M15": 3, "M30": 4, "H1": 5,
                    "H4": 6, "D1": 7, "W1": 8, "MN1": 9}


def _levels(view: ChartViewSpec) -> tuple[LevelObservation, ...]:
    found = []
    for overlay in view.overlays:
        geometry = overlay.geometry
        candidates = []
        if overlay.overlay_type == "PIVOT":
            candidates.append(geometry.get("price"))
        elif overlay.overlay_type == "ORDER_BLOCK":
            candidates.extend((geometry.get("zone_low"), geometry.get("zone_high")))
        elif overlay.overlay_type == "BREAKOUT":
            candidates.append(geometry.get("boundary"))
        elif overlay.overlay_type == "RANGE":
            candidates.extend((geometry.get("floor"), geometry.get("ceiling")))
        elif overlay.overlay_type == "TRENDLINE":
            candidates.extend(geometry.get("anchor_prices", ()))
        for value in candidates:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)) or value <= 0:
                continue
            found.append(LevelObservation(
                symbol=view.symbol, timeframe=view.timeframe,
                overlay_id=overlay.overlay_id, overlay_type=overlay.overlay_type,
                level=float(value), evidence_ids=overlay.evidence_ids,
            ))
    return tuple(found)


def build_multi_timeframe_report(
    views: tuple[ChartViewSpec, ...], *, as_of_utc: str,
    tolerance_fraction: float = 0.001,
) -> MultiTimeframeReport:
    if not isinstance(views, tuple) or not 1 <= len(views) <= 9:
        raise VisualContractError("multi_timeframe_views_invalid")
    if isinstance(tolerance_fraction, bool) or not isinstance(tolerance_fraction, (int, float)) or not math.isfinite(tolerance_fraction) or not 0 < tolerance_fraction <= 0.02:
        raise VisualContractError("multi_timeframe_tolerance_invalid")
    try:
        cutoff = datetime.fromisoformat(as_of_utc.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise VisualContractError("multi_timeframe_as_of_invalid") from exc
    if cutoff.tzinfo is None or cutoff.utcoffset() is None:
        raise VisualContractError("multi_timeframe_as_of_must_be_aware")
    if len({v.symbol for v in views}) != 1:
        raise VisualContractError("multi_timeframe_symbol_mismatch")
    if len({v.timeframe for v in views}) != len(views):
        raise VisualContractError("multi_timeframe_duplicate_timeframe")
    for view in views:
        view_time = datetime.fromisoformat(view.as_of_utc.replace("Z", "+00:00"))
        if view_time > cutoff:
            raise VisualContractError("multi_timeframe_view_after_cutoff")
    ordered = sorted(views, key=lambda x: _TIMEFRAME_ORDER[x.timeframe])
    observations = sorted((item for view in ordered for item in _levels(view)), key=lambda x: x.level)
    clusters = []
    remaining = list(observations)
    while remaining:
        seed = remaining.pop(0)
        members = [seed]
        member_timeframes = {seed.timeframe}
        index = 0
        while index < len(remaining):
            item = remaining[index]
            center = sum(x.level for x in members) / len(members)
            close_enough = abs(item.level - center) / center <= tolerance_fraction
            # A timeframe contributes at most one observation to a cluster;
            # otherwise several same-timeframe overlays could overweight it.
            if close_enough and item.timeframe not in member_timeframes:
                members.append(item)
                member_timeframes.add(item.timeframe)
                remaining.pop(index)
            else:
                index += 1
        timeframes = tuple(sorted({x.timeframe for x in members}, key=lambda t: _TIMEFRAME_ORDER[t]))
        if len(timeframes) >= 2:
            values = [x.level for x in members]
            refs = tuple(sorted({e for x in members for e in x.evidence_ids}))
            clusters.append(ConfluenceCluster(
                symbol=seed.symbol,
                level=sum(values) / len(values),
                lower_bound=min(values), upper_bound=max(values),
                timeframes=timeframes, observations=tuple(members),
                evidence_ids=refs,
            ))
    clusters.sort(key=lambda x: (-len(x.timeframes), x.level))
    return MultiTimeframeReport(
        symbol=views[0].symbol,
        as_of_utc=cutoff.isoformat().replace("+00:00", "Z"),
        clusters=tuple(clusters),
        warnings=("DESCRIPTIVE_CONFLUENCE_NOT_A_TRADE_SIGNAL", "NO_CALIBRATED_PROBABILITY"),
    )
