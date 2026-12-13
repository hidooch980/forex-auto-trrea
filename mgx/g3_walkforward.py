"""G3 offline walk-forward + frozen holdout harness for the MGX consensus engine (XAUUSD).

Research only. Reads caller-supplied MT5 bar exports, replays the shadow
consensus engine (mgx.consensus) on closed bars, simulates fills offline with
explicit costs, and feeds the trade list into mgx.strategy_validation. It never
connects to a broker, never places orders and grants no execution authority.

Pre-registered (committed before the first run): POLICY, COSTS, segmentation,
frozen default ConsensusConfig/ExecutionParams (trials_tested = 1, no tuning).
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from multiprocessing import Pool
from pathlib import Path
from zoneinfo import ZoneInfo

from mgx.consensus import indicators as ind
from mgx.consensus.engine import ConsensusEngine, FinalAction
from mgx.consensus.execution import ExecutionParams, SymbolSpec, plan_execution
from mgx.consensus.market import ClosedBars, MarketView, NewsInput, SpreadSample, TF_SECONDS
from mgx.consensus.model import Side
from mgx.consensus.risk_gate import ReferenceRiskGate
from mgx.consensus.shadow import _Series
from mgx.market_structure import Candle
from mgx.strategy_validation import (
    StrategyTradeResult, ValidationPolicy, WalkForwardFold, evaluate_feature_ablation,
    validate_strategy, verify_strategy_validation_report,
)

NY = ZoneInfo("America/New_York")
SERVER_MINUS_NY = timedelta(hours=7)  # RoboForex server clock = New York + 7h (EET/EEST-style)

# ---- pre-registered policy (DEMO profile: total drawdown 5 %, daily loss 1 %) ----
POLICY = ValidationPolicy(
    minimum_folds=4, minimum_training_trades=30, minimum_validation_trades=15,
    minimum_oos_trades_per_fold=15, minimum_holdout_trades=20, base_currency="USD",
    initial_equity=10000.0, maximum_drawdown_pct=5.0, minimum_profit_factor=1.2,
    minimum_expectancy=0.0, trials_tested=1, require_frozen_holdout=True)
DAILY_LOSS_LOCK_PCT = 1.0
HOLDOUT_FRACTION = 0.20
WF_SEGMENTS = 6  # fold k: train=S_k, validation=S_k+1, out_of_sample=S_k+2 (k=1..4)


@dataclass(frozen=True)
class Costs:
    commission_per_million_per_side: float = 20.0  # RoboForex ECN XAUUSD spec page
    slippage_points_per_side: float = 5.0          # assumption
    swap_long_points: float = -60.0                # exported symbol_info
    swap_short_points: float = 19.0                # credit ignored (conservative)
    triple_swap_weekday: int = 2                   # Wednesday
    spread_multiplier: float = 1.0


SPEC = SymbolSpec("XAUUSD", 2, 0.01, 100.0, 0.01, 500.0, 0.01, 0.0)
_G: dict = {}


def server_epoch_to_utc(epoch: int) -> datetime:
    naive = datetime(1970, 1, 1) + timedelta(seconds=epoch)
    return (naive - SERVER_MINUS_NY).replace(tzinfo=NY).astimezone(timezone.utc)


def load_bars(path: Path):
    candles, spreads, server_times = [], [], []
    with path.open(newline="") as handle:
        for row in csv.DictReader(handle):
            epoch = int(row["time_utc_epoch"])
            ts = server_epoch_to_utc(epoch).isoformat().replace("+00:00", "Z")
            candles.append(Candle(ts, float(row["open"]), float(row["high"]), float(row["low"]),
                                  float(row["close"]), float(row["tick_volume"])))
            spreads.append(float(row["spread_points"]))
            server_times.append(datetime(1970, 1, 1) + timedelta(seconds=epoch))
    # drop non-increasing timestamps created by DST fall-back ambiguity (disclosed count)
    keep, last, dropped = [], None, 0
    for i, c in enumerate(candles):
        if last is not None and c.timestamp_utc <= last:
            dropped += 1
            continue
        keep.append(i)
        last = c.timestamp_utc
    return ([candles[i] for i in keep], [spreads[i] for i in keep],
            [server_times[i] for i in keep], dropped)


def _init(data_dir: str) -> None:
    d = Path(data_dir)
    series, extra = {}, {}
    for tf in ("M15", "H1", "H4"):
        c, s, st, dropped = load_bars(d / f"XAUUSD_{tf}.csv")
        series[tf] = c
        extra[tf] = (s, st, dropped)
    _G["series"] = series
    _G["extra"] = extra
    _G["prepared"] = {tf: _Series(tf, series[tf]) for tf in series}
    _G["engine"] = ConsensusEngine(ReferenceRiskGate())
    _G["params"] = ExecutionParams()


def _baseline_side(m15: ClosedBars):
    closes = m15.closes
    if len(closes) < 120:
        return None
    f1, s1 = ind.ema_last(closes, 20), ind.ema_last(closes, 50)
    f2, s2 = ind.ema_last(closes[:-1], 20), ind.ema_last(closes[:-1], 50)
    r = ind.rsi(closes, 14)
    if None in (f1, s1, f2, s2, r):
        return None
    if f2 <= s2 and f1 > s1 and 52.0 <= r <= 70.0:
        return Side.LONG
    if f2 >= s2 and f1 < s1 and 30.0 <= r <= 48.0:
        return Side.SHORT
    return None


def _plan_dict(plan):
    if plan is None:
        return None
    return {"side": plan.side.value, "lots": plan.lots, "stop_distance": plan.stop_distance,
            "trail_distance": plan.exit.trail_distance}


def _decide(index: int):
    m15 = _G["prepared"]["M15"].full
    spreads = _G["extra"]["M15"][0]
    span = timedelta(seconds=TF_SECONDS["M15"])
    when = m15.opens[index - 1] + span
    bars = {tf: _G["prepared"][tf].at(when, 400) for tf in ("M15", "H1", "H4")}
    spread = SpreadSample(spreads[index - 1], SPEC.point, tuple(spreads[max(0, index - 97):index - 1]))
    news = NewsInput(when, ())  # no historical calendar available: news gate neutral (disclosed)
    view = MarketView("XAUUSD", when, bars, spread, news, None)
    d = _G["engine"].decide(view, SPEC, POLICY.initial_equity)
    cons = _plan_dict(d.plan) if d.action is FinalAction.SHADOW_WOULD_ENTER else None
    side = _baseline_side(bars["M15"])
    base = None
    if side is not None:
        p, _ = plan_execution(side, view, SPEC, POLICY.initial_equity, _G["params"], _G["params"].risk_pct)
        base = _plan_dict(p)
    return index, d.action.value, d.reason, cons, base


def simulate(signals, costs: Costs, label: str, params: ExecutionParams | None = None):
    m15 = _G["prepared"]["M15"].full
    spreads, server_times, _ = _G["extra"]["M15"]
    params = params or _G["params"]
    span = timedelta(seconds=TF_SECONDS["M15"])
    trades, next_allowed = [], None
    day_loss = {}
    n = len(m15)
    for index, plan in signals:
        if plan is None or index >= n:
            continue
        when = m15.opens[index - 1] + span
        if next_allowed is not None and when <= next_allowed:
            continue
        day = server_times[index - 1].date()
        if day_loss.get(day, 0.0) >= POLICY.initial_equity * DAILY_LOSS_LOCK_PCT / 100:
            continue
        sign = 1.0 if plan["side"] == "LONG" else -1.0
        entry = m15.closes[index - 1]
        dist = plan["stop_distance"]
        sl, tp = entry - sign * dist, entry + sign * dist * params.reward_risk
        be = entry + sign * dist * params.breakeven_at_r
        ts = entry + sign * dist * params.trail_start_r
        exit_price, exit_idx, why = None, None, None
        for j in range(index, min(n, index + params.time_stop_bars)):
            o, h, l = m15.candles[j].open, m15.highs[j], m15.lows[j]
            if sign > 0:
                if o <= sl: exit_price, why = o, "SL_GAP"
                elif l <= sl: exit_price, why = sl, "SL"
                elif o >= tp: exit_price, why = o, "TP_GAP"
                elif h >= tp: exit_price, why = tp, "TP"
            else:
                if o >= sl: exit_price, why = o, "SL_GAP"
                elif h >= sl: exit_price, why = sl, "SL"
                elif o <= tp: exit_price, why = o, "TP_GAP"
                elif l <= tp: exit_price, why = tp, "TP"
            if exit_price is not None:
                exit_idx = j
                break
            fav = h if sign > 0 else l
            if (fav - be) * sign >= 0:
                sl = max(sl, entry) if sign > 0 else min(sl, entry)
            if (fav - ts) * sign >= 0:
                trail = fav - sign * plan["trail_distance"]
                sl = max(sl, trail) if sign > 0 else min(sl, trail)
        if exit_price is None:
            exit_idx = min(n, index + params.time_stop_bars) - 1
            exit_price, why = m15.closes[exit_idx], "TIME"
        lots = plan["lots"]
        gross = (exit_price - entry) * sign * SPEC.value_per_price_unit_per_lot * lots
        spread_cost = spreads[index - 1] * costs.spread_multiplier * SPEC.point * 100 * lots
        commission = costs.commission_per_million_per_side * 1e-6 * (entry + exit_price) * 100 * lots
        slippage = 2 * costs.slippage_points_per_side * SPEC.point * 100 * lots
        nights = 0
        t0, t1 = server_times[index].date(), server_times[exit_idx].date()
        dd = t0
        while dd < t1:
            nights += 3 if dd.weekday() == costs.triple_swap_weekday else 1
            dd += timedelta(days=1)
        swap_pts = costs.swap_long_points if sign > 0 else costs.swap_short_points
        swap_cost = max(0.0, -swap_pts) * SPEC.point * 100 * lots * nights
        exit_time = m15.opens[exit_idx] + span
        net = gross - spread_cost - commission - slippage - swap_cost
        if net < 0:
            day_loss[day] = day_loss.get(day, 0.0) - net
        next_allowed = exit_time
        trades.append({"trade_id": f"{label}-{len(trades)+1:05d}", "side": "BUY" if sign > 0 else "SELL",
                       "entry_time_utc": when.isoformat().replace("+00:00", "Z"),
                       "exit_time_utc": exit_time.isoformat().replace("+00:00", "Z"),
                       "entry": entry, "exit": exit_price, "lots": lots, "exit_reason": why,
                       "gross_pnl": round(gross, 6), "spread_cost": round(spread_cost, 6),
                       "commission_cost": round(commission, 6), "slippage_cost": round(slippage, 6),
                       "swap_cost": round(swap_cost, 6), "net_pnl": round(net, 6)})
    return trades


def to_results(trades, strategy_id, dataset_id, dataset_hash):
    return [StrategyTradeResult(
        t["trade_id"], strategy_id, "XAUUSD", t["side"], t["entry_time_utc"], t["exit_time_utc"],
        t["entry_time_utc"], "USD", t["gross_pnl"], t["spread_cost"], t["commission_cost"],
        t["swap_cost"], 0.0, t["slippage_cost"], 0.0, dataset_id, dataset_hash,
        ("mt5:RoboForex-ECN:XAUUSD",), ("g3-evidence:" + dataset_id,)) for t in trades]


def segment(results, bounds):
    out = [[] for _ in range(len(bounds) - 1)]
    for r in results:
        for k in range(len(bounds) - 1):
            if bounds[k] <= r.entry_time_utc < bounds[k + 1]:
                out[k].append(r)
    return [tuple(x) for x in out]


def plain_metrics(rows):
    net = [r.net_pnl for r in sorted(rows, key=lambda r: r.exit_time_utc)]
    if not net:
        return {"trade_count": 0}
    gains = sum(v for v in net if v > 0); losses = -sum(v for v in net if v < 0)
    eq = peak = POLICY.initial_equity; mdd = 0.0
    for v in net:
        eq += v; peak = max(peak, eq); mdd = max(mdd, peak - eq)
    return {"trade_count": len(net), "win_rate_percent": round(100 * sum(v > 0 for v in net) / len(net), 2),
            "profit_factor": round(gains / losses, 4) if losses else None,
            "net_profit": round(sum(net), 2), "expectancy": round(sum(net) / len(net), 4),
            "max_drawdown_pct": round(100 * mdd / POLICY.initial_equity, 4),
            "total_cost": round(sum(r.total_cost for r in rows), 2)}


def strategy_version_hash() -> str:
    h = hashlib.sha256()
    root = Path(__file__).resolve().parent
    for p in sorted((root / "consensus").glob("*.py")) + [Path(__file__).resolve()]:
        h.update(p.name.encode()); h.update(p.read_bytes())
    return h.hexdigest()


def run(data_dir: str, out_dir: str, processes: int = 8) -> dict:
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    _init(data_dir)
    m15 = _G["prepared"]["M15"].full
    cache = out / "decisions.jsonl"
    if cache.exists():
        decisions = [json.loads(x) for x in cache.read_text().splitlines()]
    else:
        idx = list(range(400, len(m15) + 1))
        with Pool(processes, initializer=_init, initargs=(data_dir,)) as pool:
            decisions = [list(x) for x in pool.imap(_decide, idx, chunksize=500)]
        cache.write_text("\n".join(json.dumps(d) for d in decisions))
    meta = json.loads((Path(data_dir) / "export_meta.json").read_text())
    file_hashes = {tf: meta["files"][tf]["sha256"] for tf in ("M15", "H1", "H4")}
    dataset_hash = hashlib.sha256(json.dumps(file_hashes, sort_keys=True).encode()).hexdigest()
    dataset_id = "roboforex-ecn-xauusd-m15h1h4-export-2026-12-13"
    span = timedelta(seconds=900)
    first = m15.opens[decisions[0][0] - 1] + span
    last = m15.opens[-1] + span
    total = last - first
    holdout_start = first + total * (1 - HOLDOUT_FRACTION)
    seg = (holdout_start - first) / WF_SEGMENTS
    iso = lambda t: t.isoformat().replace("+00:00", "Z")
    bounds = [iso(first + seg * k) for k in range(WF_SEGMENTS)] + [iso(holdout_start), iso(last + span)]
    from collections import Counter
    summary = {"decisions": len(decisions), "actions": dict(Counter(d[1] for d in decisions)),
               "top_reasons": dict(Counter(d[2] for d in decisions).most_common(12)),
               "baseline_signals": sum(1 for d in decisions if d[4]),
               "dropped_dst_duplicate_bars": {tf: _G["extra"][tf][2] for tf in _G["extra"]},
               "segment_bounds_utc": bounds, "dataset_hash": dataset_hash, "file_hashes": file_hashes}
    svh = strategy_version_hash()
    as_of = iso(datetime.now(timezone.utc).replace(microsecond=0))
    results = {"summary": summary, "policy": asdict(POLICY), "strategy_version_hash": svh, "runs": {}}
    scenarios = {"base": Costs(), "stress_2x_spread_slippage": Costs(slippage_points_per_side=10.0, spread_multiplier=2.0)}
    reports = {}
    for sc_name, costs in scenarios.items():
        for strat, col in (("consensus_v1", 3), ("baseline_ema_rsi", 4)):
            signals = [(d[0], d[col]) for d in decisions]
            trades = simulate(signals, costs, f"{strat}-{sc_name}")
            rows = to_results(trades, strat, dataset_id, dataset_hash)
            segs = segment(rows, bounds)
            folds = [WalkForwardFold(f"fold_{k+1}", segs[k], segs[k+1], segs[k+2]) for k in range(4)]
            holdout = segs[WF_SEGMENTS]
            rep = validate_strategy(strategy_id=strat, strategy_version_hash=svh, instrument_id="XAUUSD",
                                    as_of_utc=as_of, folds=folds, frozen_holdout=holdout,
                                    holdout_frozen=True, policy=POLICY)
            assert verify_strategy_validation_report(rep) and not rep.execution_allowed
            reports[(sc_name, strat)] = rep
            (out / f"trades_{strat}_{sc_name}.csv").write_text(
                ",".join(trades[0].keys()) + "\n" + "\n".join(",".join(str(v) for v in t.values()) for t in trades)
                if trades else "no trades\n")
            results["runs"][f"{strat}|{sc_name}"] = {
                "disposition": rep.disposition.value, "reasons": list(rep.reasons),
                "report_hash": rep.report_hash, "dataset_manifest_hash": rep.dataset_manifest_hash,
                "all_trades": plain_metrics(rows),
                "in_sample_S1_S2": plain_metrics(segs[0] + segs[1]),
                "segments": {f"S{k+1}": plain_metrics(segs[k]) for k in range(WF_SEGMENTS)},
                "oos_folds_validator": list(rep.out_of_sample_metrics),
                "holdout_validator": rep.frozen_holdout_metrics,
                "exit_reasons": dict(Counter(t["exit_reason"] for t in trades))}
        v = evaluate_feature_ablation(reports[(sc_name, "baseline_ema_rsi")], reports[(sc_name, "consensus_v1")],
                                      feature_id="consensus_v1_vs_ea_baseline", policy=POLICY)
        results["runs"][f"ablation|{sc_name}"] = asdict(v)
    (out / "g3_results.json").write_text(json.dumps(results, indent=2, default=str))
    return results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="MGX G3 offline walk-forward (research only, no orders)")
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--processes", type=int, default=8)
    a = ap.parse_args(argv)
    r = run(a.data_dir, a.out_dir, a.processes)
    print(json.dumps({k: {"disposition": v.get("disposition"), "verdict": v.get("verdict"), "reasons": v.get("reasons")} for k, v in r["runs"].items()}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
