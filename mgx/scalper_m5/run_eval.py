"""Run the pre-registered shadow M5 scalper evaluation (offline, no orders).

Usage: python -m mgx.scalper_m5.run_eval --bars XAUUSD_M5.csv --ticks-dir days/ --out evidence/
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np

from .sim import Costs, Risk, bar_fill, metrics, passes, run_portfolio, tick_fill, trade_rows
from .strategy import BAR_SECONDS, all_signals, load_bars, load_prereg


def load_day(path: Path):
    z = np.load(path)
    return z["time_msc"], z["bid"], z["ask"]


def tick_run(sigs, day_files, costs, risk):
    """Signals grouped by server day; each day's ticks loaded once."""
    by_day = {}
    for s in sigs:
        by_day.setdefault(s.signal_time // 86400, []).append(s)
    cache = {}

    def fill(s):
        d = s.signal_time // 86400
        if d not in cache:
            cache.clear()
            cache[d] = load_day(day_files[d]) if d in day_files else None
        if cache[d] is None:
            return None
        t, b, a = cache[d]
        return tick_fill(t, b, a, s.signal_time * 1000, s.side, s.stop_dist, s.target_dist, s.max_hold_s, costs.slippage_points)

    chosen = [s for d in sorted(by_day) if d in day_files for s in by_day[d]]
    return run_portfolio(chosen, fill, costs, risk)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--bars", required=True)
    ap.add_argument("--ticks-dir", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    pre = load_prereg()
    th = pre["pass_thresholds_per_window"]
    rk = pre["risk_demo"]
    risk = Risk(rk["start_equity_usd"], rk["risk_per_trade_pct"], rk["daily_loss_lock_pct"], rk["max_dd_lock_pct"])
    c = pre["costs"]
    base = Costs(c["commission_usd_per_million_per_side"], c["slippage_points_per_side"])
    stress = Costs(c["commission_usd_per_million_per_side"], c["stress_slippage_points_per_side"])
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    bars = load_bars(a.bars)
    sigs = all_signals(bars, pre)
    day_files = {}
    for p in sorted(Path(a.ticks_dir).glob("*.npz")):
        t = load_day(p)[0]
        day_files[int(t[0] // 1000 // 86400)] = p
    days = sorted(day_files)
    n_hold = max(1, round(len(days) * 0.2))
    wf_days, ho_days = days[:-n_hold], days[-n_hold:]
    k = len(wf_days) // 4
    windows = [("WF%d" % (i + 1), wf_days[i * k:(i + 1) * k if i < 3 else len(wf_days)]) for i in range(4)]
    windows.append(("HOLDOUT", ho_days))
    res = {"prereg": pre["name"], "tick_days": len(days), "signals_total": {s: len(v) for s, v in sigs.items()}, "tick": {}, "bar": {}}
    t0 = bars.time[0]
    bar_span = (bars.time[-1] - t0) / 5
    for name, ss in sigs.items():
        res["tick"][name] = {}
        verdict = True
        for label, costs in (("base", base), ("stress_2x_slippage", stress)):
            rows = []
            for wname, wdays in windows:
                df = {d: day_files[d] for d in wdays}
                trades = tick_run(ss, df, costs, risk)
                m = metrics(trades, risk.start_equity)
                m["first_day"] = str(np.datetime64(int(wdays[0]) * 86400, "s"))[:10]
                m["last_day"] = str(np.datetime64(int(wdays[-1]) * 86400, "s"))[:10]
                m["days"] = len(wdays)
                m["pass"] = passes(m, th)
                if label == "base":
                    verdict = verdict and m["pass"]
                res["tick"][name].setdefault(label, {})[wname] = m
                rows += [dict(r, window=wname) for r in trade_rows(trades)]
            if rows:
                with open(out / ("trades_tick_%s_%s.csv" % (name, label)), "w", newline="") as f:
                    w = csv.DictWriter(f, fieldnames=list(rows[0]))
                    w.writeheader()
                    w.writerows(rows)
        res["tick"][name]["VERDICT"] = "PASS" if verdict else "FAIL"
        res["bar"][name] = {}
        for i in range(5):
            lo, hi = t0 + i * bar_span, t0 + (i + 1) * bar_span
            sub = [s for s in ss if lo <= s.signal_time < hi]
            trades = run_portfolio(sub, lambda s: bar_fill(bars, s.bar_index + 1, s.side, s.stop_dist, s.target_dist, s.max_hold_s, base.slippage_points), base, risk)
            m = metrics(trades, risk.start_equity)
            m["first_day"] = str(np.datetime64(int(lo), "s"))[:10]
            m["last_day"] = str(np.datetime64(int(hi), "s"))[:10]
            m["pass"] = passes(m, th)
            res["bar"][name]["BAR%d" % (i + 1)] = m
    (out / "scalper_m5_results.json").write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    for name in sigs:
        print(name, res["tick"][name]["VERDICT"])
        for label in ("base", "stress_2x_slippage"):
            for w, m in res["tick"][name][label].items():
                print(" ", label, w, m["first_day"], m["last_day"], m["trades"], m["win_rate_pct"], m["profit_factor"], m["net_usd"], m["expectancy_usd"], m["max_dd_pct"], m["avg_hold_s"], m["pct_hold_lt_30s"], m["pct_profitable_hold_lt_30s"], m["exit_reasons"], m["pass"])
        for w, m in res["bar"][name].items():
            print("  bar", w, m["first_day"], m["trades"], m["win_rate_pct"], m["profit_factor"], m["net_usd"], m["max_dd_pct"], m["pass"])
    return res


if __name__ == "__main__":
    main()
