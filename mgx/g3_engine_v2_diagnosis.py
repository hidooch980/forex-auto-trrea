"""Loss diagnosis of consensus v1 on the DEVELOPMENT period only (research, no orders).

Reads the v1 G3 evidence (decisions.jsonl + trade CSV) and the bar export, and
summarises the trades whose entry is before the development cutoff: R-multiple
distribution, exit reasons, maximum favourable excursion (MFE) in R, and
performance by session / UTC hour / H4 trend alignment. Trades on or after the
cutoff are deliberately ignored so the new holdout stays unseen.
"""
from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from mgx import g3_walkforward as g3
from mgx.consensus import indicators as ind

DEV_CUTOFF_UTC = "2025-06-01T00:00:00Z"


def h4_trend(when: datetime) -> str:
    bars = g3._G["prepared"]["H4"].at(when, 400)
    fast, slow = ind.ema_last(bars.closes, 20), ind.ema_last(bars.closes, 50)
    if fast is None or slow is None:
        return "NA"
    close = bars.closes[-1]
    if fast > slow and close > slow:
        return "UP"
    if fast < slow and close < slow:
        return "DOWN"
    return "FLAT"


def session_of(hour: int) -> str:
    if hour >= 21 or hour < 1:
        return "21-01_rollover_thin"
    if hour < 7:
        return "01-07_asia"
    if hour < 12:
        return "07-12_london"
    if hour < 17:
        return "12-17_london_ny_overlap"
    return "17-21_ny_late"


def _agg(rows):
    if not rows:
        return {"n": 0}
    net = [r["net"] for r in rows]
    g = sum(v for v in net if v > 0); l = -sum(v for v in net if v < 0)
    return {"n": len(rows), "win_pct": round(100 * sum(v > 0 for v in net) / len(net), 1),
            "pf": round(g / l, 3) if l else None, "net": round(sum(net), 1),
            "mean_R": round(sum(r["R"] for r in rows) / len(rows), 3)}


def diagnose(data_dir: str, evidence_dir: str) -> dict:
    g3._init(data_dir)
    m15 = g3._G["prepared"]["M15"].full
    span = timedelta(seconds=900)
    decisions = {d[0]: d for d in (json.loads(x) for x in
                 (Path(evidence_dir) / "decisions.jsonl").read_text().splitlines())}
    by_time = {}
    for idx, d in decisions.items():
        if d[3]:
            by_time[(m15.opens[idx - 1] + span).isoformat().replace("+00:00", "Z")] = (idx, d[3])
    rows = []
    with (Path(evidence_dir) / "trades_consensus_v1_base.csv").open() as fh:
        for t in csv.DictReader(fh):
            if t["entry_time_utc"] >= DEV_CUTOFF_UTC:
                continue
            idx, plan = by_time[t["entry_time_utc"]]
            sign = 1.0 if t["side"] == "BUY" else -1.0
            risk_cash = float(t["lots"]) * plan["stop_distance"] * 100.0
            entry = float(t["entry"]); dist = plan["stop_distance"]
            exit_t = t["exit_time_utc"]
            mfe = mae = 0.0
            j = idx
            while j < len(m15) and (m15.opens[j] + span).isoformat().replace("+00:00", "Z") <= exit_t:
                mfe = max(mfe, (m15.highs[j] - entry if sign > 0 else entry - m15.lows[j]) / dist)
                mae = max(mae, (entry - m15.lows[j] if sign > 0 else m15.highs[j] - entry) / dist)
                j += 1
            when = datetime.fromisoformat(t["entry_time_utc"].replace("Z", "+00:00"))
            trend = h4_trend(when)
            aligned = ("WITH" if (trend == "UP" and sign > 0) or (trend == "DOWN" and sign < 0)
                       else "AGAINST" if trend in ("UP", "DOWN") else "FLAT")
            cost = sum(float(t[k]) for k in ("spread_cost", "commission_cost", "slippage_cost", "swap_cost"))
            rows.append({"net": float(t["net_pnl"]), "gross": float(t["gross_pnl"]), "cost": cost,
                         "R": float(t["net_pnl"]) / risk_cash, "gross_R": float(t["gross_pnl"]) / risk_cash,
                         "cost_R": cost / risk_cash, "exit": t["exit_reason"], "mfe": mfe, "mae": mae,
                         "hour": when.hour, "session": session_of(when.hour), "h4": aligned,
                         "side": t["side"]})
    out = {"dev_cutoff_utc": DEV_CUTOFF_UTC, "all": _agg(rows)}
    bins = [(-99, -1.05), (-1.05, -0.5), (-0.5, -0.05), (-0.05, 0.05), (0.05, 0.5), (0.5, 1.0),
            (1.0, 1.5), (1.5, 99)]
    out["R_histogram_net"] = {f"[{a},{b})": sum(a <= r["R"] < b for r in rows) for a, b in bins}
    out["mean_cost_R"] = round(sum(r["cost_R"] for r in rows) / len(rows), 3)
    out["mean_gross_R"] = round(sum(r["gross_R"] for r in rows) / len(rows), 3)
    for key in ("exit", "session", "h4", "side"):
        groups = defaultdict(list)
        for r in rows:
            groups[r[key]].append(r)
        out["by_" + key] = {k: _agg(v) for k, v in sorted(groups.items())}
    hours = defaultdict(list)
    for r in rows:
        hours[r["hour"]].append(r)
    out["by_hour_utc"] = {h: _agg(v) for h, v in sorted(hours.items())}
    out["mfe_R_reached_share"] = {str(x): round(sum(r["mfe"] >= x for r in rows) / len(rows), 3)
                                  for x in (0.5, 1.0, 1.5, 2.0, 2.5, 3.0)}
    stop_losers = [r for r in rows if r["R"] < -0.5]
    out["losers_mfe_before_stop"] = {str(x): round(sum(r["mfe"] >= x for r in stop_losers) / max(1, len(stop_losers)), 3)
                                     for x in (0.5, 1.0)}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--evidence-dir", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    res = diagnose(a.data_dir, a.evidence_dir)
    Path(a.out).write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
