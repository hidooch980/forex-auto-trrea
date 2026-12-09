"""Multi-timeframe candle-pattern context; isolated by broker identity."""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable

_TIMEFRAME_ORDER = {"M5": 0, "M15": 1, "M30": 2, "H1": 3, "H4": 4, "D1": 5, "W1": 6}
_UNSCOPED = "UNSCOPED_LEGACY"


def build_multi_timeframe_candle_context(reports: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compare pattern directions only within one broker/terminal identity scope.

    Reports without identity are retained under an explicit legacy bucket and
    can never be combined with identity-labelled reports. This function never
    creates a trade signal.
    """
    if isinstance(reports, (str, bytes)):
        raise ValueError("reports_must_be_iterable_of_objects")
    by_scope: dict[tuple[str, str, str], dict[str, dict[str, Any]]] = defaultdict(dict)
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

        broker = report.get("broker_server_id", _UNSCOPED)
        terminal = report.get("terminal_instance_id", _UNSCOPED)
        if not isinstance(broker, str) or not broker.strip():
            raise ValueError(f"report_{index}_broker_server_id_invalid")
        if not isinstance(terminal, str) or not terminal.strip():
            raise ValueError(f"report_{index}_terminal_instance_id_invalid")
        if (broker == _UNSCOPED) != (terminal == _UNSCOPED):
            raise ValueError(f"report_{index}_identity_pair_incomplete")
        scope = (broker, terminal, symbol)
        if timeframe in by_scope[scope]:
            raise ValueError(f"duplicate_broker_terminal_symbol_timeframe:{broker}:{terminal}:{symbol}:{timeframe}")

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
        by_scope[scope][timeframe] = {
            "timeframe": timeframe,
            "state": state,
            "directional_evidence": sorted(directions),
            "pattern_count": len(pattern_names),
            "pattern_names": sorted(set(pattern_names)),
            "data_quality": quality if isinstance(quality, str) else "UNKNOWN",
        }

    output = []
    for (broker, terminal, symbol), timeframe_map in sorted(by_scope.items()):
        frames = sorted(timeframe_map.values(), key=lambda x: _TIMEFRAME_ORDER[x["timeframe"]])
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
            "broker_server_id": broker,
            "terminal_instance_id": terminal,
            "identity_scope": "LEGACY_UNSCOPED" if broker == _UNSCOPED else "OPERATOR_ASSERTED_UNVERIFIED",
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
