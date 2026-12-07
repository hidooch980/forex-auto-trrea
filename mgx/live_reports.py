"""Freshness-aware local MT5 market snapshot reports.

This module reads only validated market_data_quote events from the local
Phase 3 journal. A quote snapshot is not OHLC history and cannot establish
trend, support/resistance, chart lines, news impact or trade permission.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field}_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field}_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field}_must_be_timezone_aware")
    return parsed.astimezone(timezone.utc)


def build_live_market_report(
    journal: Any,
    *,
    now_utc: str,
    max_age_seconds: int = 30,
    page_size: int = 500,
) -> dict[str, Any]:
    """Build a truthful latest-quote report; never infer missing market history."""
    now = _utc(now_utc, "now_utc")
    if (isinstance(max_age_seconds, bool) or not isinstance(max_age_seconds, int)
            or not 1 <= max_age_seconds <= 86400):
        raise ValueError("max_age_seconds_out_of_range")
    if isinstance(page_size, bool) or not isinstance(page_size, int) or not 1 <= page_size <= 1000:
        raise ValueError("page_size_out_of_range")
    verify = getattr(journal, "verify", None)
    list_events = getattr(journal, "list_events", None)
    if not callable(verify) or verify() is not True or not callable(list_events):
        raise ValueError("market_journal_integrity_or_interface_invalid")

    latest: dict[tuple[str, str], dict[str, Any]] = {}
    rejected_events = 0
    cursor = 0
    while True:
        page = list_events(after_sequence=cursor, limit=page_size)
        if not page:
            break
        for event in page:
            cursor = event.sequence
            if event.event_type == "market_data_rejected":
                rejected_events += 1
                continue
            if event.event_type != "market_data_quote":
                continue
            payload = event.payload
            if not isinstance(payload, dict) or payload.get("quality") != "VALID":
                rejected_events += 1
                continue
            symbol = payload.get("symbol")
            source = payload.get("source")
            server = payload.get("broker_server") or "MT5_TERMINAL"
            if not all(isinstance(v, str) and v.strip() for v in (symbol, source, server)):
                rejected_events += 1
                continue
            try:
                bid, ask = float(payload["bid"]), float(payload["ask"])
                source_time = _utc(payload["source_time_utc"], "source_time_utc")
                received = _utc(payload["received_utc"], "received_utc")
            except (KeyError, TypeError, ValueError, OverflowError):
                rejected_events += 1
                continue
            if (not math.isfinite(bid) or not math.isfinite(ask)
                    or bid <= 0 or ask < bid or received > now
                    or source_time > received.replace(microsecond=0).replace(tzinfo=timezone.utc)
                    and (source_time - received).total_seconds() > 300):
                rejected_events += 1
                continue
            age = (now - received).total_seconds()
            key = (server, symbol)
            row = {
                "symbol": symbol,
                "source": source,
                "broker_server": server,
                "bid": bid,
                "ask": ask,
                "spread": ask - bid,
                "mid": bid + (ask - bid) / 2.0,
                "spread_bps": round(((ask - bid) / ((ask + bid) / 2.0)) * 10000, 4),
                "source_time_utc": source_time.isoformat().replace("+00:00", "Z"),
                "received_utc": received.isoformat().replace("+00:00", "Z"),
                "age_seconds": round(age, 3),
                "freshness": "FRESH" if 0 <= age <= max_age_seconds else "STALE",
                "capture_mode": payload.get("capture_mode", "UNKNOWN"),
                "volume_semantics": payload.get("volume_semantics", "UNKNOWN"),
                "journal_sequence": event.sequence,
            }
            previous = latest.get(key)
            if previous is None or row["journal_sequence"] > previous["journal_sequence"]:
                latest[key] = row

    quotes = sorted(latest.values(), key=lambda row: (row["broker_server"], row["symbol"]))
    fresh = [row for row in quotes if row["freshness"] == "FRESH"]
    stale = len(quotes) - len(fresh)
    return {
        "report_type": "MGX_LOCAL_MT5_LIVE_QUOTE_SNAPSHOT",
        "generated_at_utc": now.isoformat().replace("+00:00", "Z"),
        "data_source": "LOCAL_MT5_TERMINAL_JOURNAL",
        "journal_integrity": "VALID",
        "status": "LIVE_QUOTES_AVAILABLE" if fresh else "NO_FRESH_QUOTES",
        "execution_allowed": False,
        "summary": {
            "symbols_seen": len(quotes),
            "fresh_symbols": len(fresh),
            "stale_symbols": stale,
            "rejected_or_invalid_events": rejected_events,
            "max_age_seconds": max_age_seconds,
            "latest_quote_received_utc": max(
                (row["received_utc"] for row in quotes), default=None
            ),
        },
        "quotes": quotes,
        "analysis": {
            "technical_state": "WAIT",
            "reason": "OHLC_HISTORY_AND_CONFIRMED_CHART_STRUCTURE_NOT_AVAILABLE_IN_QUOTE_SNAPSHOT",
            "trend": "NOT_ASSESSED",
            "support_resistance": "NOT_ASSESSED",
            "chart_lines": "NOT_ASSESSED",
            "news": "UNAVAILABLE_NO_VERIFIED_LIVE_NEWS_PROVIDER",
            "risk": "NOT_ASSESSED_WITHOUT_VALIDATED_ACCOUNT_AND_POSITION_CONTEXT",
            "trade_signal": "NO_TRADE",
        },
        "limitations": [
            "This is a latest-quote snapshot, not a complete tick tape.",
            "Market Watch symbols are sampled; intermediate ticks may be missed.",
            "A single quote cannot establish trend, support/resistance, chart lines or candle patterns.",
            "No live news provider or broker-account connection is included.",
            "The report is research-only and cannot authorize orders.",
        ],
    }
