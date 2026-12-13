from __future__ import annotations

from types import SimpleNamespace
import unittest

from mgx.account_survival import (
    AccountGuardError, DAILY_DD_THROTTLE_BLOCK_AT, DAILY_DD_THROTTLE_REDUCE_AT,
    EA_PROFILE_LIMITS, PositionSizeRequest, calculate_position_size,
    daily_drawdown_throttle, dynamic_risk_multiplier, spread_risk_multiplier,
)


def guard():
    return SimpleNamespace(compliance_status="OK", blockers=(), daily_loss_remaining=None,
                           maximum_drawdown_remaining=None, open_risk=0.0,
                           available_margin=100000.0)


def size(**throttle):
    return calculate_position_size(
        None, SimpleNamespace(equity=10000.0), guard(),
        PositionSizeRequest(100.0, 0.01, 10000.0, 0.0, 100.0),
        account_risk_cap_pct=1.0, portfolio_remaining_risk=1000.0, **throttle,
    )


class DynamicThrottleTests(unittest.TestCase):
    def test_daily_drawdown_throttle_bands(self):
        self.assertEqual((DAILY_DD_THROTTLE_REDUCE_AT, DAILY_DD_THROTTLE_BLOCK_AT), (0.5, 0.8))
        for used, expected in ((0.0, 1.0), (0.49, 1.0), (0.5, 0.5), (0.79, 0.5), (0.8, 0.0), (2.0, 0.0), (-1.0, 1.0)):
            with self.subTest(used=used):
                self.assertEqual(daily_drawdown_throttle(used, 1.0), expected)
        for bad in (0.0, -1.0, float("nan"), float("inf")):
            self.assertEqual(daily_drawdown_throttle(0.1, bad), 0.0)

    def test_spread_risk_multiplier_is_linear_between_half_and_full_max_spread(self):
        for spread, expected in ((0, 1.0), (15, 1.0), (22.5, 0.75), (30, 0.5), (30.1, 0.0)):
            with self.subTest(spread=spread):
                self.assertAlmostEqual(spread_risk_multiplier(spread, 30), expected)
        self.assertEqual(spread_risk_multiplier(-1, 30), 0.0)
        self.assertEqual(spread_risk_multiplier(5, 0), 0.0)
        self.assertAlmostEqual(dynamic_risk_multiplier(daily_loss_used=0.6, daily_loss_limit=1.0,
                                                       spread_points=22.5, max_spread_points=30), 0.375)

    def test_position_size_applies_the_same_throttles(self):
        self.assertEqual(size(), 1.0)
        self.assertEqual(size(daily_loss_used=0.6, daily_loss_limit=1.0), 0.5)
        self.assertEqual(size(daily_loss_used=0.8, daily_loss_limit=1.0), 0.0)
        self.assertEqual(size(spread_points=30, max_spread_points=30), 0.5)
        self.assertEqual(size(daily_loss_used=0.6, daily_loss_limit=1.0,
                              spread_points=30, max_spread_points=30), 0.25)
        with self.assertRaises(AccountGuardError):
            size(daily_loss_used=0.1)
        with self.assertRaises(AccountGuardError):
            size(spread_points=10)

    def test_profile_table_covers_four_profiles_and_only_demo_is_eligible(self):
        self.assertEqual(set(EA_PROFILE_LIMITS), {"DEMO", "PERSONAL_REAL", "PROP_CHALLENGE", "PROP_FUNDED"})
        self.assertEqual({k for k, v in EA_PROFILE_LIMITS.items() if v["eligible"]}, {"DEMO"})


if __name__ == "__main__":
    unittest.main()
