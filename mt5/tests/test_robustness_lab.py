import importlib.util
import pathlib
from random import Random
import sys
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEMO = ROOT / "fixtures" / "v4-crisis-demo"
with patch.object(sys, "path", [str(ROOT), *sys.path]):
    spec = importlib.util.spec_from_file_location("robustness_lab_test_module", ROOT / "robustness_lab.py")
    lab = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lab)


def run(**overrides):
    options = dict(seed=44, simulations=500, block_days=1, min_active_days=2,
                   drawdown_limit=0.05, max_loss_probability=0.45, max_breach_probability=0.1)
    options.update(overrides)
    return lab.bootstrap(DEMO / "manifest.json", DEMO / "trades.csv", DEMO / "costs.csv", **options)


class RobustnessLabTests(unittest.TestCase):
    def test_seeded_paired_replay_is_reproducible_and_research_only(self):
        value = run()
        self.assertEqual(value, run())
        self.assertEqual(value["diagnostic_status"], "NO_TRADE")
        self.assertEqual(value["simulations"], 500)
        self.assertFalse(value["execution_allowed"])
        self.assertFalse(value["promotion_allowed"])
        self.assertFalse(value["provenance_verified"])
        self.assertEqual(value["no_trade_baseline"]["net_pnl"], 0)
        self.assertTrue(all(x["estimates"]["nonpositive_pnl_fraction"] > 0.45
                            for x in value["strategies"]))

    def test_adjacent_days_preserved_within_sampled_blocks(self):
        values = lab.block_indices(7, 3, Random(45))
        self.assertEqual(len(values), 7)
        self.assertEqual(values[:3], list(range(values[0], values[0] + 3)))
        self.assertEqual(values[3:6], list(range(values[3], values[3] + 3)))

    def test_insufficient_active_days_yields_no_probability(self):
        value = run(min_active_days=3)
        self.assertEqual(value["reason"], "INSUFFICIENT_SAMPLE")
        self.assertTrue(all(x["estimates"] is None for x in value["strategies"]))

    def test_invalid_budget_threshold_and_window_rejected(self):
        for params in ({"simulations": 10001}, {"block_days": 3},
                       {"drawdown_limit": float("nan")}, {"seed": -1}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                run(**params)

    def test_daily_drawdown_and_flat_equity(self):
        self.assertEqual(lab.path_stats([0, 0], 1000), (0, 0))
        net, dd = lab.path_stats([100, -110, 30], 1000)
        self.assertEqual(net, 20)
        self.assertAlmostEqual(dd, 0.1)
