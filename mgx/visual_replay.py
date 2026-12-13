"""Deterministic, no-lookahead replay over validated closed-bar snapshots."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone

from mgx.capability_adapters import MarketResearchContext
from mgx.orchestrator import ResearchRequest
from mgx.visual_contracts import ChartViewSpec, VisualContractError, canonical_digest
from mgx.visual_projection import build_chart_view_from_request


@dataclass(frozen=True)
class ReplayFrame:
    frame_index: int
    as_of_utc: str
    available_bar_count: int
    chart_view: ChartViewSpec


@dataclass(frozen=True)
class ReplayTransition:
    """A point-in-time change between two adjacent replay chart frames."""
    frame_index: int
    as_of_utc: str
    overlay_id: str
    change_type: str
    overlay_type: str
    previous_status: str | None
    current_status: str | None
    previous_geometry_digest: str | None
    current_geometry_digest: str | None


@dataclass(frozen=True)
class ReplayReport:
    request_id: str
    symbol: str
    timeframe: str
    start_index: int
    end_index: int
    frames: tuple[ReplayFrame, ...]
    transitions: tuple[ReplayTransition, ...] = ()
    future_bar_access_count: int = 0


def _transitions(frames: tuple[ReplayFrame, ...]) -> tuple[ReplayTransition, ...]:
    """Diff adjacent frames using stable overlay IDs and canonical geometry hashes."""
    output = []
    for previous, current in zip(frames, frames[1:]):
        old = {item.overlay_id: item for item in previous.chart_view.overlays}
        new = {item.overlay_id: item for item in current.chart_view.overlays}
        for overlay_id in sorted(set(old) | set(new)):
            before, after = old.get(overlay_id), new.get(overlay_id)
            before_digest = canonical_digest(before.geometry) if before else None
            after_digest = canonical_digest(after.geometry) if after else None
            if before is None:
                change_type = "ADDED"
            elif after is None:
                change_type = "REMOVED"
            elif (before.overlay_type != after.overlay_type
                  or before.status != after.status
                  or before_digest != after_digest):
                change_type = "MODIFIED"
            else:
                continue
            output.append(ReplayTransition(
                frame_index=current.frame_index,
                as_of_utc=current.as_of_utc,
                overlay_id=overlay_id,
                change_type=change_type,
                overlay_type=after.overlay_type if after else before.overlay_type,
                previous_status=before.status if before else None,
                current_status=after.status if after else None,
                previous_geometry_digest=before_digest,
                current_geometry_digest=after_digest,
            ))
    return tuple(output)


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
    frame_tuple = tuple(frames)
    return ReplayReport(
        request_id=request.request_id,
        symbol=symbol,
        timeframe=timeframe,
        start_index=start_index,
        end_index=final_index,
        frames=frame_tuple,
        transitions=_transitions(frame_tuple),
        future_bar_access_count=0,
    )
