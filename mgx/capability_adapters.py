"""Typed adapters from existing MGX market-data capabilities into MGXCore.

These adapters consume only operator-supplied local snapshots. They do not fetch
feeds, infer missing source identity, create trade signals, or authorize orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from typing import Mapping

from mgx.market_data_quality.quality import validate_bars
from mgx.news_ai.news_analyzer import analyze_news
from mgx.orchestrator import CapabilityBinding, ResearchRequest
from mgx.think_tank import EvidencePacket, Stance


@dataclass(frozen=True)
class MarketResearchContext:
    """Explicit provenance-bearing inputs shared with internal MGX capabilities."""

    market_source_id: str
    market_dataset_id: str
    closed_bars: tuple[Mapping[str, object], ...]
    news_dataset_id: str
    news_articles: tuple[Mapping[str, object], ...]
    market_data_max_age_seconds: float = 180.0
    expected_interval_seconds: int | None = None
    news_max_age_hours: float = 24.0
    # Required only to activate symbol/timeframe-bound chart geometry; never inferred.
    timeframe: str | None = None


def _asof(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("request_asof_must_be_iso8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("request_asof_must_be_timezone_aware")
    return parsed.astimezone(timezone.utc)


def _digest(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str, allow_nan=False)
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _context(request: ResearchRequest) -> MarketResearchContext:
    context = request.market_context
    if not isinstance(context, MarketResearchContext):
        raise ValueError("market_research_context_missing_or_invalid")
    if not context.market_source_id.strip() or not context.market_dataset_id.strip():
        raise ValueError("market_data_provenance_missing")
    if not context.news_dataset_id.strip():
        raise ValueError("news_dataset_identity_missing")
    return context


def _market_quality(request: ResearchRequest) -> EvidencePacket:
    context = _context(request)
    report = validate_bars(
        context.closed_bars,
        as_of=_asof(request.as_of_utc),
        max_age_seconds=context.market_data_max_age_seconds,
        expected_interval_seconds=context.expected_interval_seconds,
        require_volume=True,
    )
    return EvidencePacket(
        packet_id=f"{request.request_id}:market-quality",
        department_id="D03",
        specialist_role_id="T13",
        stance=Stance.NO_VIEW,
        evidence_ids=(_digest({"dataset": context.market_dataset_id, "bars": context.closed_bars}),),
        source_ids=(context.market_source_id,),
        dataset_id=context.market_dataset_id,
        as_of_utc=request.as_of_utc,
        quality_status="PASS" if report.valid else "FAIL",
        limitations=report.errors,
    )


def _news_context(request: ResearchRequest) -> EvidencePacket:
    context = _context(request)
    now = _asof(request.as_of_utc)
    articles = []
    source_ids = set()
    for raw in context.news_articles:
        row = dict(raw)
        published = row.get("published_at")
        if isinstance(published, str):
            try:
                row["published_at"] = datetime.fromisoformat(published.replace("Z", "+00:00"))
            except ValueError:
                # The analyzer classifies an unparseable publication date as stale.
                row["published_at"] = None
        if isinstance(row.get("source"), str) and row["source"].strip():
            source_ids.add(row["source"].strip())
        articles.append(row)
    if not articles or not source_ids:
        raise ValueError("news_evidence_or_source_identity_missing")
    result = analyze_news(articles, now=now, max_age_hours=context.news_max_age_hours)
    valid = (
        result["available"]
        and result["articles_invalid"] == 0
        and result["articles_stale_or_undated"] == 0
        and result["articles_identity_conflicts"] == 0
    )
    limitations = []
    for key in ("articles_invalid", "articles_stale_or_undated",
                "articles_duplicate", "articles_identity_conflicts"):
        if result[key]:
            limitations.append(f"{key}:{result[key]}")
    limitations.append("news_sentiment_is_context_only_not_a_trade_signal")
    return EvidencePacket(
        packet_id=f"{request.request_id}:news-context",
        department_id="D07",
        specialist_role_id="T07",
        stance=Stance.NO_VIEW,
        evidence_ids=(_digest({"dataset": context.news_dataset_id, "articles": articles}),),
        source_ids=tuple(sorted(source_ids)),
        dataset_id=context.news_dataset_id,
        as_of_utc=request.as_of_utc,
        quality_status="PASS" if valid else "FAIL",
        limitations=tuple(limitations),
    )


def build_market_capabilities() -> tuple[CapabilityBinding, ...]:
    """Bind the existing quality/news packages into the one MGX core registry."""
    return (
        CapabilityBinding("market_data_quality", "D03", _market_quality),
        CapabilityBinding("news_context", "D07", _news_context),
    )


def build_mgx_capabilities() -> tuple[CapabilityBinding, ...]:
    """Return the single canonical registry for all currently wired MGX capabilities.

    Keep the registry composition here; risk adapters remain subordinate modules
    and are invoked by the same MGXCore, never by a parallel coordinator.
    """
    from mgx.fundamental_capability_adapters import build_fundamental_capabilities
    from mgx.risk_capability_adapters import build_risk_capabilities
    from mgx.technical_capability_adapters import build_technical_capabilities
    from mgx.validation_capability_adapters import build_validation_capabilities
    from mgx.broker_capability_adapters import build_broker_capabilities
    from mgx.execution_capability_adapters import build_execution_capabilities
    from mgx.statistical_capability_adapters import build_statistical_capabilities
    from mgx.crypto_asset_capability_adapters import build_crypto_asset_capabilities

    return (
        *build_market_capabilities(),
        *build_technical_capabilities(),
        *build_fundamental_capabilities(),
        *build_risk_capabilities(),
        *build_validation_capabilities(),
        *build_broker_capabilities(),
        *build_execution_capabilities(),
        *build_statistical_capabilities(),
        *build_crypto_asset_capabilities(),
    )


def create_mgx_core():
    """Create the one MGXCore with the canonical, currently wired capability set."""
    from mgx.orchestrator import MGXCore

    return MGXCore(build_mgx_capabilities())
