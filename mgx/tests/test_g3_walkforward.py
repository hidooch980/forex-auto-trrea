import unittest
from datetime import timezone

from mgx.g3_walkforward import POLICY, server_epoch_to_utc


class G3HarnessTests(unittest.TestCase):
    def test_server_time_is_new_york_plus_seven(self):
        # 2026-12-11 23:45 server time (winter) -> 21:45 UTC
        t = server_epoch_to_utc(1797032700)
        self.assertEqual(t.tzinfo, timezone.utc)
        self.assertEqual((t.hour, t.minute), (21, 45))

    def test_policy_is_demo_strict_and_single_trial(self):
        self.assertEqual(POLICY.maximum_drawdown_pct, 5.0)
        self.assertEqual(POLICY.trials_tested, 1)
        self.assertGreaterEqual(POLICY.minimum_profit_factor, 1.2)


if __name__ == "__main__":
    unittest.main()
