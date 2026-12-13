import unittest

from mgx import prop_firm_sgb_rules as sgb


class SgbRuleNumbers(unittest.TestCase):
    def test_hard_limits(self):
        self.assertEqual(sgb.DAILY_DRAWDOWN_PCT, 5.0)
        self.assertEqual(sgb.MAX_DRAWDOWN_PCT, 12.0)
        self.assertEqual(sgb.OPEN_RISK_PCT_STANDARD, 3.0)
        self.assertEqual(sgb.OPEN_RISK_PCT_LARGE, 2.0)
        self.assertEqual(sgb.TICK_SCALP_MAX_SECONDS, 30)
        self.assertEqual(sgb.TICK_SCALP_MAX_SHARE_OF_TARGET_PCT, 20.0)
        self.assertEqual(sgb.INACTIVITY_MAX_DAYS, 30)
        self.assertEqual(sgb.MAX_ACTIVE_ACCOUNTS, 2)
        self.assertEqual(sgb.MAX_ACTIVE_ALLOCATION_USD, 250_000)
        self.assertEqual(sgb.ACCOUNT_SIZES, (1000, 2500, 5000, 10000, 25000, 50000, 100000, 200000))

    def test_plans(self):
        a, b = sgb.PLANS["plan_a"], sgb.PLANS["plan_b"]
        self.assertEqual(a["profit_targets_pct"], {"phase_1": 8.0, "phase_2": 4.0})
        self.assertEqual(a["phase_deadline_days"], {"phase_1": 30, "phase_2": 60})
        self.assertEqual(a["minimum_trading_days"], 5)
        self.assertEqual(a["phase_1_extension_days"], 10)
        self.assertEqual(b["profit_targets_pct"], {"phase_1": 10.0, "phase_2": 5.0})
        self.assertEqual(b["phase_deadline_days"], {})
        self.assertEqual(b["minimum_trading_days"], 3)
        self.assertEqual(sgb.PLAN_SIZES_ON_SALE["plan_a"], (1000, 2500, 5000, 10000))

    def test_permissions(self):
        self.assertFalse(sgb.AUTOMATED_TRADING_EA_ALLOWED)
        self.assertFalse(sgb.ea_mode_allowed("automated_trading"))
        self.assertTrue(sgb.ea_mode_allowed("money_management"))
        self.assertFalse(sgb.VPS_ALLOWED)

    def test_open_risk_by_size(self):
        for size in (1000, 2500, 5000, 10000, 25000, 50000):
            self.assertEqual(sgb.open_risk_limit_pct(size), 3.0)
        for size in (100000, 200000):
            self.assertEqual(sgb.open_risk_limit_pct(size), 2.0)
        self.assertEqual(sgb.open_risk_limit_pct(50000, abuse_penalty=True), 1.0)
        self.assertEqual(sgb.open_risk_limit_pct(10000, abuse_penalty=True), 3.0)
        with self.assertRaises(ValueError):
            sgb.open_risk_limit_pct(15000)

    def test_worked_examples(self):
        self.assertEqual(sgb.open_risk_floor(10_000, 10_000), 9_700.0)
        self.assertEqual(sgb.daily_floor(10_000), 9_500.0)
        self.assertEqual(sgb.total_floor(10_000), 8_800.0)
        self.assertEqual(sgb.total_floor(50_000), 44_000.0)
        self.assertEqual(sgb.daily_floor(50_000), 47_500.0)
        self.assertEqual(sgb.open_risk_floor(100_000, 100_000), 98_000.0)
        self.assertEqual(sgb.profit_target_amount("plan_a", "phase_1", 50_000), 4_000.0)
        self.assertEqual(sgb.profit_target_amount("plan_b", "phase_1", 50_000), 5_000.0)
        self.assertEqual(sgb.tick_scalp_profit_cap("plan_a", "phase_1", 10_000), 160.0)
        self.assertEqual(sgb.tick_scalp_profit_cap("plan_b", "phase_1", 10_000), 200.0)
        self.assertEqual(sgb.tick_scalp_profit_cap("plan_b", "sgb_funded", 10_000, final_profit=800), 160.0)

    def test_12k_to_11k_daily_violation(self):
        result = sgb.evaluate_account("plan_b", "sgb_funded", {
            "initial_balance": 10_000, "balance": 11_000, "equity": 11_000,
            "day_start_balance": 12_000,
        })
        self.assertEqual(result["daily_floor"], 11_400.0)
        self.assertIn("DAILY_DRAWDOWN", result["violations"])
        self.assertFalse(result["can_open_new_trade"])

    def test_touch_counts_even_after_recovery(self):
        result = sgb.evaluate_account("plan_b", "phase_1", {
            "initial_balance": 10_000, "balance": 10_100, "equity": 10_100,
            "day_start_balance": 10_000, "lowest_equity_today": 9_499,
        })
        self.assertIn("DAILY_DRAWDOWN", result["violations"])

    def test_day_start_uses_balance_not_equity(self):
        result = sgb.evaluate_account("plan_b", "phase_1", {
            "initial_balance": 10_000, "balance": 10_000, "equity": 10_300,
            "day_start_balance": 10_000,
        })
        self.assertEqual(result["daily_floor"], 9_500.0)

    def test_total_floor_static_and_open_risk_flag(self):
        result = sgb.evaluate_account("plan_a", "phase_1", {
            "initial_balance": 10_000, "balance": 10_000, "equity": 9_650,
            "day_start_balance": 10_000,
        })
        self.assertEqual(result["total_floor"], 8_800.0)
        self.assertEqual(result["open_risk_floor"], 9_700.0)
        self.assertIn("OPEN_RISK_LIMIT_EXCEEDED", result["review_flags"])
        self.assertFalse(result["breached"])
        self.assertFalse(result["can_open_new_trade"])

    def test_target_reached_stops_trading(self):
        result = sgb.evaluate_account("plan_a", "phase_1", {
            "initial_balance": 10_000, "balance": 10_800, "equity": 10_800,
            "day_start_balance": 10_700,
        })
        self.assertTrue(result["target_reached_stop_trading"])
        self.assertFalse(result["can_open_new_trade"])

    def test_plan_a_deadline(self):
        result = sgb.evaluate_account("plan_a", "phase_2", {
            "initial_balance": 5_000, "balance": 5_000, "equity": 5_000,
            "day_start_balance": 5_000, "days_since_first_trade": 61,
        })
        self.assertTrue(result["deadline_expired"])
        result_b = sgb.evaluate_account("plan_b", "phase_2", {
            "initial_balance": 5_000, "balance": 5_000, "equity": 5_000,
            "day_start_balance": 5_000, "days_since_first_trade": 400,
        })
        self.assertFalse(result_b["deadline_expired"])

    def test_tick_scalp(self):
        self.assertTrue(sgb.is_tick_scalp(29.9, 5.0))
        self.assertFalse(sgb.is_tick_scalp(30, 5.0))
        self.assertFalse(sgb.is_tick_scalp(10, -5.0))

    def test_crypto_weekend(self):
        self.assertFalse(sgb.crypto_order_allowed(is_crypto=True, global_market_open=False))
        self.assertTrue(sgb.crypto_order_allowed(is_crypto=True, global_market_open=True))
        self.assertTrue(sgb.crypto_order_allowed(is_crypto=False, global_market_open=False))

    def test_never_activates_execution(self):
        result = sgb.evaluate_account("plan_b", "phase_1", {
            "initial_balance": 10_000, "balance": 10_000, "equity": 10_000,
            "day_start_balance": 10_000,
        })
        self.assertTrue(result["can_open_new_trade"])
        self.assertFalse(result["execution_allowed"])
        self.assertFalse(result["rules_activated"])
        self.assertFalse(result["automated_trading_ea_allowed"])

    def test_ea_buffers_stricter_than_hard_limits(self):
        self.assertLess(sgb.EA_BUFFER_DAILY_STOP_PCT, sgb.DAILY_DRAWDOWN_PCT)
        self.assertLess(sgb.EA_BUFFER_TOTAL_STOP_PCT, sgb.MAX_DRAWDOWN_PCT)
        self.assertLess(sgb.EA_BUFFER_OPEN_RISK_PCT_STANDARD, sgb.OPEN_RISK_PCT_STANDARD)
        self.assertLess(sgb.EA_BUFFER_OPEN_RISK_PCT_LARGE, sgb.OPEN_RISK_PCT_LARGE)
        self.assertEqual(sgb.ea_open_risk_buffer_pct(200_000), 1.7)

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            sgb.evaluate_account("plan_c", "phase_1", {})
        with self.assertRaises(ValueError):
            sgb.evaluate_account("plan_a", "phase_1", {
                "initial_balance": 12_345, "balance": 1, "equity": 1, "day_start_balance": 1})
        with self.assertRaises(ValueError):
            sgb.daily_floor(float("nan"))

    def test_sources_are_official(self):
        for url in sgb.OFFICIAL_SOURCES.values():
            self.assertTrue(url.startswith("https://sarmayegozarebartar.com/"))


if __name__ == "__main__":
    unittest.main()
