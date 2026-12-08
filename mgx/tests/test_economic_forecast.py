from decimal import Decimal
import unittest

from mgx.economic_forecast import (
    EconomicForecastError,
    ForecastSnapshot,
    score_forecasts,
    standardized_surprise,
    summarize_consensus,
    validate_forecast_snapshot,
)

def snapshot(provider, value, *, actual=None, captured="2026-12-08T09:00:00Z",
             release="2026-12-08T10:00:00Z", unit="percent", series="US_CPI",
             low=None, high=None, actual_source=None, actual_at=None):
    return ForecastSnapshot(
        event_id="US_CPI_2026_11", series_id=series, provider_id=provider,
        forecast_kind="CONSENSUS", forecast_value=Decimal(str(value)),
        unit=unit, target_period="2026-11", captured_at_utc=captured,
        release_at_utc=release, source_url="https://provider.example/forecast",
        forecast_low=Decimal(str(low)) if low is not None else None,
        forecast_high=Decimal(str(high)) if high is not None else None,
        actual_value=Decimal(str(actual)) if actual is not None else None,
        actual_source_url=actual_source, actual_published_at_utc=actual_at,
    )


class EconomicForecastTests(unittest.TestCase):
    def test_valid_pre_release_forecast_and_unreleased_surprise(self):
        item = validate_forecast_snapshot(snapshot("A", "2.8"))
        self.assertIsNone(item.surprise)
        self.assertEqual(item.surprise_direction, "UNAVAILABLE")
        self.assertTrue(item.source_metadata_present)

    def test_consensus_uses_same_series_period_unit_and_provider_median(self):
        rows = [snapshot("A", "2.7"), snapshot("B", "2.8"), snapshot("C", "3.0")]
        result = summarize_consensus(rows)
        self.assertEqual(result.median, "2.8")
        self.assertEqual(result.dispersion, "0.3")
        self.assertEqual(result.provider_count, 3)
        self.assertEqual(result.status, "LOW_SAMPLE")

    def test_consensus_rejects_mixed_units_and_duplicate_providers(self):
        with self.assertRaisesRegex(EconomicForecastError, "must_match_event_series_unit_period"):
            summarize_consensus([snapshot("A", 2.8), snapshot("B", 2.9, unit="index")])
        with self.assertRaisesRegex(EconomicForecastError, "duplicate_provider_forecast"):
            summarize_consensus([snapshot("A", 2.8), snapshot("A", 2.9)])

    def test_forecast_must_be_point_in_time_before_release(self):
        with self.assertRaisesRegex(EconomicForecastError, "before_release"):
            validate_forecast_snapshot(snapshot("A", 2.8, captured="2026-12-08T10:00:00Z"))
        with self.assertRaisesRegex(EconomicForecastError, "timezone_required"):
            validate_forecast_snapshot(snapshot("A", 2.8, captured="2026-12-08T09:00:00"))

    def test_forecast_range_is_complete_and_contains_point_estimate(self):
        with self.assertRaisesRegex(EconomicForecastError, "requires_both_bounds"):
            validate_forecast_snapshot(snapshot("A", 2.8, low=2.7))
        with self.assertRaisesRegex(EconomicForecastError, "outside_range"):
            validate_forecast_snapshot(snapshot("A", 2.8, low=2.9, high=3.0))

    def test_actual_requires_official_source_and_publication_time(self):
        with self.assertRaisesRegex(EconomicForecastError, "actual_requires_https"):
            validate_forecast_snapshot(snapshot("A", 2.8, actual=3.0, actual_source="http://bad"))
        with self.assertRaisesRegex(EconomicForecastError, "cannot_precede"):
            validate_forecast_snapshot(snapshot(
                "A", 2.8, actual=3.0, actual_source="https://stats.example/release",
                actual_at="2026-12-08T09:59:00Z",
            ))

    def test_surprise_and_forecast_accuracy_metrics(self):
        rows = [
            snapshot("A", 2.8, actual=3.0, actual_source="https://stats.example/cpi", actual_at="2026-12-08T10:00:00Z"),
            snapshot("A", 2.9, actual=3.0, actual_source="https://stats.example/cpi", actual_at="2026-12-08T10:00:00Z"),
        ]
        self.assertEqual(rows[0].surprise, Decimal("0.2"))
        self.assertEqual(rows[0].surprise_direction, "ABOVE_FORECAST")
        score = score_forecasts(rows)[0]
        self.assertEqual(score.sample_count, 2)
        self.assertAlmostEqual(score.mean_absolute_error, 0.15)
        self.assertEqual(score.status, "INSUFFICIENT_SAMPLE")

    def test_scores_never_mix_units_or_series(self):
        rows = [
            snapshot("A", 2.8, actual=3, actual_source="https://stats.example/cpi", actual_at="2026-12-08T10:00:00Z"),
            snapshot("A", 50, actual=51, unit="index", actual_source="https://stats.example/pmi", actual_at="2026-12-08T10:00:00Z", series="PMI"),
        ]
        scores = score_forecasts(rows)
        self.assertEqual(len(scores), 2)
        self.assertEqual({x.unit for x in scores}, {"percent", "index"})

    def test_standardized_surprise_requires_sufficient_nonconstant_history(self):
        self.assertIsNone(standardized_surprise("2", ["1", "2", "3"], minimum_history=5))
        self.assertIsNone(standardized_surprise("2", ["1"] * 20))
        z = standardized_surprise("20", [str(x) for x in range(20)])
        self.assertIsNotNone(z)
        self.assertGreater(z, 0)

    def test_invalid_decimal_and_actual_provenance_without_value(self):
        with self.assertRaisesRegex(EconomicForecastError, "must_be_finite"):
            validate_forecast_snapshot(snapshot("A", "NaN"))
        with self.assertRaisesRegex(EconomicForecastError, "without_actual_value"):
            validate_forecast_snapshot(snapshot("A", 2.8, actual_source="https://stats.example"))

if __name__ == "__main__":
    unittest.main()
