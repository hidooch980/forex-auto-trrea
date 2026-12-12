from argparse import Namespace
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

MT5 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MT5))

from model_drift import DriftPolicy, compare_windows, window_summary
from model_tournament import evaluate


class ModelTournamentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for path in (MT5 / "fixtures" / "v4-tournament-demo").iterdir():
            shutil.copyfile(path, self.root / path.name)
        self.paths = [self.root / p for p in ("manifest.json", "trades.csv", "costs.csv", "policy.json")]

    def rows(self, name):
        with (self.root / name).open(newline="") as stream:
            reader = csv.DictReader(stream)
            return list(reader), reader.fieldnames

    def write_rows(self, name, rows, columns):
        with (self.root / name).open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)

    def revise(self, fn):
        rows, fields = self.rows("trades.csv")
        fn(rows)
        self.write_rows("trades.csv", rows, fields)
        costs, cfields = self.rows("costs.csv")
        keep = {(r["strategy_id"], r["trade_id"]) for r in rows}
        self.write_rows("costs.csv", [r for r in costs if (r["strategy_id"], r["trade_id"]) in keep], cfields)

    def report(self):
        return evaluate(*self.paths)

    def edit_policy(self, fn):
        policy = json.loads(self.paths[-1].read_text())
        fn(policy)
        self.paths[-1].write_text(json.dumps(policy))

    def test_preselected_candidate_with_veto_does_not_fall_back(self):
        result = self.report()
        self.assertEqual(result["diagnostic_status"], "NO_TRADE")
        self.assertEqual(result["candidate_for_holdout"], "stable_demo")
        self.assertEqual(result["reason"], "HOLDOUT_DID_NOT_BEAT_NO_TRADE")
        self.assertIsNone(result["review_candidate"])
        by_id = {r["strategy_id"]: r for r in result["selection_only"]}
        self.assertEqual(by_id["drifting_demo"]["selection_drift"]["status"], "DRIFT_FLAGGED")
        self.assertGreater(by_id["backup_demo"]["selection"]["net_pnl"], 0)
        self.assertNotIn("holdout", by_id["backup_demo"])
        self.assertEqual(result["input_sha256"]["tournament_plan"],
                         hashlib.sha256(self.paths[-1].read_bytes()).hexdigest())
        self.assertFalse(result["execution_allowed"])
        self.assertFalse(result["promotion_allowed"])
        self.assertFalse(result["policy_preregistration_verified"])

    def test_winner_with_positive_holdout_only_qualifies_for_review(self):
        def modify(rows):
            for r in rows:
                if r["strategy_id"] == "stable_demo" and r["exit_time_utc"] >= "2025-01-09":
                    r["net_pnl"] = "23"
        self.revise(modify)
        result = self.report()
        self.assertEqual(result["diagnostic_status"], "RESEARCH_REVIEW_REQUIRED")
        self.assertEqual(result["review_candidate"], "stable_demo")
        self.assertEqual(result["holdout"]["metrics"]["net_pnl"], 84)
        self.assertFalse(result["execution_allowed"])
        self.assertFalse(result["promotion_allowed"])

    def test_positive_holdout_can_still_be_vetoed_by_drift(self):
        def modify(rows):
            for r in rows:
                if r["strategy_id"] == "stable_demo" and r["exit_time_utc"] >= "2025-01-09":
                    r["net_pnl"] = "100" if r["exit_time_utc"].startswith("2025-01-09") else "-10"
        self.revise(modify)
        result = self.report()
        self.assertGreater(result["holdout"]["metrics"]["net_pnl"], 0)
        self.assertEqual(result["reason"], "HOLDOUT_DRIFT_VETO")
        self.assertEqual(result["diagnostic_status"], "NO_TRADE")

    def test_incomplete_candidate_blocks_comparison(self):
        self.revise(lambda rows: rows.pop(next(i for i, r in enumerate(rows)
                    if r["strategy_id"] == "backup_demo" and r["exit_time_utc"][:10] == "2025-01-05")))
        result = self.report()
        self.assertEqual(result["reason"], "INCOMPLETE_COMPARABLE_SELECTION_EVIDENCE")
        self.assertIsNone(result["holdout"])

    def test_winner_missing_holdout_does_not_fall_back(self):
        self.revise(lambda rows: rows.__setitem__(slice(None), [r for r in rows if not (
            r["strategy_id"] == "stable_demo" and r["exit_time_utc"] >= "2025-01-09")]))
        result = self.report()
        self.assertEqual(result["reason"], "HOLDOUT_INSUFFICIENT_SAMPLE")
        self.assertEqual(result["candidate_for_holdout"], "stable_demo")

    def test_equal_best_net_is_not_a_winner(self):
        def modify(rows):
            values = [20, 18, 28, 21]
            for r in rows:
                if r["strategy_id"] == "backup_demo" and "2025-01-05" <= r["exit_time_utc"] < "2025-01-09":
                    r["net_pnl"] = str(values.pop(0))
        self.revise(modify)
        result = self.report()
        self.assertEqual(result["reason"], "AMBIGUOUS_SELECTION_TIE")
        self.assertIsNone(result["candidate_for_holdout"])

    def test_final_window_changes_cannot_rerank_candidates(self):
        original = self.report()
        def modify(rows):
            for r in rows:
                if r["strategy_id"] == "backup_demo" and r["exit_time_utc"] >= "2025-01-09":
                    r["net_pnl"] = "99999"
        self.revise(modify)
        revised = self.report()
        self.assertEqual(original["selection_only"], revised["selection_only"])
        self.assertEqual(original["holdout"], revised["holdout"])
        self.assertEqual(original["reason"], revised["reason"])
        self.assertNotEqual(original["input_sha256"]["trades"], revised["input_sha256"]["trades"])

    def test_invalid_cutoff_missing_version_and_minimum_bypass_rejected(self):
        original = self.paths[-1].read_bytes()
        for bad in (
            lambda p: p.update(reference_end_utc=p["selection_end_utc"]),
            lambda p: p["candidate_version_sha256"].pop("backup_demo"),
            lambda p: p["policy"].update(min_trades=2),
            lambda p: p["policy"].update(max_realized_drawdown=True),
        ):
            self.paths[-1].write_bytes(original)
            self.edit_policy(bad)
            with self.assertRaises(ValueError):
                self.report()

    def test_cli_is_reproducible_reports_no_trade_and_rejects_bad_json(self):
        argv = [sys.executable, str(MT5 / "model_tournament.py")]
        for flag, path in zip(("manifest", "trades", "costs", "policy"), self.paths):
            argv.extend(["--" + flag, str(path)])
        first = subprocess.check_output(argv)
        self.assertEqual(first, subprocess.check_output(argv))
        self.assertEqual(json.loads(first)["reason"], "HOLDOUT_DID_NOT_BEAT_NO_TRADE")
        self.paths[-1].write_text('{"schema":1,"schema":1}')
        failed = subprocess.run(argv, capture_output=True)
        self.assertEqual(failed.returncode, 2)
        self.assertEqual(failed.stdout, b"")


class DriftTests(unittest.TestCase):
    def test_simultaneous_closes_do_not_invent_transient_drawdown(self):
        policy = DriftPolicy(2, 2, 0.125, 0.25, 0.125)
        def row(i,pnl,day):
            return Namespace(trade_id=str(i),strategy_id="sample",net_pnl=pnl,initial_risk_cash=100,
                             exit_time_utc=datetime(2025,1,day,tzinfo=timezone.utc))
        rows = [row(1,-100,1),row(2,100,1),row(3,10,2)]
        costs = {(t.strategy_id,t.trade_id):0 for t in rows}
        a = window_summary(rows,costs,1000,policy)
        b = window_summary(reversed(rows),costs,1000,policy)
        self.assertEqual(a,b)
        self.assertEqual(a["max_closed_realized_drawdown"],0)

    def test_minimum_independent_activity_required(self):
        policy = DriftPolicy(2, 2, 0.125, 0.25, 0.125)
        at = datetime(2025,1,1,tzinfo=timezone.utc)
        rows = [Namespace(trade_id=str(i),strategy_id="s",net_pnl=4,initial_risk_cash=20,
                          exit_time_utc=at) for i in range(5)]
        stats = window_summary(rows,{("s",str(i)):0 for i in range(5)},1000,policy)
        self.assertFalse(stats["adequate"])
        self.assertIsNone(stats["mean_r"])
        self.assertEqual(compare_windows(stats,stats,policy)["status"],"INSUFFICIENT_SAMPLE")

    def test_guard_flags_threshold_equalities(self):
        policy = DriftPolicy(2, 2, 0.125, 0.25, 0.125)
        ref = dict(adequate=True, mean_r=0.25, nonpositive_trade_fraction=0.25)
        seen = dict(adequate=True, mean_r=0.125, nonpositive_trade_fraction=0.5,
                    max_closed_realized_drawdown=0.125)
        result = compare_windows(ref,seen,policy)
        self.assertEqual(result["status"],"DRIFT_FLAGGED")
        self.assertEqual(len(result["reasons"]),3)
