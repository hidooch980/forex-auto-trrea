import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from strategy_arena import ClosedTrade, compare_strategies, evaluate_strategy, load_trades_csv


class StrategyArenaTests(unittest.TestCase):
    def make_trades(self, strategy, count, pnl=10.0):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        return [
            ClosedTrade(f"{strategy}-{i}", strategy, start + timedelta(days=i), pnl, 20.0)
            for i in range(count)
        ]

    def test_insufficient_sample_is_not_promoted(self):
        result = evaluate_strategy(self.make_trades("alpha", 8))
        self.assertEqual(result["status"], "INSUFFICIENT_SAMPLE")
        self.assertFalse(result["auto_promote"])
        self.assertFalse(result["live_execution_allowed"])

    def test_sufficient_sample_remains_research_only(self):
        result = evaluate_strategy(self.make_trades("alpha", 35))
        self.assertEqual(result["status"], "RESEARCH_ONLY_REVIEW_REQUIRED")
        self.assertEqual(result["sample_size"], 35)
        self.assertGreater(result["expectancy_r"], 0)
        self.assertFalse(result["auto_promote"])

    def test_drawdown_uses_chronological_realized_equity(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        trades = [
            ClosedTrade("1", "alpha", start, 100, 100),
            ClosedTrade("2", "alpha", start + timedelta(days=1), -50, 100),
        ]
        result = evaluate_strategy(trades, starting_equity=1_000, min_sample=2)
        self.assertAlmostEqual(result["max_realized_drawdown"], 50 / 1100)

    def test_comparison_groups_strategies_without_auto_promotion(self):
        rows = self.make_trades("alpha", 35) + self.make_trades("beta", 35, pnl=-5)
        results = compare_strategies(rows)
        self.assertEqual({row["strategy_id"] for row in results}, {"alpha", "beta"})
        self.assertTrue(all(not row["auto_promote"] for row in results))

    def test_invalid_risk_is_rejected(self):
        with self.assertRaises(ValueError):
            evaluate_strategy([ClosedTrade("x", "alpha", datetime.now(timezone.utc), 2, 0)])

    def test_csv_requires_timezone_and_unique_trade_ids(self):
        import tempfile
        content = (
            "trade_id,strategy_id,exit_time_utc,net_pnl,initial_risk_cash\n"
            "1,alpha,2026-01-01T00:00:00,10,20\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trades.csv"
            path.write_text(content, encoding="utf-8")
            with self.assertRaises(ValueError):
                load_trades_csv(path)


if __name__ == "__main__":
    unittest.main()
