"""Canonical IntegratedStore adapter for the persisted multi-symbol board."""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from mgx.gfimac import FreshnessPolicy
from mgx.market_intelligence_board import MarketBoardReport, build_market_board
from mgx.persisted_evidence_intake import build_persisted_evidence_snapshot


class MarketBoardServiceError(ValueError):
    """Invalid market-board service request."""


def build_persisted_market_board(
    store,
    *,
    instruments: Sequence[tuple[str, str, str]],
    as_of_utc: str,
    ohlc_freshness: FreshnessPolicy,
    news_freshness: FreshnessPolicy,
    max_levels: int = 8,
) -> MarketBoardReport:
    """Build board only from records replayed from the canonical integrated store.

    instruments is an explicit sequence of (symbol, asset_class, market_scope).
    Freshness limits are mandatory caller policy; this service invents no SLA.
    """
    if not isinstance(instruments, (tuple, list)) or not instruments:
        raise MarketBoardServiceError("explicit_nonempty_instrument_universe_required")
    if not isinstance(ohlc_freshness, FreshnessPolicy) or ohlc_freshness.category != "ohlc_candles":
        raise MarketBoardServiceError("ohlc_freshness_policy_required")
    if not isinstance(news_freshness, FreshnessPolicy) or news_freshness.category not in (
        "news_event", "economic_event"
    ):
        raise MarketBoardServiceError("news_freshness_policy_required")
    ohlc_freshness.validate()
    news_freshness.validate()
    normalized = []
    seen = set()
    for item in instruments:
        if not isinstance(item, tuple) or len(item) != 3:
            raise MarketBoardServiceError("instrument_must_be_symbol_asset_class_market_scope")
        symbol, asset_class, market_scope = item
        if any(not isinstance(value, str) or not value.strip() or value == "UNSPECIFIED"
               for value in item):
            raise MarketBoardServiceError("instrument_scope_fields_must_be_explicit")
        key = (symbol, asset_class, market_scope)
        if key in seen:
            raise MarketBoardServiceError("duplicate_instrument_scope")
        seen.add(key)
        normalized.append(key)

    ohlc_snapshots = []
    news_snapshots = []
    for symbol, asset_class, market_scope in normalized:
        ohlc_snapshots.append(build_persisted_evidence_snapshot(
            store, symbol=symbol, asset_class=asset_class, market_scope=market_scope,
            categories=("ohlc_candles",),
            policies={"ohlc_candles": ohlc_freshness},
            as_of_utc=as_of_utc,
        ))
        news_snapshots.append(build_persisted_evidence_snapshot(
            store, symbol=symbol, asset_class=asset_class, market_scope=market_scope,
            categories=("news_event", "economic_event"),
            policies={
                "news_event": FreshnessPolicy(
                    category="news_event",
                    max_age_seconds=news_freshness.max_age_seconds,
                    future_tolerance_seconds=news_freshness.future_tolerance_seconds,
                ),
                "economic_event": FreshnessPolicy(
                    category="economic_event",
                    max_age_seconds=news_freshness.max_age_seconds,
                    future_tolerance_seconds=news_freshness.future_tolerance_seconds,
                ),
            },
            as_of_utc=as_of_utc,
        ))
    return build_market_board(
        tuple(ohlc_snapshots), news_snapshots=tuple(news_snapshots),
        max_levels=max_levels,
    )
