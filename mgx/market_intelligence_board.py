"""Point-in-time multi-symbol technical levels and source-bound news board.

The board analyses only caller-selected symbols represented by persisted,
GFIMAC-accepted snapshots. It does not discover an exchange universe, fetch
news, infer sentiment, create entries/targets, or authorize execution.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
from typing import Mapping, Sequence

from mgx.gfimac import DataRecord
from mgx.market_structure import (
    Candle, MarketStructureError, confirmed_pivots, detect_trendlines,
    validate_candles,
)
from mgx.persisted_evidence_intake import PersistedEvidenceSnapshot
from mgx.technical_indicators import TechnicalIndicators, calculate_technical_indicators


class MarketIntelligenceBoardError(ValueError):
    """Invalid or mismatched persisted market evidence."""


@dataclass(frozen=True)
class TechnicalLevel:
    kind: str
    price: float
    pivot_time_utc: str
    confirmation_time_utc: str
    record_id: str
    distance_fraction: float
    is_trade_signal: bool = False


@dataclass(frozen=True)
class TrendlineAssessment:
    kind: str
    anchor_record_ids: tuple[str, str]
    slope_per_candle: float
    touch_count: int
    validated_by_third_touch: bool
    is_trade_signal: bool = False


@dataclass(frozen=True)
class NewsItem:
    record_id: str
    source_id: str
    publisher_id: str
    headline: str
    event_type: str
    impact: str
    published_at_utc: str
    affected_symbols: tuple[str, ...]


@dataclass(frozen=True)
class SymbolMarketBrief:
    symbol: str
    asset_class: str
    market_scope: str
    as_of_utc: str
    timeframe: str
    last_close: float
    support_levels: tuple[TechnicalLevel, ...]
    resistance_levels: tuple[TechnicalLevel, ...]
    trendlines: tuple[TrendlineAssessment, ...]
    latest_news: tuple[NewsItem, ...]
    news_status: str
    technical_status: str
    reasons: tuple[str, ...]
    indicators: TechnicalIndicators | None = None
    human_review_required: bool = True
    execution_allowed: bool = False


@dataclass(frozen=True)
class MarketBoardReport:
    as_of_utc: str
    requested_symbol_count: int
    analyzed_symbol_count: int
    blocked_symbol_count: int
    briefs: tuple[SymbolMarketBrief, ...]
    human_review_required: bool = True
    execution_allowed: bool = False


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise MarketIntelligenceBoardError(field + "_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise MarketIntelligenceBoardError(field + "_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise MarketIntelligenceBoardError(field + "_must_be_utc")
    return parsed.astimezone(timezone.utc)


def _clean_snapshot(snapshot: PersistedEvidenceSnapshot, *, categories: tuple[str, ...]) -> None:
    if not isinstance(snapshot, PersistedEvidenceSnapshot):
        raise MarketIntelligenceBoardError("persisted_snapshot_required")
    if snapshot.disposition != "READY_FOR_ANALYST_ASSEMBLY":
        raise MarketIntelligenceBoardError("snapshot_not_ready")
    if snapshot.execution_allowed or not snapshot.human_review_required:
        raise MarketIntelligenceBoardError("snapshot_authority_invariant_failed")
    if snapshot.requested_categories != categories:
        raise MarketIntelligenceBoardError("snapshot_category_scope_mismatch")
    if snapshot.fusion is None or snapshot.fusion.status != "VALID":
        raise MarketIntelligenceBoardError("clean_gfimac_fusion_required")
    if (snapshot.fusion.warning_record_ids or snapshot.fusion.rejected_record_ids
            or snapshot.fusion.conflicts):
        raise MarketIntelligenceBoardError("gfimac_warnings_rejections_or_conflicts_present")
    ids = tuple(row.record_id for row in snapshot.records)
    if len(ids) != len(set(ids)) or set(ids) != set(snapshot.record_ids):
        raise MarketIntelligenceBoardError("snapshot_record_manifest_mismatch")
    if set(snapshot.fusion.accepted_record_ids) != set(ids):
        raise MarketIntelligenceBoardError("all_records_must_be_gfimac_accepted")


def _candle(record: DataRecord) -> tuple[Candle, str]:
    if not isinstance(record.value, Mapping):
        raise MarketIntelligenceBoardError("ohlc_value_must_be_mapping")
    timeframe = record.confidence_metadata.get("timeframe")
    if not isinstance(timeframe, str) or not timeframe.strip():
        raise MarketIntelligenceBoardError("ohlc_timeframe_required")
    names = ("open", "high", "low", "close")
    values = [record.value.get(name) for name in names]
    volume = record.value.get("volume", 0.0)
    if any(isinstance(v, bool) or not isinstance(v, (int, float))
           or not math.isfinite(float(v)) for v in values + [volume]):
        raise MarketIntelligenceBoardError("ohlc_values_must_be_finite")
    return Candle(record.event_time_utc, *(float(v) for v in values),
                  volume=float(volume)), timeframe


def _news_item(record: DataRecord, symbol: str) -> NewsItem:
    if not isinstance(record.value, Mapping):
        raise MarketIntelligenceBoardError("news_value_must_be_mapping")
    value = record.value
    required = ("headline", "publisher_id", "event_type", "impact", "published_at_utc")
    if any(not isinstance(value.get(key), str) or not value[key].strip() for key in required):
        raise MarketIntelligenceBoardError("news_required_metadata_missing")
    published = _utc(value["published_at_utc"], "news_published_at_utc")
    event_time = _utc(record.event_time_utc, "news_event_time_utc")
    if published != event_time:
        raise MarketIntelligenceBoardError("news_published_time_must_match_record_event_time")
    impact = value["impact"].upper()
    if impact not in ("LOW", "MEDIUM", "HIGH", "CRITICAL"):
        raise MarketIntelligenceBoardError("news_impact_not_in_supported_scale")
    affected = value.get("affected_symbols")
    if (not isinstance(affected, (tuple, list)) or not affected
            or any(not isinstance(item, str) or not item.strip() for item in affected)):
        raise MarketIntelligenceBoardError("news_affected_symbols_invalid")
    if symbol not in affected:
        raise MarketIntelligenceBoardError("news_record_not_mapped_to_requested_symbol")
    return NewsItem(
        record_id=record.record_id, source_id=record.source_id,
        publisher_id=value["publisher_id"].strip(),
        headline=value["headline"].strip(), event_type=value["event_type"].strip(),
        impact=impact, published_at_utc=value["published_at_utc"],
        affected_symbols=tuple(sorted(set(affected))),
    )


def analyze_symbol_snapshots(
    ohlc_snapshot: PersistedEvidenceSnapshot,
    *,
    news_snapshot: PersistedEvidenceSnapshot | None = None,
    pivot_left: int = 2,
    pivot_right: int = 2,
    max_levels: int = 8,
) -> SymbolMarketBrief:
    """Create one source-bound technical/news brief for a single symbol/timeframe."""
    _clean_snapshot(ohlc_snapshot, categories=("ohlc_candles",))
    if (isinstance(max_levels, bool) or not isinstance(max_levels, int)
            or not 1 <= max_levels <= 100):
        raise MarketIntelligenceBoardError("max_levels_out_of_range")
    cutoff = _utc(ohlc_snapshot.as_of_utc, "snapshot_as_of_utc")
    selected = []
    timeframes = set()
    for record in ohlc_snapshot.records:
        if (record.symbol != ohlc_snapshot.symbol
                or record.asset_class != ohlc_snapshot.asset_class
                or record.market_scope != ohlc_snapshot.market_scope
                or record.category != "ohlc_candles"):
            raise MarketIntelligenceBoardError("ohlc_record_scope_mismatch")
        if _utc(record.event_time_utc, "ohlc_event_time_utc") > cutoff:
            raise MarketIntelligenceBoardError("future_ohlc_record")
        candle, timeframe = _candle(record)
        selected.append((candle, record.record_id))
        timeframes.add(timeframe)
    if len(timeframes) != 1:
        raise MarketIntelligenceBoardError("single_timeframe_required")
    selected.sort(key=lambda item: _utc(item[0].timestamp_utc, "candle_timestamp"))
    timestamps = [_utc(item[0].timestamp_utc, "candle_timestamp") for item in selected]
    if len(timestamps) != len(set(timestamps)):
        raise MarketIntelligenceBoardError("duplicate_candle_timestamp")
    try:
        candles = validate_candles(tuple(item[0] for item in selected))
        pivots = confirmed_pivots(candles, left=pivot_left, right=pivot_right)
        lines = detect_trendlines(candles, left=pivot_left, right=pivot_right)
        indicators = calculate_technical_indicators(candles, pivots)
    except (MarketStructureError, ValueError) as exc:
        raise MarketIntelligenceBoardError("technical_structure_or_indicator_validation_failed") from exc
    ids = tuple(item[1] for item in selected)
    last_close = candles[-1].close
    levels = []
    for pivot in pivots:
        if pivot.confirmed_index >= len(candles):
            continue
        price = float(pivot.price)
        levels.append(TechnicalLevel(
            kind="support" if pivot.kind == "low" else "resistance",
            price=price,
            pivot_time_utc=candles[pivot.index].timestamp_utc,
            confirmation_time_utc=candles[pivot.confirmed_index].timestamp_utc,
            record_id=ids[pivot.index],
            distance_fraction=abs(last_close - price) / max(abs(last_close), 1e-12),
        ))
    supports = tuple(sorted(
        (item for item in levels if item.kind == "support"),
        key=lambda item: (item.distance_fraction, item.price),
    )[:max_levels])
    resistances = tuple(sorted(
        (item for item in levels if item.kind == "resistance"),
        key=lambda item: (item.distance_fraction, item.price),
    )[:max_levels])
    trendlines = tuple(
        TrendlineAssessment(
            kind=item["kind"],
            anchor_record_ids=(ids[item["anchor_indices"][0]], ids[item["anchor_indices"][1]]),
            slope_per_candle=float(item["slope_per_candle"]),
            touch_count=int(item["touch_count"]),
            validated_by_third_touch=bool(item["validated_by_third_touch"]),
        )
        for item in lines
    )

    news_items = ()
    news_status = "NEWS_UNAVAILABLE"
    if news_snapshot is not None:
        if (news_snapshot.symbol != ohlc_snapshot.symbol
                or news_snapshot.asset_class != ohlc_snapshot.asset_class
                or news_snapshot.market_scope != ohlc_snapshot.market_scope
                or _utc(news_snapshot.as_of_utc, "news_snapshot_as_of_utc") != cutoff
                or news_snapshot.requested_categories != ("news_event", "economic_event")):
            raise MarketIntelligenceBoardError("news_and_price_snapshot_scope_or_cutoff_mismatch")
        if news_snapshot.disposition == "INSUFFICIENT_DATA" and not news_snapshot.records:
            news_status = "NO_MATCHING_NEWS"
        elif news_snapshot.disposition != "READY_FOR_ANALYST_ASSEMBLY":
            # News failure is visible but must not erase valid technical analysis.
            news_status = "NEWS_BLOCKED"
        else:
            _clean_snapshot(news_snapshot, categories=("news_event", "economic_event"))
            parsed = []
            for record in news_snapshot.records:
                if record.category not in ("news_event", "economic_event"):
                    raise MarketIntelligenceBoardError("unsupported_news_category")
                if (record.symbol != ohlc_snapshot.symbol
                        or record.asset_class != ohlc_snapshot.asset_class
                        or record.market_scope != ohlc_snapshot.market_scope):
                    raise MarketIntelligenceBoardError("news_record_scope_mismatch")
                if _utc(record.event_time_utc, "news_event_time_utc") > cutoff:
                    raise MarketIntelligenceBoardError("future_news_record")
                parsed.append(_news_item(record, ohlc_snapshot.symbol))
            news_items = tuple(sorted(
                parsed, key=lambda item: (_utc(item.published_at_utc, "news_published_at_utc"), item.record_id),
                reverse=True,
            ))
            news_status = "VERIFIED_PERSISTED_NEWS" if news_items else "NO_MATCHING_NEWS"

    return SymbolMarketBrief(
        symbol=ohlc_snapshot.symbol, asset_class=ohlc_snapshot.asset_class,
        market_scope=ohlc_snapshot.market_scope, as_of_utc=ohlc_snapshot.as_of_utc,
        timeframe=next(iter(timeframes)), last_close=float(last_close),
        support_levels=supports, resistance_levels=resistances,
        trendlines=trendlines, latest_news=news_items, news_status=news_status,
        technical_status="TECHNICAL_LEVELS_AVAILABLE",
        reasons=() if news_status == "VERIFIED_PERSISTED_NEWS" else (news_status,),
        indicators=indicators,
    )


def build_market_board(
    ohlc_snapshots: Sequence[PersistedEvidenceSnapshot],
    *,
    news_snapshots: Sequence[PersistedEvidenceSnapshot] = (),
    max_levels: int = 8,
) -> MarketBoardReport:
    """Aggregate a caller-declared symbol universe; absent symbols are not inferred."""
    if not isinstance(ohlc_snapshots, (tuple, list)) or not ohlc_snapshots:
        raise MarketIntelligenceBoardError("nonempty_ohlc_snapshot_universe_required")
    if not isinstance(news_snapshots, (tuple, list)):
        raise MarketIntelligenceBoardError("news_snapshots_must_be_sequence")
    news_by_key = {}
    for item in news_snapshots:
        if not isinstance(item, PersistedEvidenceSnapshot):
            raise MarketIntelligenceBoardError("invalid_news_snapshot")
        key = (item.symbol, item.asset_class, item.market_scope, item.as_of_utc)
        if key in news_by_key:
            raise MarketIntelligenceBoardError("duplicate_news_snapshot_scope")
        news_by_key[key] = item
    keys = set()
    briefs = []
    cutoffs = set()
    for snapshot in ohlc_snapshots:
        if not isinstance(snapshot, PersistedEvidenceSnapshot):
            raise MarketIntelligenceBoardError("invalid_ohlc_snapshot")
        key = (snapshot.symbol, snapshot.asset_class, snapshot.market_scope, snapshot.as_of_utc)
        if key in keys:
            raise MarketIntelligenceBoardError("duplicate_symbol_snapshot_scope")
        keys.add(key)
        cutoffs.add(snapshot.as_of_utc)
        try:
            briefs.append(analyze_symbol_snapshots(
                snapshot, news_snapshot=news_by_key.get(key), max_levels=max_levels,
            ))
        except MarketIntelligenceBoardError as exc:
            briefs.append(SymbolMarketBrief(
                symbol=snapshot.symbol, asset_class=snapshot.asset_class,
                market_scope=snapshot.market_scope, as_of_utc=snapshot.as_of_utc,
                timeframe="UNAVAILABLE", last_close=0.0, support_levels=(),
                resistance_levels=(), trendlines=(), latest_news=(),
                news_status="NOT_ASSESSED", technical_status="BLOCKED",
                reasons=(str(exc),),
            ))
    if len(cutoffs) != 1:
        raise MarketIntelligenceBoardError("all_symbol_snapshots_must_share_one_cutoff")
    return MarketBoardReport(
        as_of_utc=next(iter(cutoffs)), requested_symbol_count=len(ohlc_snapshots),
        analyzed_symbol_count=sum(item.technical_status == "TECHNICAL_LEVELS_AVAILABLE" for item in briefs),
        blocked_symbol_count=sum(item.technical_status == "BLOCKED" for item in briefs),
        briefs=tuple(sorted(briefs, key=lambda item: (item.asset_class, item.symbol, item.market_scope))),
    )
