import unittest
from dataclasses import replace

from mgx.economic_calendar import import_economic_calendar_csv
from mgx.economic_forecast import ForecastSnapshot
from mgx.economic_event_gate import evaluate_economic_event_gate, is_economic_event_gate_clear

NOW = "2026-12-08T12:00:00Z"


def calendar(release="2026-12-08T12:30:00Z", impact="HIGH", status="SCHEDULED"):
    csv = (
        "event_id,source_id,source_name,source_url,country,currency,event_name,impact,release_at_utc,status,observed_at_utc,forecast,unit,revision\n"
        f"E1,S1,Publisher,https://example.com,US,USD,CPI,{impact},{release},{status},2026-12-08T11:00:00Z,2.5,percent,\n"
    )
    return import_economic_calendar_csv(csv, imported_at_utc=NOW)


def forecast(**changes):
    values = dict(
        event_id="E1", series_id="US_CPI", provider_id="P1",
        forecast_kind="CONSENSUS", forecast_value="2.5", unit="percent",
        target_period="2026-11", captured_at_utc="2026-12-08T10:00:00Z",
        release_at_utc="2026-12-08T12:30:00Z",
        source_url="https://example.com/forecast",
    )
    values.update(changes)
    return ForecastSnapshot(**values)


class EconomicEventGateTests(unittest.TestCase):
    def evaluate(self, cal=None, rows=(), **kwargs):
        return evaluate_economic_event_gate(
            cal or calendar(), rows, instrument_id="EURUSD.a",
            base_currency="EUR", quote_currency="USD",
            as_of_utc=NOW, **kwargs,
        )

    def test_high_impact_event_blocks_even_with_valid_forecast(self):
        report = self.evaluate(rows=(forecast(),))
        self.assertEqual(report.disposition, "WAIT_HIGH_IMPACT_EVENT")
        self.assertFalse(is_economic_event_gate_clear(report))
        self.assertFalse(report.execution_allowed)

    def test_missing_forecast_fails_closed(self):
        report = self.evaluate()
        self.assertEqual(report.disposition, "WAIT")
        self.assertIn("high_impact_forecast_missing:E1", report.reasons)

    def test_forecast_lookahead_rejected(self):
        report = self.evaluate(rows=(forecast(captured_at_utc="2026-12-08T12:01:00Z"),))
        self.assertEqual(report.disposition, "WAIT")
        self.assertIn("forecast_lookahead_snapshot:E1", report.reasons)

    def test_release_time_mismatch_rejected(self):
        report = self.evaluate(rows=(forecast(release_at_utc="2026-12-08T13:00:00Z"),))
        self.assertIn("forecast_release_time_mismatch:E1", report.reasons)

    def test_pair_currency_mapping_is_mandatory(self):
        with self.assertRaises(ValueError):
            evaluate_economic_event_gate(
                calendar(), (), instrument_id="EURUSD", base_currency="EUR",
                quote_currency="EUR", as_of_utc=NOW,
            )

    def test_unrelated_currency_event_does_not_veto_pair(self):
        csv = (
            "event_id,source_id,source_name,source_url,country,currency,event_name,impact,release_at_utc,status,observed_at_utc\n"
            "E2,S1,Publisher,https://example.com,JP,JPY,BOJ,HIGH,2026-12-08T12:30:00Z,SCHEDULED,2026-12-08T11:00:00Z\n"
        )
        cal = import_economic_calendar_csv(csv, imported_at_utc=NOW)
        report = self.evaluate(cal=cal)
        self.assertTrue(is_economic_event_gate_clear(report))

    def test_medium_impact_is_not_silently_passed(self):
        report = self.evaluate(cal=calendar(release="2026-12-08T12:10:00Z", impact="MEDIUM"))
        self.assertEqual(report.disposition, "WAIT_MEDIUM_IMPACT_EVENT")

    def test_no_trade_invariant_is_immutable(self):
        report = self.evaluate(rows=(forecast(),))
        self.assertEqual(report.trade_signal, "NO_TRADE")
        self.assertFalse(report.execution_allowed)
        self.assertFalse(is_economic_event_gate_clear(replace(report, execution_allowed=True)))


if __name__ == "__main__":
    unittest.main()
