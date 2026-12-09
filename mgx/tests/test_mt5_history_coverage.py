import unittest

from mgx.mt5_history_coverage import (
    HistoryCoverageError, summarize_history_coverage,
)


class MT5HistoryCoverageTests(unittest.TestCase):
    def test_rows_inside_declared_utc_period(self):
        result = summarize_history_coverage(
            ["1796803200", "1796846400"],
            "2026-12-09T00:00:00Z", "2026-12-10T00:00:00Z",
        )
        self.assertEqual(result["status"], "OBSERVED_ROWS_WITHIN_DECLARED_PERIOD")
        self.assertEqual(result["observed_within_period"], 2)
        self.assertEqual(result["completeness"], "NOT_VERIFIED")

    def test_outside_row_is_explicit(self):
        result = summarize_history_coverage(
            ["1796716800", "1796803200"],
            "2026-12-09T00:00:00Z", "2026-12-10T00:00:00Z",
        )
        self.assertEqual(result["status"], "OBSERVED_DEALS_OUTSIDE_DECLARED_PERIOD")
        self.assertEqual(result["observed_outside_period"], 1)

    def test_empty_export_is_not_claimed_complete(self):
        result = summarize_history_coverage(
            [], "2026-12-09T00:00:00Z", "2026-12-10T00:00:00Z"
        )
        self.assertEqual(result["status"], "NO_OBSERVED_DEALS")
        self.assertEqual(result["completeness"], "NOT_VERIFIED")

    def test_timezone_is_required(self):
        with self.assertRaisesRegex(HistoryCoverageError, "must_include_timezone"):
            summarize_history_coverage(["1796803200"], "2026-12-09T00:00:00", "2026-12-10T00:00:00Z")

    def test_period_must_be_ordered(self):
        with self.assertRaisesRegex(HistoryCoverageError, "must_be_after"):
            summarize_history_coverage(["1796803200"], "2026-12-10T00:00:00Z", "2026-12-09T00:00:00Z")

    def test_invalid_deal_timestamp_rejected(self):
        with self.assertRaisesRegex(HistoryCoverageError, "epoch_seconds"):
            summarize_history_coverage(["not-a-time"], "2026-12-09T00:00:00Z", "2026-12-10T00:00:00Z")


if __name__ == "__main__":
    unittest.main()
