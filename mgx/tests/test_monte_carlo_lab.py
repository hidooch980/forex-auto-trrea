import unittest

from mgx.monte_carlo_lab import (MonteCarloError, run_monte_carlo, run_portfolio_monte_carlo)


class MonteCarloLabTests(unittest.TestCase):
    def setUp(self):
        self.returns = tuple(
            (0.006 if index % 3 else -0.009) + (index % 5) * 0.0002
            for index in range(60)
        )

    def test_seed_makes_run_reproducible(self):
        first = run_monte_carlo(self.returns, seed=41, simulations=500, horizon_periods=12)
        second = run_monte_carlo(self.returns, seed=41, simulations=500, horizon_periods=12)
        self.assertEqual(first.terminal_returns, second.terminal_returns)
        self.assertEqual(first.max_drawdowns, second.max_drawdowns)
        self.assertFalse(first.execution_allowed)
        self.assertFalse(first.is_trade_signal)

    def test_cost_cannot_improve_distribution(self):
        free = run_monte_carlo(self.returns, seed=7, simulations=500, per_period_cost=0)
        charged = run_monte_carlo(self.returns, seed=7, simulations=500, per_period_cost=0.001)
        self.assertLessEqual(charged.terminal_return_mean, free.terminal_return_mean)
        self.assertLessEqual(charged.terminal_return_var, free.terminal_return_var)

    def test_tail_and_drawdown_metrics_are_bounded(self):
        report = run_monte_carlo(self.returns, seed=3, simulations=300, horizon_periods=10)
        self.assertLessEqual(report.terminal_return_cvar, report.terminal_return_var)
        self.assertGreaterEqual(report.probability_of_loss, 0)
        self.assertLessEqual(report.probability_of_loss, 1)
        self.assertGreaterEqual(report.probability_of_drawdown_breach, 0)
        self.assertLessEqual(report.max_drawdown_p95, 1)

    def test_synchronized_portfolio_bootstrap_preserves_correlation(self):
        base = tuple((index - 20) / 1000 for index in range(60))
        returns = {"EURUSD": base, "GBPUSD": tuple(value * 1.5 for value in base)}
        report = run_portfolio_monte_carlo(
            returns, weights={"EURUSD": 0.5, "GBPUSD": 0.5},
            per_instrument_costs={"EURUSD": 0.0001, "GBPUSD": 0.0002},
            seed=19, simulations=300, horizon_periods=10,
        )
        self.assertAlmostEqual(report.correlation_matrix[0][1], 1.0)
        self.assertEqual(report.instruments, ("EURUSD", "GBPUSD"))
        self.assertFalse(report.execution_allowed)
        self.assertFalse(report.is_trade_signal)

    def test_portfolio_manifest_must_be_complete(self):
        with self.assertRaises(MonteCarloError):
            run_portfolio_monte_carlo(
                {"EURUSD": self.returns, "GBPUSD": self.returns},
                weights={"EURUSD": 1.0}, per_instrument_costs={"EURUSD": 0.0, "GBPUSD": 0.0},
                seed=1,
            )

    def test_invalid_inputs_fail_closed(self):
        with self.assertRaises(MonteCarloError):
            run_monte_carlo(self.returns[:20], seed=1)
        with self.assertRaises(MonteCarloError):
            run_monte_carlo(self.returns, seed=-1)
        with self.assertRaises(MonteCarloError):
            run_monte_carlo(self.returns, seed=1, simulations=True)
        with self.assertRaises(MonteCarloError):
            run_monte_carlo(self.returns, seed=1, per_period_cost=float("nan"))
        with self.assertRaises(MonteCarloError):
            run_monte_carlo([0.0] * 30, seed=1)

if __name__ == "__main__":
    unittest.main()
