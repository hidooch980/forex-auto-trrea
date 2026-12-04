import unittest
from mgx.market_structure import Candle, MarketStructureError
from mgx.data_quality import diagnose_candle_quality


def make_rows(seconds, ranges=None, volumes=None):
    ranges = ranges or [2.0] * len(seconds)
    volumes = volumes or [10.0] * len(seconds)
    rows = []
    for i, (stamp, width, volume) in enumerate(zip(seconds, ranges, volumes)):
        minute = stamp // 60
        second = stamp % 60
        hour = minute // 60
        minute %= 60
        rows.append(Candle(
            f"2026-01-01T{hour:02d}:{minute:02d}:{second:02d}Z",
            100.0, 100.0 + width/2, 100.0 - width/2, 100.0, volume
        ))
    return rows


class DataQualityTests(unittest.TestCase):
    def test_regular_cadence_has_no_gap(self):
        rows = make_rows([0, 60, 120, 180, 240])
        result = diagnose_candle_quality(rows, expected_interval_seconds=60)
        self.assertEqual(result["gap_count"], 0)
        self.assertFalse(result["data_modified"])

    def test_long_gap_is_reported_with_estimate(self):
        rows = make_rows([0, 60, 180, 240, 300])
        result = diagnose_candle_quality(rows, expected_interval_seconds=60)
        self.assertEqual(result["gap_count"], 1)
        self.assertEqual(result["gaps"][0]["estimated_missing_bars"], 1)
        self.assertEqual(result["status"], "review_required")

    def test_range_outlier_is_flagged_not_removed(self):
        rows = make_rows([0, 60, 120, 180, 240], [2, 2, 2, 30, 2])
        result = diagnose_candle_quality(rows, expected_interval_seconds=60, outlier_range_multiple=5)
        self.assertEqual(result["range_outlier_count"], 1)
        self.assertEqual(result["candle_count"], 5)
        self.assertFalse(result["data_modified"])

    def test_zero_volume_is_counted(self):
        rows = make_rows([0, 60, 120, 180, 240], volumes=[0, 10, 0, 10, 10])
        result = diagnose_candle_quality(rows, expected_interval_seconds=60)
        self.assertEqual(result["zero_volume_count"], 2)
        self.assertAlmostEqual(result["zero_volume_fraction"], 0.4)

    def test_invalid_expected_interval_rejected(self):
        rows = make_rows([0, 60, 120, 180, 240])
        with self.assertRaises(MarketStructureError):
            diagnose_candle_quality(rows, expected_interval_seconds=0)

    def test_boolean_and_non_finite_parameters_are_rejected(self):
        rows = make_rows([0, 60, 120, 180, 240])
        with self.assertRaises(MarketStructureError):
            diagnose_candle_quality(rows, expected_interval_seconds=True)
        with self.assertRaises(MarketStructureError):
            diagnose_candle_quality(rows, expected_interval_seconds=60, outlier_range_multiple=float("nan"))

    def test_short_interval_is_reported(self):
        rows = make_rows([0, 60, 90, 150, 210])
        result = diagnose_candle_quality(rows, expected_interval_seconds=60)
        self.assertEqual(result["gap_count"], 1)
        self.assertEqual(result["gaps"][0]["classification"], "short_or_irregular_interval")


if __name__ == "__main__":
    unittest.main()
