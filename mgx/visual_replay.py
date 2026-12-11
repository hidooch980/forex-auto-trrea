"""Deterministic, no-lookahead replay over validated closed-bar snapshots."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone

from mgx.capability_adapters import MarketResearchContext
from mgx.orchestrator import ResearchRequest
from mgx.visual_contracts import ChartViewSpec, VisualContractError
from mgx.visual_projection import build_chart_view_from_request


@dataclass(frozen=True)
class ReplayFrame:
    frame_index: int
    as_of_utc: str
    available_bar_count: int
    chart_view: ChartViewSpec


@dataclass(frozen=True)
class ReplayReport:
    request_id: str
    symbol: str
    timeframe: str
    start_index: int
    end_index: int
    frames: tuple[ReplayFrame, ...]
    future_bar_access_count: int = 0


def build_replay_report(
    request: ResearchRequest, *, symbol: str, timeframe: str,
    start_index: int = 4, end_index: int | None = None,
) -> ReplayReport:
    """Rebuild each chart from a prefix ending at that frame's closed bar."""
    context = request.market_context
    if not isinstance(context, MarketResearchContext):
        raise VisualContractError("replay_market_context_missing_or_invalid")
    bars = context.closed_bars
    if not isinstance(bars, tuple) or len(bars) < 5:
        raise VisualContractError("replay_requires_five_closed_bars")
    final_index = len(bars) - 1 if end_index is None else end_index
    if (isinstance(start_index, bool) or not isinstance(start_index, int)
            or isinstance(final_index, bool) or not isinstance(final_index, int)
            or start_index < 4 or final_index < start_index or final_index >= len(bars)):
        raise VisualContractError("replay_range_invalid")

    frames = []
    previous_time = None
    for index in range(start_index, final_index + 1):
        raw_time = bars[index].get("time")
        if isinstance(raw_time, bool) or not isinstance(raw_time, (int, float)):
            raise VisualContractError(f"replay_bar_{index}_timestamp_invalid")
        current = datetime.fromtimestamp(float(raw_time), tz=timezone.utc)
        if previous_time is not None and current <= previous_time:
            raise VisualContractError("replay_bars_not_strictly_chronological")
        previous_time = current
        cutoff = current.isoformat().replace("+00:00", "Z")
        prefix_context = replace(context, closed_bars=tuple(bars[:index + 1]))
        frame_request = replace(request, as_of_utc=cutoff, market_context=prefix_context)
        view = build_chart_view_from_request(
            frame_request, symbol=symbol, timeframe=timeframe,
        )
        expected_ids = tuple(f"bar-{i}" for i in range(index + 1))
        actual_ids = view.evidence[0].record_ids if view.evidence else ()
        if actual_ids != expected_ids:
            raise VisualContractError("replay_evidence_prefix_mismatch")
        frames.append(ReplayFrame(
            frame_index=index,
            as_of_utc=cutoff,
            available_bar_count=index + 1,
            chart_view=view,
        ))
    return ReplayReport(
        request_id=request.request_id,
        symbol=symbol,
        timeframe=timeframe,
        start_index=start_index,
        end_index=final_index,
        frames=tuple(frames),
        future_bar_access_count=0,
    )
