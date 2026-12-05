"""Point-in-time multi-timeframe confluence over persisted single-timeframe snapshots."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Sequence

from mgx.market_intelligence_board import (
    MarketIntelligenceBoardError, SymbolMarketBrief, analyze_symbol_snapshots,
)
from mgx.persisted_evidence_intake import PersistedEvidenceSnapshot


class MultiTimeframeError(ValueError):
    """Invalid or mismatched multi-timeframe evidence."""


@dataclass(frozen=True)
class LevelConfluence:
    kind: str
    representative_price: float
    timeframes: tuple[str, ...]
    source_record_ids: tuple[str, ...]
    max_relative_spread: float
    is_trade_signal: bool = False


@dataclass(frozen=True)
class MultiTimeframeBrief:
    symbol: str
    asset_class: str
    market_scope: str
    as_of_utc: str
    timeframe_briefs: tuple[SymbolMarketBrief, ...]
    support_confluence: tuple[LevelConfluence, ...]
    resistance_confluence: tuple[LevelConfluence, ...]
    requested_timeframe_count: int
    analyzed_timeframe_count: int
    human_review_required: bool = True
    execution_allowed: bool = False


def _utc(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise MultiTimeframeError("invalid_as_of_utc") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise MultiTimeframeError("as_of_must_be_utc")
    return parsed.astimezone(timezone.utc)


def _cluster(briefs: tuple[SymbolMarketBrief, ...], kind: str,
             tolerance_fraction: float) -> tuple[LevelConfluence, ...]:
    levels = []
    for brief in briefs:
        source = brief.support_levels if kind == "support" else brief.resistance_levels
        for level in source:
            levels.append((level.price, brief.timeframe, level.record_id))
    levels.sort(key=lambda item: item[0])
    groups = []
    for item in levels:
        if not groups:
            groups.append([item])
            continue
        prices = [entry[0] for entry in groups[-1]]
        center = sum(prices) / len(prices)
        if abs(item[0] - center) / max(abs(center), 1e-12) <= tolerance_fraction:
            groups[-1].append(item)
        else:
            groups.append([item])
    result = []
    for group in groups:
        if len({item[1] for item in group}) < 2:
            continue
        prices = [item[0] for item in group]
        center = sum(prices) / len(prices)
        spread = (max(prices) - min(prices)) / max(abs(center), 1e-12)
        result.append(LevelConfluence(
            kind=kind, representative_price=center,
            timeframes=tuple(sorted({item[1] for item in group})),
            source_record_ids=tuple(sorted({item[2] for item in group})),
            max_relative_spread=spread,
        ))
    return tuple(sorted(result, key=lambda item: (-len(item.timeframes), item.representative_price)))


def build_multi_timeframe_brief(
    snapshots: Sequence[PersistedEvidenceSnapshot],
    *,
    news_snapshots: Sequence[PersistedEvidenceSnapshot] = (),
    tolerance_fraction: float = 0.001,
) -> MultiTimeframeBrief:
    if not isinstance(snapshots, (tuple, list)) or len(snapshots) < 2:
        raise MultiTimeframeError("at_least_two_timeframe_snapshots_required")
    if (isinstance(tolerance_fraction, bool)
            or not isinstance(tolerance_fraction, (int, float))
            or not 0 <= tolerance_fraction <= 0.05):
        raise MultiTimeframeError("tolerance_fraction_out_of_range")
    first = snapshots[0]
    if not isinstance(first, PersistedEvidenceSnapshot):
        raise MultiTimeframeError("invalid_snapshot")
    identity = (first.symbol, first.asset_class, first.market_scope)
    cutoff = _utc(first.as_of_utc)
    seen = set()
    news_by_timeframe = {}
    for news in news_snapshots:
        if not isinstance(news, PersistedEvidenceSnapshot):
            raise MultiTimeframeError("invalid_news_snapshot")
        news_by_timeframe[news.as_of_utc] = news
    briefs = []
    for snapshot in snapshots:
        if not isinstance(snapshot, PersistedEvidenceSnapshot):
            raise MultiTimeframeError("invalid_snapshot")
        if (snapshot.symbol, snapshot.asset_class, snapshot.market_scope) != identity:
            raise MultiTimeframeError("symbol_asset_or_market_scope_mismatch")
        if _utc(snapshot.as_of_utc) != cutoff:
            raise MultiTimeframeError("mixed_point_in_time_cutoffs")
        if snapshot.requested_categories != ("ohlc_candles",):
            raise MultiTimeframeError("ohlc_snapshot_required")
        # timeframe is derived from the validated candle records, not trusted from caller metadata.
        try:
            brief = analyze_symbol_snapshots(
                snapshot, news_snapshot=news_by_timeframe.get(snapshot.as_of_utc),
            )
        except MarketIntelligenceBoardError as exc:
            raise MultiTimeframeError("timeframe_analysis_blocked:" + str(exc)) from exc
        if brief.timeframe in seen:
            raise MultiTimeframeError("duplicate_timeframe")
        seen.add(brief.timeframe)
        briefs.append(brief)
    ordered = tuple(sorted(briefs, key=lambda item: item.timeframe))
    return MultiTimeframeBrief(
        symbol=identity[0], asset_class=identity[1], market_scope=identity[2],
        as_of_utc=first.as_of_utc, timeframe_briefs=ordered,
        support_confluence=_cluster(ordered, "support", float(tolerance_fraction)),
        resistance_confluence=_cluster(ordered, "resistance", float(tolerance_fraction)),
        requested_timeframe_count=len(snapshots),
        analyzed_timeframe_count=len(ordered),
    )
