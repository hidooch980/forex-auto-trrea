from __future__ import annotations

import unittest
from datetime import datetime, timezone

from mgx.market_data_quality.quality import validate_bars


class ExplicitVolumeContractTests(unittest.TestCase):
    def setUp(self):
        self.as_of = datetime.fromtimestamp(1_800_000_240, tz=timezone.utc)

    def bars(self, **overrides):
        rows = []
        for index in range(5):
            row = {
                "time": 1_800_000_000 + index * 60,
                "open": 1.1,
                "high": 1.2,
                "low": 1.0,
                "close": 1.15,
                "tick_volume": 100 + index,
            }
            row.update(overrides)
            rows.append(row)
        return rows

    def test_tick_volume_is_accepted_when_required(self):
        report = validate_bars(self.bars(), as_of=self.as_of,
                               max_age_seconds=300, expected_interval_seconds=60,
                               require_volume=True)
        self.assertTrue(report.valid)

    def test_volume_alias_is_accepted_when_required(self):
        rows = self.bars()
        for row in rows:
            row["volume"] = row.pop("tick_volume")
        report = validate_bars(rows, as_of=self.as_of, max_age_seconds=300,
                               expected_interval_seconds=60, require_volume=True)
        self.assertTrue(report.valid)

    def test_missing_volume_fails_when_required(self):
        rows = self.bars()
        for row in rows:
            row.pop("tick_volume")
        report = validate_bars(rows, as_of=self.as_of, max_age_seconds=300,
                               expected_interval_seconds=60, require_volume=True)
        self.assertFalse(report.valid)
        self.assertIn("row_0_missing_volume", report.errors)

    def test_conflicting_volume_aliases_fail_closed(self):
        rows = self.bars()
        for row in rows:
            row["volume"] = row["tick_volume"] + 1
        report = validate_bars(rows, as_of=self.as_of, max_age_seconds=300,
                               expected_interval_seconds=60, require_volume=True)
        self.assertFalse(report.valid)
        self.assertIn("row_0_volume_fields_conflict", report.errors)

    def test_non_finite_or_negative_volume_is_rejected(self):
        rows = self.bars()
        rows[2]["tick_volume"] = float("nan")
        report = validate_bars(rows, as_of=self.as_of, max_age_seconds=300,
                               expected_interval_seconds=60, require_volume=True)
        self.assertFalse(report.valid)
        self.assertGreater(report.negative_volume_rows, 0)


if __name__ == "__main__":
    unittest.main()
