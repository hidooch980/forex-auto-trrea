"""Shadow-run helper: replay the consensus engine over exported closed bars.

Shadow means decisions are computed and logged only. This helper never places
or simulates an order, never computes profit or loss, and is not a backtest or
a G3 run. Data comes from the MT5 closed-OHLC v2 export read by
mgx.mt5_ohlc_ingest.load_closed_ohlc_csv. The export has no spread column, so
spread is unknown unless the operator supplies an assumed constant, which is
then recorded in the summary. Without spread data the spread voter blocks every
decision.

    python -m mgx.consensus.shadow --ohlc-csv bars.csv --symbol XAUUSD
"""
from __future__ import annotations

import argparse
import csv
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, field
from datetime import timedelta
import json
from pathlib import Path
import sys
from typing import Mapping, Sequence

from mgx.consensus.audit import audit_rows, write_jsonl
from mgx.consensus.engine import ConsensusEngine, FinalDecision
from mgx.consensus.execution import SymbolSpec, XAUUSD_REFERENCE_SPEC
from mgx.consensus.market import (
    ClosedBars, MarketView, NewsEvent, NewsInput, SpreadSample, TF_SECONDS, parse_utc,
)
from mgx.consensus.risk_gate import ReferenceRiskGate
from mgx.market_structure import Candle

REQUIRED_TIMEFRAMES = ("M15", "H1", "H4")


@dataclass(frozen=True)
class ShadowSummary:
    decisions: int
    actions: dict
    reasons: dict
    voter_stances: dict
    first_decision_utc: str | None
    last_decision_utc: str | None
    assumed_spread_points: float | None
    news_events_supplied: bool
    dxy_supplied: bool
    note: str = "shadow decisions only; no orders, no PnL, not a backtest, not a G3 result"


@dataclass(frozen=True)
class ShadowRun:
    summary: ShadowSummary
    decisions: tuple[FinalDecision, ...] = field(repr=False)


class _Series:
    """A fully validated series that can be sliced to what was closed at a given time."""

    def __init__(self, timeframe: str, candles: Sequence[Candle]) -> None:
        span = timedelta(seconds=TF_SECONDS[timeframe])
        horizon = (parse_utc(candles[-1].timestamp_utc) + span) if candles else None
        self.timeframe = timeframe
        self.full = ClosedBars.build(timeframe, candles, horizon) if candles else None
        self.closes_at = [o + span for o in self.full.opens] if self.full else []

    def at(self, decision_time, max_history: int) -> ClosedBars:
        if self.full is None:
            return ClosedBars.build(self.timeframe, (), decision_time)
        end = bisect_right(self.closes_at, decision_time)
        start = max(0, end - max_history)
        f = self.full
        return ClosedBars(self.timeframe, decision_time, f.candles[start:end], f.opens[start:end],
                          f.highs[start:end], f.lows[start:end], f.closes[start:end])


def run_shadow(series: Mapping[str, Sequence[Candle]], engine: ConsensusEngine,
               spec: SymbolSpec = XAUUSD_REFERENCE_SPEC, equity: float = 10000.0, *,
               dxy_h1: Sequence[Candle] | None = None,
               news_events: Sequence[NewsEvent] | None = None,
               assumed_spread_points: float | None = None,
               warmup_bars: int = 300, max_history: int = 400,
               symbol: str = "XAUUSD") -> ShadowRun:
    missing = [tf for tf in REQUIRED_TIMEFRAMES if not series.get(tf)]
    if missing:
        raise ValueError("missing_timeframes:" + ",".join(missing))
    prepared = {tf: _Series(tf, series[tf]) for tf in REQUIRED_TIMEFRAMES}
    dxy = _Series("H1", dxy_h1) if dxy_h1 else None
    m15 = prepared["M15"].full
    span = timedelta(seconds=TF_SECONDS["M15"])
    decisions = []
    for index in range(min(warmup_bars, len(m15)), len(m15) + 1):
        if index == 0:
            continue
        # Decision instant = the moment bar index-1 closed; nothing later is visible.
        when = m15.opens[index - 1] + span
        bars = {tf: prepared[tf].at(when, max_history) for tf in REQUIRED_TIMEFRAMES}
        spread = (SpreadSample(assumed_spread_points, spec.point)
                  if assumed_spread_points is not None else None)
        news = NewsInput(when, tuple(news_events)) if news_events is not None else None
        view = MarketView(symbol, when, bars, spread, news, dxy.at(when, max_history) if dxy else None)
        decisions.append(engine.decide(view, spec, equity))
    actions, reasons, stances = Counter(), Counter(), {}
    for d in decisions:
        actions[d.action.value] += 1
        reasons[d.reason] += 1
        for vote in (d.consensus.votes if d.consensus else ()):
            stances.setdefault(vote.voter, Counter())[vote.stance.value + ":" + vote.reason] += 1
    summary = ShadowSummary(
        len(decisions), dict(sorted(actions.items())), dict(sorted(reasons.items())),
        {k: dict(sorted(v.items())) for k, v in sorted(stances.items())},
        decisions[0].decision_time_utc if decisions else None,
        decisions[-1].decision_time_utc if decisions else None,
        assumed_spread_points, news_events is not None, dxy is not None)
    return ShadowRun(summary, tuple(decisions))


def load_news_csv(path: str | Path) -> tuple[NewsEvent, ...]:
    """Read the repo's economic-calendar CSV (release_at_utc, currency, impact, event_id, status)."""
    events = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if (row.get("status") or "").strip().upper() == "CANCELLED":
                continue
            events.append(NewsEvent(row["event_id"].strip(), parse_utc(row["release_at_utc"]),
                                    row["impact"].strip(), row["currency"].strip()))
    return tuple(events)


def candles_from_loader(rows: Sequence[Mapping]) -> list[Candle]:
    return [Candle(r["timestamp_utc"], float(r["open"]), float(r["high"]), float(r["low"]),
                   float(r["close"]), float(r["volume"])) for r in rows]


def select_series(grouped: Mapping[tuple, Sequence[Mapping]], symbol: str,
                  timeframes: Sequence[str]) -> dict[str, list[Candle]]:
    """Pick one broker/terminal's bars for a symbol. Several sources are refused, not merged."""
    identities = {key[:2] for key in grouped if key[2] == symbol.upper()}
    if len(identities) != 1:
        raise ValueError("expected_exactly_one_broker_terminal_for_symbol:%d" % len(identities))
    broker, terminal = next(iter(identities))
    return {tf: candles_from_loader(grouped[(broker, terminal, symbol.upper(), tf)])
            for tf in timeframes if (broker, terminal, symbol.upper(), tf) in grouped}


def main(argv: Sequence[str] | None = None) -> int:
    from mgx.mt5_ohlc_ingest import load_closed_ohlc_csv
    parser = argparse.ArgumentParser(description="MGX consensus shadow run (no orders, no PnL).")
    parser.add_argument("--ohlc-csv", help="MT5 closed-OHLC v2 export with M15, H1 and H4 bars")
    parser.add_argument("--symbol", default="XAUUSD")
    parser.add_argument("--dxy-symbol", help="symbol of the dollar index in the same export (optional)")
    parser.add_argument("--news-csv", help="economic calendar CSV (optional; without it news blocks)")
    parser.add_argument("--assumed-spread-points", type=float,
                        help="operator-assumed constant spread; the export has no spread column")
    parser.add_argument("--equity", type=float, default=10000.0)
    parser.add_argument("--audit-jsonl", help="write one audit row per vote and decision")
    args = parser.parse_args(argv)
    if not args.ohlc_csv:
        print("No data supplied. Nothing was run and no result exists.", file=sys.stderr)
        return 2
    grouped = load_closed_ohlc_csv(args.ohlc_csv)
    series = select_series(grouped, args.symbol, REQUIRED_TIMEFRAMES)
    dxy = select_series(grouped, args.dxy_symbol, ("H1",)).get("H1") if args.dxy_symbol else None
    news = load_news_csv(args.news_csv) if args.news_csv else None
    engine = ConsensusEngine(ReferenceRiskGate())
    run = run_shadow(series, engine, equity=args.equity, dxy_h1=dxy, news_events=news,
                     assumed_spread_points=args.assumed_spread_points, symbol=args.symbol.upper())
    if args.audit_jsonl:
        write_jsonl((row for d in run.decisions for row in audit_rows(d)), args.audit_jsonl)
    print(json.dumps(run.summary.__dict__, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
