"""ASI V4 offline probability calibration, using cost-adjusted closed-trade labels."""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import re
import sys

from crisis_replay import MAX_ROWS, _bytes, _number, _rows, _unique, _utc, load_replay_inputs

COLUMNS = ["strategy_id", "trade_id", "forecast_utc", "entry_utc", "probability_positive"]
KEYS = {"schema", "strategy_id", "model_sha256", "fit_end_utc", "evaluation_start_utc",
        "bins", "min_window_trades", "min_window_days", "min_fit_bin", "min_brier_gain"}
_EVENT = "CLOSED_PNL_POSITIVE_AFTER_INCREMENTAL_STRESS"


@dataclass(frozen=True)
class Observation:
    trade_id: str
    time: datetime
    p: float
    y: int


def _policy(raw, cfg, start, end):
    obj = json.loads(raw, object_pairs_hook=_unique)
    if (not isinstance(obj, dict) or set(obj) != KEYS or type(obj["schema"]) is not int
            or obj["schema"] != 1 or not isinstance(obj["strategy_id"], str)
            or obj["strategy_id"] not in cfg["strategy_ids"]
            or not isinstance(obj["model_sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", obj["model_sha256"])):
        raise ValueError("invalid calibration policy or candidate version")
    fit_end = _utc(obj["fit_end_utc"])
    evaluation_start = _utc(obj["evaluation_start_utc"])
    if not start < fit_end <= evaluation_start < end:
        raise ValueError("fit and evaluation windows must be chronological and disjoint")
    specs = {"bins": (2, 20), "min_window_trades": (max(2, cfg["min_sample"]), MAX_ROWS),
             "min_fit_bin": (2, MAX_ROWS), "min_window_days": (2, 1000)}
    for key, (floor, ceiling) in specs.items():
        n = obj[key]
        if type(n) is not int or not floor <= n <= ceiling:
            raise ValueError(f"invalid {key}")
    gain = obj["min_brier_gain"]
    if type(gain) not in (int, float) or not 0 < gain < 1:
        raise ValueError("invalid minimum Brier improvement")
    return obj, fit_end, evaluation_start


def _frozen_observations(rows, trades, extra, start, fit_end, evaluation_start, end, sid):
    fit, final = [], []
    seen = set()
    trades = {trade.trade_id: trade for trade in trades}
    for row in rows:
        key = row["trade_id"]
        if row["strategy_id"] != sid or key not in trades or key in seen:
            raise ValueError("unexpected, unknown or duplicate forecast")
        seen.add(key)
        forecast, entry = _utc(row["forecast_utc"]), _utc(row["entry_utc"])
        trade = trades[key]
        closed = trade.exit_time_utc
        if not start <= forecast < entry <= closed < end:
            raise ValueError("forecast must precede entry and resolve within the replay")
        p = _number(row["probability_positive"], "forecast probability", 0.0, 1.0)
        observed = Observation(key, forecast, p, int(trade.net_pnl - extra[(sid, key)] > 0))
        if closed < fit_end:
            fit.append(observed)
        elif forecast >= evaluation_start:
            final.append(observed)
        else:
            raise ValueError("forecast or label crosses the frozen split or falls in the embargo gap")
    if set(trades) != seen:
        raise ValueError("every candidate trade requires exactly one pre-entry forecast")
    return sorted(fit, key=lambda x: (x.time, x.trade_id)), sorted(final, key=lambda x: (x.time, x.trade_id))


def _bucket(p, n):
    return min(n - 1, int(n * p))


def _by_bin(records, n):
    out = [[] for _ in range(n)]
    for row in records:
        out[_bucket(row.p, n)].append(row)
    return out


def _brier(probabilities, outcomes):
    return math.fsum((p - y) ** 2 for p, y in zip(probabilities, outcomes, strict=True)) / len(outcomes)


def _ece(probabilities, outcomes, n):
    values = [[] for _ in range(n)]
    for p, y in zip(probabilities, outcomes, strict=True):
        values[_bucket(p, n)].append((p, y))
    return math.fsum(abs(math.fsum(p - y for p, y in b)) for b in values) / len(outcomes)


def calibrate(manifest_path, trades_path, costs_path, forecasts_path, policy_path):
    blobs, cfg, start, end, groups, extra = load_replay_inputs(manifest_path, trades_path, costs_path)
    policy_raw, forecasts_raw = _bytes(policy_path), _bytes(forecasts_path)
    plan, fit_end, evaluation_start = _policy(policy_raw, cfg, start, end)
    sid, n = plan["strategy_id"], plan["bins"]
    fit, final = _frozen_observations(_rows(forecasts_raw, COLUMNS), groups[sid], extra,
                                      start, fit_end, evaluation_start, end, sid)
    fits, finals = _by_bin(fit, n), _by_bin(final, n)
    by_window = [{"trades": len(w), "forecast_days": len({r.time.date() for r in w}),
                  "positive_labels": sum(r.y for r in w)} for w in (fit, final)]
    report = {"schema": "mgx-v4-offline-confidence-calibration-v1", "target_event": _EVENT,
              "scenario": cfg, "plan": plan, "fit": by_window[0], "evaluation": by_window[1],
              "input_sha256": {name: hashlib.sha256(raw).hexdigest() for name, raw in
                               {**blobs, "forecasts": forecasts_raw, "calibration_plan": policy_raw}.items()},
              "provenance_verified": False, "preregistration_verified": False,
              "diagnostic_status": "NO_TRADE", "execution_allowed": False,
              "promotion_allowed": False, "metrics": None,
              "fit_bin_counts": [len(b) for b in fits], "evaluation_raw_bin_counts": [len(b) for b in finals],
              "limits": [
                  "Closed trades only; performance on untraded signals is not measured.",
                  "Dates and digest are declarations. Timestamp validation does not prove provenance or prevent upstream leakage.",
                  "Descriptive scores only. Dependence, sample selection and market changes limit conclusions.",
                  "Calibration compares event probabilities, not returns or authorization to trade.",
              ]}
    if any(w["trades"] < plan["min_window_trades"] or w["forecast_days"] < plan["min_window_days"]
           or not 0 < w["positive_labels"] < w["trades"] for w in by_window):
        report["reason"] = "INSUFFICIENT_WINDOW_EVIDENCE_OR_LABEL_VARIATION"
        return report
    if any(f and len(b) < plan["min_fit_bin"] for b, f in zip(fits, finals, strict=True)):
        report["reason"] = "EVALUATION_BIN_UNSUPPORTED_BY_FIT"
        return report

    prior = sum(r.y for r in fit) / len(fit)
    # Smoothed empirical rate with two prior pseudo-observations. Never refit on evaluation outcomes.
    rates = [(sum(row.y for row in b) + 2 * prior) / (len(b) + 2)
             if len(b) >= plan["min_fit_bin"] else None for b in fits]
    given = [r.p for r in final]
    mapped = [rates[_bucket(r.p, n)] for r in final]
    outcomes = [r.y for r in final]
    raw, corrected, base = (_brier(p, outcomes) for p in (given, mapped, [prior] * len(final)))
    improvement = min(raw, base) - corrected
    report["metrics"] = {"brier_raw": raw, "brier_calibrated": corrected,
                         "brier_frozen_base_rate": base, "brier_gain_vs_best_baseline": improvement,
                         "ece_raw": _ece(given, outcomes, n), "ece_calibrated": _ece(mapped, outcomes, n),
                         "frozen_fit_base_rate": prior, "fit_bucket_probability": rates,
                         "evaluation_reliability_by_raw_bin": [
                             {"count": len(b), "mean_raw_probability": math.fsum(r.p for r in b) / len(b),
                              "observed_positive_fraction": sum(r.y for r in b) / len(b),
                              "fit_only_probability": rates[i]} if b else None
                             for i, b in enumerate(finals)
                         ]}
    if improvement >= plan["min_brier_gain"]:
        report.update(diagnostic_status="RESEARCH_REVIEW_REQUIRED",
                      reason="HOLDOUT_SCORE_IMPROVED_NOT_VALIDATED_OR_AUTHORIZED")
    else:
        report["reason"] = "CALIBRATION_DID_NOT_BEAT_BOTH_BASELINES_BY_MINIMUM"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    names = ("manifest", "trades", "costs", "forecasts", "policy")
    for flag in names:
        parser.add_argument("--" + flag, type=Path, required=True)
    args = parser.parse_args()
    try:
        result = calibrate(*(getattr(args, name) for name in names))
        print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
        return 0
    except (ValueError, TypeError, OSError, csv.Error, UnicodeError) as exc:
        print(f"Calibration rejected: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
