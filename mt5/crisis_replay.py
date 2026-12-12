"""MGX V4.0: deterministic, offline incremental-cost replay of closed trades."""
from __future__ import annotations

import argparse
import csv
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import io
import json
import math
from pathlib import Path
import re
import sys
import tempfile

from strategy_arena import evaluate_strategy, load_trades_csv

MAX_BYTES = 16 * 1024 * 1024
MAX_ROWS = 100_000
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,95}")
MANIFEST = {
    "schema", "scenario_id", "input_provenance", "window_start_utc",
    "window_end_utc", "starting_equity", "currency", "strategy_ids",
    "source_commit", "cost_basis", "cost_evidence_ref", "min_sample",
}
TRADES = ["trade_id", "strategy_id", "exit_time_utc", "net_pnl", "initial_risk_cash"]
COSTS = ["trade_id", "strategy_id", "extra_execution_cost"]


def _bytes(path):
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise ValueError(f"{Path(path).name}: empty or over size limit")
    return data


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate manifest field")
        result[key] = value
    return result


def _utc(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value
    ):
        raise ValueError("manifest window must contain UTC timestamps ending in Z")
    return datetime.fromisoformat(value[:-1] + "+00:00").astimezone(timezone.utc)


def _token(value):
    return isinstance(value, str) and ID.fullmatch(value) is not None


def _number(value, name, minimum, maximum):
    if isinstance(value, bool):
        raise ValueError(f"invalid {name}")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"invalid {name}") from exc
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise ValueError(f"invalid {name}")
    return number


def _config(raw):
    cfg = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(cfg, dict) or set(cfg) != MANIFEST or type(cfg["schema"]) is not int or cfg["schema"] != 1:
        raise ValueError("invalid replay manifest schema")
    ids = cfg["strategy_ids"]
    if (not _token(cfg["scenario_id"]) or not isinstance(ids, list)
            or not 1 <= len(ids) <= 16 or not all(_token(s) for s in ids)
            or len(set(ids)) != len(ids) or "NO_TRADE" in ids):
        raise ValueError("invalid scenario or strategy IDs")
    if cfg["input_provenance"] not in ("synthetic", "operator_declared_mt5_export"):
        raise ValueError("input provenance must be explicit")
    if not isinstance(cfg["currency"], str) or not re.fullmatch(r"[A-Z]{3}", cfg["currency"]):
        raise ValueError("currency must be a three-letter uppercase code")
    if cfg["cost_basis"] != "NET_BASELINE_PLUS_INCREMENTAL_STRESS_ONLY":
        raise ValueError("use net baseline and incremental stress costs, not total costs")
    ref = cfg["cost_evidence_ref"]
    if not isinstance(ref, str) or not ref.strip() or len(ref) > 160:
        raise ValueError("cost assumptions or evidence reference required")
    commit = cfg["source_commit"]
    if not isinstance(commit, str) or not (
            re.fullmatch(r"[a-f0-9]{40}", commit) or
            (commit == "SYNTHETIC_FIXTURE" and cfg["input_provenance"] == "synthetic")):
        raise ValueError("record the strategy source commit")
    if type(cfg["min_sample"]) is not int or not 1 <= cfg["min_sample"] <= MAX_ROWS:
        raise ValueError("invalid minimum sample")
    if type(cfg["starting_equity"]) not in (int, float):
        raise ValueError("starting equity must be numeric")
    cfg["starting_equity"] = _number(cfg["starting_equity"], "equity", 0.01, 1e12)
    start, end = _utc(cfg["window_start_utc"]), _utc(cfg["window_end_utc"])
    if start >= end:
        raise ValueError("invalid frozen time window")
    return cfg, start, end


def _rows(raw, expected):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    names = reader.fieldnames or []
    if len(names) != len(expected) or set(names) != set(expected):
        raise ValueError("unexpected CSV columns")
    for n, row in enumerate(reader, 1):
        if n > MAX_ROWS or None in row or not all(isinstance(v, str) and len(v) <= 160 for v in row.values()):
            raise ValueError("invalid or oversized CSV row")
        if not _token(row["trade_id"]) or not _token(row["strategy_id"]):
            raise ValueError("invalid trade or strategy ID")
        yield row


def load_replay_inputs(manifest_path, trades_path, costs_path):
    blobs = {name: _bytes(path) for name, path in (
        ("manifest", manifest_path), ("trades", trades_path), ("incremental_costs", costs_path)
    )}
    cfg, start, end = _config(blobs["manifest"])
    groups = {sid: [] for sid in cfg["strategy_ids"]}
    for row in _rows(blobs["trades"], TRADES):
        _number(row["net_pnl"], "net PnL", -1e12, 1e12)
        _number(row["initial_risk_cash"], "initial risk", 0.000001, 1e12)
    with tempfile.TemporaryDirectory(prefix="mgx-crisis-") as directory:
        snapshot = Path(directory) / "trades.csv"
        snapshot.write_bytes(blobs["trades"])
        trades = load_trades_csv(snapshot)
    for trade in trades:
        if trade.strategy_id not in groups or not start <= trade.exit_time_utc < end:
            raise ValueError("trade outside declared strategies or frozen window")
        groups[trade.strategy_id].append(trade)
    extra = {}
    for row in _rows(blobs["incremental_costs"], COSTS):
        key = row["strategy_id"], row["trade_id"]
        if key in extra:
            raise ValueError("duplicate incremental cost row")
        extra[key] = _number(row["extra_execution_cost"], "incremental stress cost", 0, 1e12)
    if set(extra) != {(t.strategy_id, t.trade_id) for t in trades}:
        raise ValueError("incremental costs must match every trade exactly once")

    return blobs, cfg, start, end, groups, extra


def replay(manifest_path, trades_path, costs_path):
    blobs, cfg, _, _, groups, extra = load_replay_inputs(manifest_path, trades_path, costs_path)
    summaries = []
    for sid, rows in groups.items():
        if not rows:
            summaries.append({"strategy_id": sid, "sample_size": 0, "baseline": None,
                              "stressed": None, "status": "INSUFFICIENT_SAMPLE"})
            continue
        stressed = [replace(t, net_pnl=t.net_pnl - extra[(sid, t.trade_id)]) for t in rows]
        args = {"starting_equity": cfg["starting_equity"], "min_sample": cfg["min_sample"]}
        baseline, stress = evaluate_strategy(rows, **args), evaluate_strategy(stressed, **args)
        summaries.append({"strategy_id": sid, "sample_size": len(rows), "baseline": baseline,
                          "stressed": stress, "status": stress["status"]})
    adequate = all(s["status"] != "INSUFFICIENT_SAMPLE" for s in summaries)
    all_negative = all(s["stressed"]["net_pnl"] < 0 for s in summaries) if adequate else None
    beats_no_trade = [s["strategy_id"] for s in summaries if s["stressed"] is not None
                      and s["status"] != "INSUFFICIENT_SAMPLE" and s["stressed"]["net_pnl"] > 0]
    status = "RESEARCH_REVIEW_REQUIRED" if adequate and beats_no_trade else "NO_TRADE"
    reason = ("INSUFFICIENT_SAMPLE" if not adequate else "NO_POSITIVE_STRESSED_PNL"
              if not beats_no_trade else "POSITIVE_PNL_NOT_VALIDATION_OR_AUTHORIZATION")
    return {
        "schema": "mgx-v4-crisis-cost-replay-v1", "scenario": cfg,
        "input_sha256": {name: hashlib.sha256(raw).hexdigest() for name, raw in blobs.items()},
        "provenance_verified": False, "strategies": summaries,
        "no_trade_baseline": {"trade_count": 0, "net_pnl": 0, "max_realized_drawdown": 0},
        "all_strategies_stressed_net_negative": all_negative,
        "positive_stressed_pnl_candidates": beats_no_trade, "diagnostic_status": status,
        "reason": reason, "execution_allowed": False, "promotion_allowed": False,
        "limitations": [
            "Reprices already-closed trades; does not replay orders or change entry and exit decisions.",
            "Costs are supplied assumptions; export provenance and market crisis are not independently verified.",
            "Drawdown is realized only; there is no equity-path, fill-quality or out-of-sample validation.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--trades", type=Path, required=True)
    parser.add_argument("--costs", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = replay(args.manifest, args.trades, args.costs)
        print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
        return 0
    except (ValueError, TypeError, OSError, csv.Error, UnicodeError) as exc:
        print(f"Replay rejected: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
