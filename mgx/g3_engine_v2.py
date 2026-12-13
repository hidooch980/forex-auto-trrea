"""Consensus engine v2 offline evaluation: development walk-forward + NEW frozen holdout (XAUUSD).

Research only. Replays the v1 voters/quorum/Risk Gate on closed M15 bars, applies
each pre-registered v2 variant (mgx.consensus.v2.VARIANTS), simulates fills with
the G3 cost model (mgx.g3_walkforward.simulate: bar data, stop checked before
target inside a bar, gaps at the open) and scores the pre-registered criteria.
It never connects to a broker and grants no execution authority.

Data split (frozen in mgx/docs/CONSENSUS_ENGINE_V2_PREREG.md before any v2 run):
  development  : first decision .. 2025-06-01 (6 equal segments, 4 folds, OOS = S3..S6)
  new holdout  : 2025-06-01 .. 2026-02-06 00:00 UTC (run once, no selection after it)
  consumed     : 2026-02-06 .. end (the v1 G3 holdout; reference only, labelled CONSUMED)
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from multiprocessing import Pool
from pathlib import Path

from mgx import g3_walkforward as g3
from mgx.consensus.engine import FinalAction
from mgx.consensus.execution import ExecutionParams, plan_execution
from mgx.consensus.market import MarketView, NewsInput, SpreadSample, TF_SECONDS
from mgx.consensus.v2 import VARIANTS, filter_reason
from mgx.strategy_validation import WalkForwardFold, validate_strategy, verify_strategy_validation_report

DEV_END_UTC = "2025-06-01T00:00:00Z"
NEW_HOLDOUT_END_UTC = "2026-02-06T00:00:00Z"
DEV_SEGMENTS = 6
VARIANTS_TRIED = len(VARIANTS)          # multiple-testing count reported with every result
FAMILY_ALPHA = 0.05

# Pre-registered pass criteria (unchanged from G3 v1).
MIN_PF = 1.2
MIN_EXPECTANCY = 0.0
MAX_DD_PCT = 5.0
MIN_TRADES_PER_WINDOW = 30

SCENARIOS = {
    "base": g3.Costs(),
    "stress_2x_slippage": g3.Costs(slippage_points_per_side=10.0),
    "stress_2x_spread_2x_slippage": g3.Costs(slippage_points_per_side=10.0, spread_multiplier=2.0),
}


def _iso(t: datetime) -> str:
    return t.isoformat().replace("+00:00", "Z")


def _decide_v2(index: int):
    m15 = g3._G["prepared"]["M15"].full
    spreads = g3._G["extra"]["M15"][0]
    span = timedelta(seconds=TF_SECONDS["M15"])
    when = m15.opens[index - 1] + span
    bars = {tf: g3._G["prepared"][tf].at(when, 400) for tf in ("M15", "H1", "H4")}
    spread = SpreadSample(spreads[index - 1], g3.SPEC.point, tuple(spreads[max(0, index - 97):index - 1]))
    view = MarketView("XAUUSD", when, bars, spread, NewsInput(when, ()), None)
    d = g3._G["engine"].decide(view, g3.SPEC, g3.POLICY.initial_equity)
    if d.action is not FinalAction.SHADOW_WOULD_ENTER or d.plan is None:
        return [index, d.reason, None, {}]
    v1 = g3._plan_dict(d.plan)
    out = {}
    for v in VARIANTS:
        why = filter_reason(view, d.plan.side, d.consensus, v.filters)
        if why is not None:
            out[v.name] = why
            continue
        p, reason = plan_execution(d.plan.side, view, g3.SPEC, g3.POLICY.initial_equity, v.execution,
                                   d.effective_risk_pct)
        out[v.name] = g3._plan_dict(p) if p is not None else reason
    return [index, d.reason, v1, out]


def metrics(trades, risk_by_id=None):
    net = [t["net_pnl"] for t in sorted(trades, key=lambda t: t["exit_time_utc"])]
    if not net:
        return {"trades": 0}
    gains = sum(v for v in net if v > 0); losses = -sum(v for v in net if v < 0)
    eq = peak = g3.POLICY.initial_equity; mdd = 0.0
    for v in net:
        eq += v; peak = max(peak, eq); mdd = max(mdd, peak - eq)
    n = len(net); mean = sum(net) / n
    sd = math.sqrt(sum((v - mean) ** 2 for v in net) / (n - 1)) if n > 1 else 0.0
    t_stat = mean / sd * math.sqrt(n) if sd > 0 else 0.0
    p_one_sided = 0.5 * math.erfc(t_stat / math.sqrt(2))   # normal approx., H1: mean > 0
    return {"trades": n, "win_pct": round(100 * sum(v > 0 for v in net) / n, 2),
            "pf": round(gains / losses, 3) if losses else None, "net_usd": round(sum(net), 2),
            "expectancy_usd": round(mean, 3), "max_dd_pct": round(100 * mdd / g3.POLICY.initial_equity, 2),
            "t_stat": round(t_stat, 3), "p_one_sided": round(p_one_sided, 4),
            "exits": dict(Counter(t["exit_reason"] for t in trades))}


def window_ok(m) -> list[str]:
    fails = []
    if m.get("trades", 0) < MIN_TRADES_PER_WINDOW:
        fails.append("trades<%d" % MIN_TRADES_PER_WINDOW)
    if m.get("trades", 0):
        pf = m["pf"]
        if pf is not None and pf < MIN_PF:
            fails.append("pf<%.1f" % MIN_PF)
        if m["expectancy_usd"] < MIN_EXPECTANCY:
            fails.append("expectancy<0")
        if m["max_dd_pct"] > MAX_DD_PCT:
            fails.append("dd>%.0f%%" % MAX_DD_PCT)
    return fails


def split(trades, bounds):
    out = [[] for _ in range(len(bounds) - 1)]
    for t in trades:
        for k in range(len(bounds) - 1):
            if bounds[k] <= t["entry_time_utc"] < bounds[k + 1]:
                out[k].append(t)
                break
    return out


def run(data_dir: str, out_dir: str, processes: int = 8, phase: str = "dev") -> dict:
    if phase not in ("dev", "all"):
        raise ValueError("phase must be dev or all")
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    g3._init(data_dir)
    m15 = g3._G["prepared"]["M15"].full
    cache = out / "decisions_v2.jsonl"
    if cache.exists():
        decisions = [json.loads(x) for x in cache.read_text().splitlines()]
    else:
        idx = list(range(400, len(m15) + 1))
        with Pool(processes, initializer=g3._init, initargs=(data_dir,)) as pool:
            decisions = [x for x in pool.imap(_decide_v2, idx, chunksize=500)]
        cache.write_text("\n".join(json.dumps(d) for d in decisions))
    span = timedelta(seconds=900)
    first = m15.opens[decisions[0][0] - 1] + span
    last_close = m15.opens[-1] + span
    dev_end = datetime.fromisoformat(DEV_END_UTC.replace("Z", "+00:00"))
    seg = (dev_end - first) / DEV_SEGMENTS
    dev_bounds = [_iso(first + seg * k) for k in range(DEV_SEGMENTS)] + [DEV_END_UTC]
    all_bounds = dev_bounds + [NEW_HOLDOUT_END_UTC, _iso(last_close + span)]
    meta = json.loads((Path(data_dir) / "export_meta.json").read_text())
    file_hashes = {tf: meta["files"][tf]["sha256"] for tf in ("M15", "H1", "H4")}
    dataset_hash = hashlib.sha256(json.dumps(file_hashes, sort_keys=True).encode()).hexdigest()
    h = hashlib.sha256()
    root = Path(__file__).resolve().parent
    for p in sorted((root / "consensus").glob("*.py")) + [root / "g3_walkforward.py", Path(__file__).resolve()]:
        h.update(p.name.encode()); h.update(p.read_bytes())
    svh = h.hexdigest()
    results = {"phase": phase, "variants_tried": VARIANTS_TRIED, "family_alpha": FAMILY_ALPHA,
               "bonferroni_alpha_per_variant": round(FAMILY_ALPHA / VARIANTS_TRIED, 4),
               "fill_model": "M15 bars, stop-before-target inside a bar, gap fills at open (no tick data available)",
               "dataset_hash": dataset_hash, "strategy_version_hash": svh,
               "bounds_utc": {"dev_segments": dev_bounds, "new_holdout": [DEV_END_UTC, NEW_HOLDOUT_END_UTC],
                              "consumed_holdout": [NEW_HOLDOUT_END_UTC, _iso(last_close + span)]},
               "variants": {v.name: {"filters": asdict(v.filters), "execution": asdict(v.execution)} for v in VARIANTS},
               "v2_reject_reasons": {}, "runs": {}}
    for v in VARIANTS:
        results["v2_reject_reasons"][v.name] = dict(Counter(
            (d[3].get(v.name) if isinstance(d[3].get(v.name), str) else "ENTER")
            for d in decisions if d[2] is not None and _iso(m15.opens[d[0] - 1] + span) < DEV_END_UTC))
    strategies = [("consensus_v1_reference", None, ExecutionParams())] + [(v.name, v.name, v.execution) for v in VARIANTS]
    as_of = _iso(datetime.now(timezone.utc).replace(microsecond=0))
    for sc_name, costs in SCENARIOS.items():
        for strat, key, params in strategies:
            sig = [(d[0], d[2] if key is None else (d[3].get(key) if isinstance(d[3].get(key), dict) else None))
                   for d in decisions]
            trades = g3.simulate(sig, costs, f"{strat}-{sc_name}", params)
            if phase == "dev":
                trades = [t for t in trades if t["entry_time_utc"] < DEV_END_UTC]
            parts = split(trades, all_bounds)
            segs = parts[:DEV_SEGMENTS]
            oos = segs[2:]
            run_res = {"dev_segments": {f"S{k+1}": metrics(segs[k]) for k in range(DEV_SEGMENTS)},
                       "dev_oos_S3_S6": metrics([t for s in oos for t in s])}
            dev_fails = {f"S{k+3}": window_ok(metrics(s)) for k, s in enumerate(oos)}
            run_res["dev_oos_window_fails"] = {k: v for k, v in dev_fails.items() if v}
            rows = g3.to_results(trades, strat, "roboforex-ecn-xauusd-2026-12-13", dataset_hash)
            rsegs = g3.segment(rows, all_bounds)
            folds = [WalkForwardFold(f"fold_{k+1}", rsegs[k], rsegs[k + 1], rsegs[k + 2]) for k in range(4)]
            if phase == "all":
                run_res["new_holdout"] = metrics(parts[DEV_SEGMENTS])
                run_res["new_holdout_fails"] = window_ok(run_res["new_holdout"])
                run_res["consumed_holdout_reference_only"] = metrics(parts[DEV_SEGMENTS + 1])
                rep = validate_strategy(strategy_id=strat, strategy_version_hash=svh, instrument_id="XAUUSD",
                                        as_of_utc=as_of, folds=folds, frozen_holdout=rsegs[DEV_SEGMENTS],
                                        holdout_frozen=True, policy=replace(g3.POLICY, trials_tested=1))
                assert verify_strategy_validation_report(rep) and not rep.execution_allowed
                run_res["validator_disposition_trials1"] = rep.disposition.value
                run_res["validator_reasons"] = list(rep.reasons)[:8]
            results["runs"][f"{strat}|{sc_name}"] = run_res
            if trades:
                (out / f"trades_{strat}_{sc_name}_{phase}.csv").write_text(
                    ",".join(trades[0].keys()) + "\n" + "\n".join(",".join(str(x) for x in t.values()) for t in trades))
    if phase == "all":
        verdicts = {}
        for strat, _, _ in strategies:
            base = results["runs"][f"{strat}|base"]
            stress = results["runs"][f"{strat}|stress_2x_slippage"]
            reasons = []
            if base["dev_oos_window_fails"]:
                reasons.append("dev_oos:" + ";".join(f"{k}={','.join(v)}" for k, v in base["dev_oos_window_fails"].items()))
            if base["new_holdout_fails"]:
                reasons.append("new_holdout:" + ",".join(base["new_holdout_fails"]))
            if stress["new_holdout_fails"] or stress["dev_oos_window_fails"]:
                reasons.append("stress_2x_slippage_fails")
            verdicts[strat] = {"verdict": "PASS" if not reasons else "FAIL", "reasons": reasons,
                               "holdout_p_one_sided": base["new_holdout"].get("p_one_sided"),
                               "significant_after_bonferroni": (base["new_holdout"].get("p_one_sided", 1.0)
                                                                < FAMILY_ALPHA / VARIANTS_TRIED)}
        results["verdicts"] = verdicts
    (out / f"engine_v2_results_{phase}.json").write_text(json.dumps(results, indent=2, default=str))
    return results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="MGX consensus v2 offline evaluation (research only, no orders)")
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--processes", type=int, default=8)
    ap.add_argument("--phase", choices=("dev", "all"), default="dev",
                    help="dev = development period only; all = also the new holdout (run once)")
    a = ap.parse_args(argv)
    r = run(a.data_dir, a.out_dir, a.processes, a.phase)
    print(json.dumps(r.get("verdicts", {}), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
