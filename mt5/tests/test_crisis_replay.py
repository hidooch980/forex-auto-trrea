import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "fixtures" / "v4-crisis-demo"
with patch.object(sys, "path", [str(ROOT), *sys.path]):
    spec = importlib.util.spec_from_file_location("crisis_replay_test_module", ROOT / "crisis_replay.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)


class CrisisReplayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ("manifest.json", "trades.csv", "costs.csv"):
            (self.root / name).write_bytes((DEMO / name).read_bytes())

    def run_replay(self):
        return mod.replay(self.root / "manifest.json", self.root / "trades.csv", self.root / "costs.csv")

    def change_file(self, name, old, new):
        path = self.root / name
        before = path.read_text()
        self.assertIn(old, before)
        path.write_text(before.replace(old, new, 1))

    def test_repeatable_no_trade_demo_and_explicit_research_only(self):
        result = self.run_replay()
        self.assertEqual(result, self.run_replay())
        self.assertTrue(result["all_strategies_stressed_net_negative"])
        self.assertEqual(result["diagnostic_status"], "NO_TRADE")
        self.assertEqual(result["no_trade_baseline"]["net_pnl"], 0)
        self.assertEqual([x["stressed"]["net_pnl"] for x in result["strategies"]], [-10,-7,-50])
        self.assertEqual(result["scenario"]["input_provenance"], "synthetic")
        self.assertFalse(result["provenance_verified"])
        self.assertFalse(result["execution_allowed"])
        self.assertFalse(result["promotion_allowed"])
        self.assertEqual(len(result["input_sha256"]), 3)

    def test_positive_stressed_pnl_only_requests_review(self):
        self.change_file("costs.csv", "T1,trend_fixture,25", "T1,trend_fixture,10")
        result = self.run_replay()
        self.assertFalse(result["all_strategies_stressed_net_negative"])
        self.assertEqual(result["diagnostic_status"], "RESEARCH_REVIEW_REQUIRED")
        self.assertEqual(result["positive_stressed_pnl_candidates"], ["trend_fixture"])
        self.assertFalse(result["promotion_allowed"])

    def test_insufficient_sample_does_not_make_crisis_claim(self):
        self.change_file("manifest.json", '"min_sample": 2', '"min_sample": 3')
        result = self.run_replay()
        self.assertIsNone(result["all_strategies_stressed_net_negative"])
        self.assertEqual(result["reason"], "INSUFFICIENT_SAMPLE")

    def test_missing_extra_or_duplicate_cost_fails_closed(self):
        original = (self.root / "costs.csv").read_text()
        for bad in (original.replace("B2,breakout_fixture,20\n", ""),
                    original + "EXTRA,breakout_fixture,20\n",
                    original + "B2,breakout_fixture,20\n"):
            with self.subTest(bad=bad):
                (self.root / "costs.csv").write_text(bad)
                with self.assertRaisesRegex(ValueError, "match every trade|duplicate"):
                    self.run_replay()

    def test_frozen_window_and_incremental_cost_basis_enforced(self):
        self.change_file("trades.csv", "2026-01-05T13:00:00Z", "2026-01-07T13:00:00Z")
        with self.assertRaisesRegex(ValueError, "frozen window"):
            self.run_replay()
        self.change_file("manifest.json", "NET_BASELINE_PLUS_INCREMENTAL_STRESS_ONLY", "TOTAL_COST")
        with self.assertRaisesRegex(ValueError, "incremental stress"):
            self.run_replay()

    def test_non_numeric_or_negative_shock_cost_fails_closed(self):
        original = (self.root / "costs.csv").read_text()
        for bad in ("NaN", "-3", "Infinity"):
            with self.subTest(value=bad):
                (self.root / "costs.csv").write_text(original.replace("trend_fixture,25", f"trend_fixture,{bad}"))
                with self.assertRaisesRegex(ValueError, "invalid incremental"):
                    self.run_replay()

    def test_missing_strategy_gives_an_explicit_low_sample(self):
        path = self.root / "manifest.json"
        value = json.loads(path.read_text())
        value["strategy_ids"].append("no_rows_fixture")
        path.write_text(json.dumps(value))
        result = self.run_replay()
        self.assertEqual(result["strategies"][-1]["sample_size"], 0)
        self.assertIsNone(result["all_strategies_stressed_net_negative"])
