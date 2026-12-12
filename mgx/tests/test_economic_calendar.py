from __future__ import annotations

import unittest

from mgx.economic_calendar import (
    EconomicCalendarError,
    evaluate_event_risk,
    import_economic_calendar_csv,
    validate_calendar_source_registry,
)

IMPORTED = "2026-12-08T10:00:00Z"
CSV = """event_id,source_id,source_name,source_url,country,currency,event_name,impact,release_at_utc,status,observed_at_utc,previous,forecast,actual,unit,revision
us-cpi,FED_TEST,Test Publisher,https://example.org/calendar,US,USD,Consumer Price Index,HIGH,2026-12-08T11:00:00Z,SCHEDULED,2026-12-08T09:55:00Z,2.7,2.8,,percent,
ecb-rate,ECB_TEST,Test Publisher,https://example.org/ecb,EU,EUR,ECB Rate Decision,CRITICAL,2026-12-08T15:00:00Z,SCHEDULED,2026-12-08T09:55:00Z,2.0,2.0,,percent,
gbp-pmi,UK_TEST,Test Publisher,https://example.org/uk,GB,GBP,PMI,MEDIUM,2026-12-08T10:20:00Z,SCHEDULED,2026-12-08T09:55:00Z,51,50.5,,index,
old-cancelled,UK_TEST,Test Publisher,https://example.org/uk,GB,GBP,Cancelled Event,HIGH,2026-12-08T10:05:00Z,CANCELLED,2026-12-08T09:55:00Z,,,,,
"""


class EconomicCalendarTests(unittest.TestCase):
    def setUp(self):
        self.calendar = import_economic_calendar_csv(CSV, imported_at_utc=IMPORTED)

    def test_import_normalizes_utc_and_preserves_values_and_hash(self):
        self.assertEqual(self.calendar.event_count, 4)
        self.assertEqual(len(self.calendar.raw_sha256), 64)
        cpi = self.calendar.events[0]
        self.assertEqual(cpi.currencies, ("USD",))
        self.assertEqual(cpi.forecast, "2.8")
        self.assertIsNone(cpi.actual)
        self.assertEqual(self.calendar.provenance_status, "UNVERIFIED_IMPORT")
        self.assertEqual(self.calendar.trade_signal, "NO_TRADE")
        self.assertFalse(self.calendar.execution_allowed)

    def test_actual_forecast_surprise_is_exact_and_directional(self):
        released = CSV.replace(
            "2026-12-08T11:00:00Z,SCHEDULED,2026-12-08T09:55:00Z,2.7,2.8,,percent,",
            "2026-12-08T11:00:00Z,RELEASED,2026-12-08T11:01:00Z,2.7,2.8,3.0,percent,",
        )
        calendar = import_economic_calendar_csv(
            released, imported_at_utc="2026-12-08T11:02:00Z",
        )
        self.assertEqual(calendar.events[0].surprise, "0.2")
        self.assertEqual(calendar.events[0].surprise_direction, "ABOVE_FORECAST")
        self.assertEqual(self.calendar.events[0].surprise_direction, "UNAVAILABLE")

    def test_high_impact_pre_release_window_vetoes_research(self):
        report = evaluate_event_risk(
            self.calendar, as_of_utc="2026-12-08T10:30:00Z", currencies=("USD",),
        )
        self.assertEqual(report.disposition, "WAIT_HIGH_IMPACT_EVENT")
        self.assertTrue(report.high_impact_active)
        self.assertEqual([x.event_id for x in report.event_risks], ["us-cpi"])
        self.assertFalse(report.execution_allowed)

    def test_high_impact_post_release_window_is_inclusive(self):
        report = evaluate_event_risk(
            self.calendar, as_of_utc="2026-12-08T11:30:00Z", currencies=("USD",),
        )
        self.assertEqual(report.disposition, "WAIT_HIGH_IMPACT_EVENT")
        self.assertEqual(report.event_risks[0].minutes_to_release, -30.0)

    def test_medium_impact_window_is_caution_not_high_veto(self):
        report = evaluate_event_risk(
            self.calendar, as_of_utc="2026-12-08T10:10:00Z", currencies=("GBP",),
        )
        self.assertEqual(report.disposition, "CAUTION_MEDIUM_IMPACT_EVENT")
        self.assertFalse(report.high_impact_active)
        self.assertEqual(report.event_risks[0].event_id, "gbp-pmi")

    def test_currency_filter_and_cancelled_event(self):
        report = evaluate_event_risk(
            self.calendar, as_of_utc="2026-12-08T10:04:00Z", currencies=("GBP",),
        )
        self.assertEqual(report.disposition, "NO_ACTIVE_EVENT_WINDOW")
        self.assertEqual(report.event_risks, ())

    def test_stale_calendar_import_fails_closed(self):
        report = evaluate_event_risk(
            self.calendar, as_of_utc="2026-12-12T10:00:00Z",
            max_calendar_age_hours=72,
        )
        self.assertEqual(report.disposition, "WAIT_CALENDAR_STALE")
        self.assertTrue(report.high_impact_active)

    def test_recent_import_with_stale_event_observation_fails_closed(self):
        stale_observation = CSV.replace(
            "2026-12-08T09:55:00Z,2.7",
            "2026-12-01T09:55:00Z,2.7",
            1,
        )
        calendar = import_economic_calendar_csv(
            stale_observation, imported_at_utc=IMPORTED,
        )
        report = evaluate_event_risk(
            calendar, as_of_utc="2026-12-08T10:30:00Z", currencies=("USD",),
        )
        self.assertEqual(report.disposition, "WAIT_EVENT_STATUS_STALE")
        self.assertEqual(report.event_risks[0].reasons, ("event_observation_is_stale",))

    def test_past_scheduled_event_is_stale_not_silently_ignored(self):
        report = evaluate_event_risk(
            self.calendar, as_of_utc="2026-12-08T12:00:00Z", currencies=("USD",),
        )
        self.assertEqual(report.disposition, "WAIT_EVENT_STATUS_STALE")
        self.assertEqual(report.event_risks[0].disposition, "WAIT_EVENT_STATUS_STALE")

    def test_invalid_source_and_country_rejected(self):
        bad = CSV.replace("https://example.org/calendar", "http://example.org/calendar")
        with self.assertRaisesRegex(EconomicCalendarError, "source_url_must_be_https"):
            import_economic_calendar_csv(bad, imported_at_utc=IMPORTED)
        bad = CSV.replace(",US,USD,", ",USA,USD,")
        with self.assertRaisesRegex(EconomicCalendarError, "country_must_be_iso2"):
            import_economic_calendar_csv(bad, imported_at_utc=IMPORTED)

    def test_invalid_timezone_and_numeric_values_rejected(self):
        bad = CSV.replace("2026-12-08T11:00:00Z", "2026-12-08T11:00:00")
        with self.assertRaisesRegex(EconomicCalendarError, "must_be_timezone_aware"):
            import_economic_calendar_csv(bad, imported_at_utc=IMPORTED)
        bad = CSV.replace(",2.8,,percent,", ",NaN,,percent,")
        with self.assertRaisesRegex(EconomicCalendarError, "must_be_finite"):
            import_economic_calendar_csv(bad, imported_at_utc=IMPORTED)

    def test_duplicate_ids_and_actual_before_release_rejected(self):
        duplicate = CSV + CSV.splitlines()[1] + "\n"
        with self.assertRaisesRegex(EconomicCalendarError, "duplicate_event_id"):
            import_economic_calendar_csv(duplicate, imported_at_utc=IMPORTED)
        bad = CSV.replace(",SCHEDULED,2026-12-08T09:55:00Z,2.7,2.8,,percent,", ",SCHEDULED,2026-12-08T09:55:00Z,2.7,2.8,2.9,percent,")
        with self.assertRaisesRegex(EconomicCalendarError, "actual_value_requires_released_status"):
            import_economic_calendar_csv(bad, imported_at_utc=IMPORTED)

    def test_released_event_cannot_be_observed_before_release_time(self):
        bad = CSV.replace(
            "2026-12-08T11:00:00Z,SCHEDULED,2026-12-08T09:55:00Z,2.7,2.8,,percent,",
            "2026-12-08T11:00:00Z,RELEASED,2026-12-08T10:30:00Z,2.7,2.8,2.9,percent,",
        )
        with self.assertRaisesRegex(
            EconomicCalendarError, "released_event_observed_before_release_time"
        ):
            import_economic_calendar_csv(bad, imported_at_utc=IMPORTED)

    def test_future_observation_and_reschedule_without_revision_rejected(self):
        bad = CSV.replace("2026-12-08T09:55:00Z,2.7", "2026-12-08T10:05:00Z,2.7", 1)
        with self.assertRaisesRegex(EconomicCalendarError, "observed_at_after_import_time"):
            import_economic_calendar_csv(bad, imported_at_utc=IMPORTED)
        bad = CSV.replace("SCHEDULED,2026-12-08T09:55:00Z,2.7", "RESCHEDULED,2026-12-08T09:55:00Z,2.7", 1)
        with self.assertRaisesRegex(EconomicCalendarError, "rescheduled_event_requires_revision"):
            import_economic_calendar_csv(bad, imported_at_utc=IMPORTED)

    def test_manual_source_registry_accepts_exact_approved_host(self):
        sources = {"FED_TEST": ("example.org",), "ECB_TEST": ("example.org",), "UK_TEST": ("example.org",)}
        accepted = validate_calendar_source_registry(self.calendar, sources)
        self.assertEqual(accepted, ("ECB_TEST", "FED_TEST", "UK_TEST"))
        self.assertEqual(self.calendar.provenance_status, "UNVERIFIED_IMPORT")

    def test_manual_source_registry_rejects_unapproved_id_or_host(self):
        with self.assertRaisesRegex(EconomicCalendarError, "calendar_source_registry_mismatch"):
            validate_calendar_source_registry(self.calendar, {"FED_TEST": ("example.org",)})
        with self.assertRaisesRegex(EconomicCalendarError, "calendar_source_registry_mismatch"):
            validate_calendar_source_registry(self.calendar, {"FED_TEST": ("evil.example",), "ECB_TEST": ("example.org",), "UK_TEST": ("example.org",)})

    def test_invalid_window_and_naive_as_of_rejected(self):
        with self.assertRaisesRegex(EconomicCalendarError, "risk_windows_must_be_integer"):
            evaluate_event_risk(self.calendar, as_of_utc="2026-12-08T10:00:00Z", high_impact_minutes_before=-1)
        with self.assertRaisesRegex(EconomicCalendarError, "must_be_timezone_aware"):
            evaluate_event_risk(self.calendar, as_of_utc="2026-12-08T10:00:00")


if __name__ == "__main__":
    unittest.main()
