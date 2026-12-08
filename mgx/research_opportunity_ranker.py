"""Fail-closed research ranking gates layered over the canonical MIEDS scanner.

This adapter does not invent costs, infer missing news, calibrate scores, or
authorize execution. It validates explicit research context, then delegates
the existing opportunity/risk/source/session/trigger gates to MIEDS.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
from typing import Iterable, Mapping

from mgx.mieds import (
    MIEDSError,
    Opportunity,
    OpportunityScanItem,
    OpportunityScanReport,
    scan_opportunities,
)


REQUIRED_COST_COMPONENTS = (
    "spread",
    "commission",
    "swap",
    "funding",
    "slippage",
    "market_impact",
)
ACCEPTED_NEWS_STATES = {"ASSESSED", "NO_MATCHING_NEWS"}


class ResearchRankingError(ValueError):
    """Invalid research-ranking context."""


@dataclass(frozen=True)
class ResearchRankingContext:
    """Explicit, point-in-time context required before an item can be ranked.

    Cost values must share the declared currency and basis. The six cost
    components are gates only; this adapter does not convert them into score
    points or assume values for missing components.
    """

    mtf_status: str
    news_status: str
    costs: Mapping[str, float | None]
    cost_currency: str
    cost_basis: str
    evidence_observed_at_utc: Mapping[str, str]


@dataclass(frozen=True)
class ResearchRankingReport:
    as_of_utc: str
    scan: OpportunityScanReport
    received_count: int
    context_validated_count: int
    pre_gate_wait_count: int
    pre_gate_rejected_count: int
    human_review_required: bool = True
    execution_allowed: bool = False


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ResearchRankingError(field + "_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ResearchRankingError(field + "_invalid_iso8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ResearchRankingError(field + "_must_be_utc")
    return parsed.astimezone(timezone.utc)


def _validate_context(
    opportunity: Opportunity,
    context: ResearchRankingContext,
    *,
    now: datetime,
    max_age_seconds: int,
) -> tuple[str | None, bool]:
    """Return (reason, rejected); None reason means the context passed."""
    if not isinstance(context, ResearchRankingContext):
        raise ResearchRankingError("research_context_must_be_typed")

    if not isinstance(context.mtf_status, str):
        raise ResearchRankingError("mtf_status_must_be_string")
    if not isinstance(context.news_status, str):
        raise ResearchRankingError("news_status_must_be_string")
    if context.mtf_status != "VALIDATED":
        return "multi_timeframe_context_not_validated", False
    if context.news_status not in ACCEPTED_NEWS_STATES:
        reason = ("news_evidence_blocked" if context.news_status == "NEWS_BLOCKED"
                  else "news_risk_not_assessed")
        return reason, False

    if not isinstance(context.costs, Mapping):
        raise ResearchRankingError("cost_components_must_be_mapping")
    unknown = set(context.costs) - set(REQUIRED_COST_COMPONENTS)
    if unknown:
        raise ResearchRankingError("unknown_cost_components:" + ",".join(sorted(unknown)))
    if any(name not in context.costs or context.costs[name] is None
           for name in REQUIRED_COST_COMPONENTS):
        return "transaction_cost_components_incomplete", False
    for name in REQUIRED_COST_COMPONENTS:
        value = context.costs[name]
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not math.isfinite(float(value)) or float(value) < 0):
            raise ResearchRankingError("cost_component_invalid:" + name)

    if (not isinstance(context.cost_currency, str)
            or len(context.cost_currency) != 3
            or not context.cost_currency.isascii()
            or not context.cost_currency.isalpha()
            or not isinstance(context.cost_basis, str)
            or not context.cost_basis.strip()):
        raise ResearchRankingError("cost_currency_and_basis_required")

    evidence_ids = {
        evidence.evidence_id
        for evidence in opportunity.supporting_evidence + opportunity.contradictory_evidence
    }
    if not evidence_ids:
        return "research_evidence_missing", False
    if not isinstance(context.evidence_observed_at_utc, Mapping):
        raise ResearchRankingError("evidence_timestamp_map_required")
    missing = evidence_ids.difference(context.evidence_observed_at_utc)
    if missing:
        return "evidence_timestamp_missing", False
    extra = set(context.evidence_observed_at_utc).difference(evidence_ids)
    if extra:
        raise ResearchRankingError("evidence_timestamp_manifest_mismatch")

    observed = []
    for evidence_id in sorted(evidence_ids):
        timestamp = _utc(
            context.evidence_observed_at_utc[evidence_id],
            "evidence_observed_at_utc",
        )
        if timestamp > now:
            return "future_research_evidence", True
        observed.append(timestamp)
    if any((now - timestamp).total_seconds() > max_age_seconds for timestamp in observed):
        return "research_evidence_stale", False
    return None, False


def rank_research_opportunities(
    opportunities: Iterable[Opportunity],
    *,
    contexts_by_opportunity: Mapping[str, ResearchRankingContext],
    now_utc: str,
    trigger_confirmations: Mapping[str, bool],
    source_health_state_by_id: Mapping[str, str] | None = None,
    material_conflicts: Iterable[str] = (),
    max_age_seconds: int = 300,
    high_quality_threshold: float = 80.0,
    developing_threshold: float = 65.0,
    limit: int = 10,
    session_open_by_opportunity: Mapping[str, bool] | None = None,
    surveillance_state_by_opportunity: Mapping[str, str] | None = None,
) -> ResearchRankingReport:
    """Rank only candidates with complete MTF, news, cost and fresh evidence.

    Passing this research layer still means candidate-for-human-review only.
    MIEDS remains responsible for risk/prop vetoes, source health, sessions,
    trigger confirmation, opportunity age and the existing baseline score.
    """
    now = _utc(now_utc, "now_utc")
    if (isinstance(max_age_seconds, bool) or not isinstance(max_age_seconds, int)
            or max_age_seconds < 0):
        raise ResearchRankingError("max_age_seconds_must_be_nonnegative_integer")
    if not isinstance(contexts_by_opportunity, Mapping):
        raise ResearchRankingError("contexts_by_opportunity_must_be_mapping")

    rows = tuple(opportunities)
    eligible = []
    waiting: list[OpportunityScanItem] = []
    rejected: list[OpportunityScanItem] = []
    seen: set[str] = set()

    for opportunity in rows:
        if not isinstance(opportunity, Opportunity):
            raise ResearchRankingError("ranker_accepts_only_mieds_opportunity_records")
        oid = opportunity.opportunity_id
        if not isinstance(oid, str) or not oid.strip() or oid in seen:
            raise ResearchRankingError("opportunity_ids_must_be_nonempty_and_unique")
        seen.add(oid)
        context = contexts_by_opportunity.get(oid)
        if context is None:
            waiting.append(OpportunityScanItem(
                oid, "WAIT", "research_context_missing", opportunity.score.score,
            ))
            continue
        reason, is_rejected = _validate_context(
            opportunity, context, now=now, max_age_seconds=max_age_seconds,
        )
        if reason is not None:
            item = OpportunityScanItem(
                oid, "REJECTED" if is_rejected else "WAIT", reason,
                opportunity.score.score,
            )
            (rejected if is_rejected else waiting).append(item)
            continue
        eligible.append(opportunity)

    base = scan_opportunities(
        eligible,
        now_utc=now_utc,
        trigger_confirmations=trigger_confirmations,
        material_conflicts=material_conflicts,
        max_age_seconds=max_age_seconds,
        high_quality_threshold=high_quality_threshold,
        developing_threshold=developing_threshold,
        limit=limit,
        session_open_by_opportunity=session_open_by_opportunity,
        source_health_state_by_id=source_health_state_by_id,
        surveillance_state_by_opportunity=surveillance_state_by_opportunity,
    )
    combined_waiting = tuple(sorted(
        base.waiting_for_confirmation + tuple(waiting),
        key=lambda item: item.opportunity_id,
    ))
    combined_rejected = tuple(sorted(
        base.rejected_opportunities + tuple(rejected),
        key=lambda item: item.opportunity_id,
    ))
    report = OpportunityScanReport(
        best_opportunities=base.best_opportunities,
        high_quality_setups=base.high_quality_setups,
        developing_setups=base.developing_setups,
        waiting_for_confirmation=combined_waiting,
        rejected_opportunities=combined_rejected,
        no_trade_candidates=base.no_trade_candidates,
    )
    return ResearchRankingReport(
        as_of_utc=now.isoformat().replace("+00:00", "Z"),
        scan=report,
        received_count=len(rows),
        context_validated_count=len(eligible),
        pre_gate_wait_count=len(waiting),
        pre_gate_rejected_count=len(rejected),
    )
