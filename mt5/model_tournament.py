"""Compare frozen ASI candidate versions offline, with a final holdout veto."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

from crisis_replay import (
    _bytes, _unique, _utc, load_replay_inputs,
)
from model_drift import DriftPolicy, compare_windows, window_summary

KEYS = {"schema", "candidate_version_sha256", "reference_end_utc",
        "selection_end_utc", "evaluation_end_utc", "policy"}
LIMITS = {"min_trades", "min_active_days", "max_expectancy_drop_r",
          "max_nonpositive_increase", "max_realized_drawdown"}
HEX = re.compile(r"[a-f0-9]{64}")


def load_policy(raw, cfg, start, end):
    obj = json.loads(raw, object_pairs_hook=_unique)
    if (not isinstance(obj, dict) or set(obj) != KEYS or type(obj["schema"]) is not int
            or obj["schema"] != 1):
        raise ValueError("invalid tournament policy schema")
    versions = obj["candidate_version_sha256"]
    if (not isinstance(versions, dict) or set(versions) != set(cfg["strategy_ids"])
            or any(not isinstance(sha, str) or not HEX.fullmatch(sha) for sha in versions.values())):
        raise ValueError("every candidate needs a declared immutable version digest")
    ref_end = _utc(obj["reference_end_utc"])
    select_end = _utc(obj["selection_end_utc"])
    evaluation_end = _utc(obj["evaluation_end_utc"])
    if not start < ref_end < select_end < evaluation_end == end:
        raise ValueError("reference, selection and evaluation must be chronological and disjoint")
    rules = obj["policy"]
    if not isinstance(rules, dict) or set(rules) != LIMITS:
        raise ValueError("complete tournament drift policy is required")
    parsed = DriftPolicy(**rules)
    if parsed.min_trades < max(2, cfg["min_sample"]):
        raise ValueError("tournament cannot bypass the replay minimum sample")
    return obj, parsed, ref_end, select_end


def evaluate(manifest_path, trades_path, costs_path, policy_path):
    blobs, cfg, start, end, groups, extra = load_replay_inputs(manifest_path, trades_path, costs_path)
    raw_policy = _bytes(policy_path)
    plan, policy, ref_end, select_end = load_policy(raw_policy, cfg, start, end)
    diagnostics, eligible = [], []
    for sid, trades in groups.items():
        ref, stage = [], []
        for trade in trades:
            if trade.exit_time_utc < ref_end:
                ref.append(trade)
            elif trade.exit_time_utc < select_end:
                stage.append(trade)
        reference = window_summary(ref, extra, cfg["starting_equity"], policy)
        selection = window_summary(stage, extra, cfg["starting_equity"], policy)
        drift = compare_windows(reference, selection, policy)
        item = {"strategy_id": sid, "version_sha256": plan["candidate_version_sha256"][sid],
                "reference": reference, "selection": selection, "selection_drift": drift}
        diagnostics.append(item)
        if drift["status"] == "NO_THRESHOLD_BREACH" and selection["net_pnl"] > 0:
            eligible.append(item)

    output = {"schema": "mgx-v4-offline-tournament-v1", "scenario": cfg,
              "frozen_plan": plan,
              "input_sha256": {name: hashlib.sha256(raw).hexdigest() for name, raw in
                               {**blobs, "tournament_plan": raw_policy}.items()},
              "provenance_verified": False, "policy_preregistration_verified": False,
              "no_trade_baseline": {"trade_count": 0, "net_pnl": 0, "max_realized_drawdown": 0},
              "selection_only": diagnostics, "candidate_for_holdout": None, "holdout": None,
              "diagnostic_status": "NO_TRADE", "review_candidate": None,
              "execution_allowed": False, "promotion_allowed": False,
              "limitations": [
                  "Closed trades are partitioned by exit time; entry-time and label leakage cannot be ruled out.",
                  "Declared digests and timestamp split do not prove source, preregistration or sealed holdout.",
                  "Thresholds are descriptive; no significance, calibrated failure probability or expected profit claimed.",
                  "Closed realized drawdown excludes open PnL, intraday equity, margin and missed fills.",
              ]}
    if any(item["selection_drift"]["status"] == "INSUFFICIENT_SAMPLE" for item in diagnostics):
        output["reason"] = "INCOMPLETE_COMPARABLE_SELECTION_EVIDENCE"
        return output
    if not eligible:
        output["reason"] = "NO_CANDIDATE_BEATS_NO_TRADE_WITHOUT_DRIFT_FLAG"
        return output
    best_net = max(item["selection"]["net_pnl"] for item in eligible)
    winners = [item for item in eligible if item["selection"]["net_pnl"] == best_net]
    if len(winners) != 1:
        output["reason"] = "AMBIGUOUS_SELECTION_TIE"
        return output

    # Only the preselected candidate gets a holdout score. No substitution or reranking.
    chosen = winners[0]
    sid = chosen["strategy_id"]
    holdout = window_summary((trade for trade in groups[sid] if trade.exit_time_utc >= select_end),
                             extra, cfg["starting_equity"], policy)
    drift = compare_windows(chosen["reference"], holdout, policy)
    output.update(candidate_for_holdout=sid, holdout={"strategy_id": sid, "metrics": holdout,
                  "drift_vs_reference": drift})
    if not holdout["adequate"]:
        output["reason"] = "HOLDOUT_INSUFFICIENT_SAMPLE"
    elif holdout["net_pnl"] <= 0:
        output["reason"] = "HOLDOUT_DID_NOT_BEAT_NO_TRADE"
    elif drift["status"] != "NO_THRESHOLD_BREACH":
        output["reason"] = "HOLDOUT_DRIFT_VETO"
    else:
        output.update(diagnostic_status="RESEARCH_REVIEW_REQUIRED", review_candidate=sid,
                      reason="REVIEW_ONLY_NOT_VALIDATED_OR_AUTHORIZED")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "trades", "costs", "policy"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        result = evaluate(args.manifest, args.trades, args.costs, args.policy)
        print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
        return 0
    except (ValueError, TypeError, OSError, csv.Error, UnicodeError) as exc:
        print(f"Tournament rejected: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
