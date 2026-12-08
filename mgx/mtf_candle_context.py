"""Multi-timeframe candle-pattern context; descriptive and fail-closed."""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable

_TIMEFRAME_ORDER = {"M5": 0, "M15": 1, "M30": 2, "H1": 3, "H4": 4, "D1": 5, "W1": 6}


def build_multi_timeframe_candle_context(reports: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compare candle-pattern directions by timeframe without creating trade signals.

    Counts distinct timeframe states, not raw pattern frequency, to avoid
    letting several overlapping patterns from one bar dominate the summary.
    """
    if isinstance(reports, (str, bytes)):
        raise ValueError("reports_must_be_iterable_of_objects")
    by_symbol: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for index, report in enumerate(reports):
        if not isinstance(report, dict):
            raise ValueError(f"report_{index}_must_be_object")
        symbol = report.get("symbol")
        timeframe = report.get("timeframe")
        patterns = report.get("candlestick_patterns")
        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError(f"report_{index}_symbol_invalid")
        if timeframe not in _TIMEFRAME_ORDER:
            raise ValueError(f"report_{index}_timeframe_invalid")
        if not isinstance(patterns, list):
            raise ValueError(f"report_{index}_patterns_must_be_list")
        if report.get("trade_signal") != "NO_TRADE" or report.get("execution_allowed") is not False:
            raise ValueError(f"report_{index}_must_be_research_only")
        if timeframe in by_symbol[symbol]:
            raise ValueError(f"duplicate_symbol_timeframe:{symbol}:{timeframe}")

        quality = report.get("data_quality")
        directions = set()
        pattern_names = []
        for p_index, pattern in enumerate(patterns):
            if not isinstance(pattern, dict):
                raise ValueError(f"report_{index}_pattern_{p_index}_invalid")
            name = pattern.get("pattern")
            direction = pattern.get("direction")
            if not isinstance(name, str) or not name.strip():
                raise ValueError(f"report_{index}_pattern_{p_index}_name_invalid")
            if direction not in {
                "BULLISH", "POTENTIALLY_BULLISH", "BEARISH",
                "POTENTIALLY_BEARISH", "NEUTRAL", "CONTEXT_REQUIRED",
            }:
                raise ValueError(f"report_{index}_pattern_{p_index}_direction_invalid")
            if quality == "VALID":
                if direction in {"BULLISH", "POTENTIALLY_BULLISH"}:
                    directions.add("BULLISH")
                elif direction in {"BEARISH", "POTENTIALLY_BEARISH"}:
                    directions.add("BEARISH")
            pattern_names.append(name)

        if quality != "VALID":
            state = "STALE_OR_INVALID_DATA_WAIT"
        elif directions == {"BULLISH", "BEARISH"}:
            state = "INTRA_TIMEFRAME_CONFLICT"
        elif directions == {"BULLISH"}:
            state = "BULLISH_PATTERN_EVIDENCE"
        elif directions == {"BEARISH"}:
            state = "BEARISH_PATTERN_EVIDENCE"
        else:
            state = "NO_DIRECTIONAL_PATTERN_EVIDENCE"
        by_symbol[symbol][timeframe] = {
            "timeframe": timeframe,
            "state": state,
            "directional_evidence": sorted(directions),
            "pattern_count": len(pattern_names),
            "pattern_names": sorted(set(pattern_names)),
            "data_quality": quality if isinstance(quality, str) else "UNKNOWN",
        }

    output = []
    for symbol in sorted(by_symbol):
        frames = sorted(by_symbol[symbol].values(), key=lambda x: _TIMEFRAME_ORDER[x["timeframe"]])
        bullish = sum(x["state"] == "BULLISH_PATTERN_EVIDENCE" for x in frames)
        bearish = sum(x["state"] == "BEARISH_PATTERN_EVIDENCE" for x in frames)
        conflicted = sum(x["state"] == "INTRA_TIMEFRAME_CONFLICT" for x in frames)
        stale = sum(x["state"] == "STALE_OR_INVALID_DATA_WAIT" for x in frames)
        if stale:
            state = "INCOMPLETE_STALE_DATA_WAIT"
        elif bullish and bearish or conflicted:
            state = "MIXED_TIMEFRAME_CONFLICT"
        elif bullish:
            state = "BULLISH_ALIGNMENT_CANDIDATE"
        elif bearish:
            state = "BEARISH_ALIGNMENT_CANDIDATE"
        else:
            state = "NO_DIRECTIONAL_PATTERN_EVIDENCE"
        output.append({
            "symbol": symbol,
            "timeframes": frames,
            "timeframe_count": len(frames),
            "bullish_timeframe_count": bullish,
            "bearish_timeframe_count": bearish,
            "conflicted_timeframe_count": conflicted,
            "stale_or_invalid_timeframe_count": stale,
            "context_state": state,
            "analysis_scope": "CANDLE_PATTERN_DIRECTION_ONLY_NOT_TREND_CONFLUENCE",
            "probability": None,
            "trade_signal": "NO_TRADE",
            "execution_allowed": False,
        })
    return output
