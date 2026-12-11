import unittest

from mgx.fundamental_capability_adapters import (
    EconomicCalendarResearchContext, FundamentalResearchContext,
    build_fundamental_capabilities,
)
from mgx.economic_calendar import import_economic_calendar_csv
from mgx.orchestrator import CanonicalState, MGXCore, ResearchRequest
from mgx.think_tank import DossierStatus, Stance

ASOF = "2026-12-10T12:00:00Z"
CALENDAR_CSV = """event_id,source_id,source_name,source_url,country,currency,event_name,impact,release_at_utc,status,observed_at_utc,previous,forecast,actual,unit,revision
TEST-CPI,TEST_SOURCE,Test Publisher,https://example.org/calendar,US,USD,Test CPI,HIGH,2026-12-10T12:30:00Z,SCHEDULED,2026-12-10T11:58:00Z,2.7,2.8,,percent,
"""


def calendar_context():
    calendar = import_economic_calendar_csv(
        CALENDAR_CSV, imported_at_utc="2026-12-10T11:59:00Z",
    )
    return EconomicCalendarResearchContext(
        calendar=calendar,
        approved_sources={"TEST_SOURCE": ("example.org",)},
        currencies=("EUR", "USD"),
    )


def context(**overrides):
    observation = {
        "event_id": "TEST-EUR-001",
        "event_name": "Test-only policy release",
        "currency": "EUR",
        "importance": "medium",
        "published_at_utc": "2026-12-10T11:55:00Z",
        "event_time_utc": "2026-12-10T11:50:00Z",
        "actual": 2.5,
        "forecast": 2.4,
        "previous": 2.3,
    }
    observation.update(overrides)
    return FundamentalResearchContext(
        source_id="operator-import:test-source",
        dataset_id="macro-test-fixture-1",
        observations=(observation,),
    )


def request(fundamental=None, calendar=None):
    return ResearchRequest(
        "macro-test", "EURUSD", "H01", ASOF,
        required_departments=("D05",),
        minimum_evidence_packets=1,
        fundamental_context=fundamental,
        calendar_context=calendar,
    )


class FundamentalCapabilityAdapterTests(unittest.TestCase):
    def test_evidence_digest_rejects_non_finite_values(self):
        from mgx.fundamental_capability_adapters import _digest
        with self.assertRaises(ValueError):
            _digest({"calendar_metric": float("nan")})
        with self.assertRaises(ValueError):
            _digest({"calendar_metric": float("inf")})

    def test_valid_snapshot_enters_one_core_as_context_only(self):
        result = MGXCore(build_fundamental_capabilities()).run_research(
            request(context())
        )
        self.assertEqual(result.failed_capabilities, ())
        self.assertEqual(result.dossier.status, DossierStatus.READY_FOR_HUMAN_REVIEW)
        self.assertEqual(result.canonical_state, CanonicalState.WAIT_HUMAN_REVIEW)
        self.assertEqual(result.dossier.packet_count, 1)
        self.assertFalse(result.execution_allowed)
        self.assertIsNone(result.command)

    def test_packet_never_claims_direction(self):
        packet = build_fundamental_capabilities()[0].run(request(context()))
        self.assertEqual(packet.stance, Stance.NO_VIEW)
        self.assertIn("macro_context_is_not_a_standalone_trade_signal", packet.limitations)

    def test_missing_context_fails_closed(self):
        result = MGXCore(build_fundamental_capabilities()).run_research(request())
        self.assertEqual(result.failed_capabilities, ("macro_fundamental_context",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_duplicate_macro_event_identity_fails_closed(self):
        duplicate = context().observations[0]
        duplicated_context = FundamentalResearchContext(
            source_id="operator-import:test-source",
            dataset_id="macro-test-fixture-duplicate",
            observations=(duplicate, dict(duplicate)),
        )
        result = MGXCore(build_fundamental_capabilities()).run_research(
            request(duplicated_context)
        )
        self.assertEqual(result.failed_capabilities, ("macro_fundamental_context",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_unrelated_currency_macro_observation_fails_closed(self):
        result = MGXCore(build_fundamental_capabilities()).run_research(
            request(context(currency="JPY"))
        )
        self.assertEqual(result.failed_capabilities, ("macro_fundamental_context",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_stale_release_fails_closed(self):
        result = MGXCore(build_fundamental_capabilities()).run_research(
            request(context(published_at_utc="2026-12-08T11:00:00Z"))
        )
        self.assertEqual(result.failed_capabilities, ("macro_fundamental_context",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_naive_timestamp_fails_closed(self):
        result = MGXCore(build_fundamental_capabilities()).run_research(
            request(context(event_time_utc="2026-12-10T12:30:00"))
        )
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_boolean_macro_value_is_not_numeric_evidence(self):
        result = MGXCore(build_fundamental_capabilities()).run_research(
            request(context(actual=True))
        )
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_actual_value_before_future_event_time_fails_closed(self):
        result = MGXCore(build_fundamental_capabilities()).run_research(
            request(context(event_time_utc="2026-12-10T12:30:00Z"))
        )
        self.assertEqual(result.failed_capabilities, ("macro_fundamental_context",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_no_reported_values_are_not_imputed(self):
        result = MGXCore(build_fundamental_capabilities()).run_research(
            request(context(actual=None, forecast=None, previous=None))
        )
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)


    def test_calendar_high_impact_window_is_included_in_d05_and_blocks_review(self):
        req = request(context(), calendar_context())
        packet = build_fundamental_capabilities()[0].run(req)
        self.assertEqual(packet.stance, Stance.NO_VIEW)
        self.assertEqual(packet.quality_status, "FAIL")
        self.assertTrue(any("WAIT_HIGH_IMPACT_EVENT" in item for item in packet.limitations))
        self.assertEqual(len(packet.evidence_ids), 2)
        result = MGXCore(build_fundamental_capabilities()).run_research(req)
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)
        self.assertFalse(result.execution_allowed)

    def test_calendar_source_mismatch_fails_closed(self):
        req = request(context(), EconomicCalendarResearchContext(
            calendar=calendar_context().calendar,
            approved_sources={"TEST_SOURCE": ("unapproved.example",)},
            currencies=("EUR", "USD"),
        ))
        result = MGXCore(build_fundamental_capabilities()).run_research(req)
        self.assertEqual(result.failed_capabilities, ("macro_fundamental_context",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)


    def _calendar_variant(self, csv_text=CALENDAR_CSV, *, imported_at="2026-12-10T11:59:00Z",
                          currencies=("USD",), max_calendar_age_hours=72,
                          max_event_age_hours=72):
        calendar = import_economic_calendar_csv(
            csv_text, imported_at_utc=imported_at,
        )
        return EconomicCalendarResearchContext(
            calendar=calendar,
            approved_sources={"TEST_SOURCE": ("example.org",)},
            currencies=currencies,
            max_calendar_age_hours=max_calendar_age_hours,
            max_event_age_hours=max_event_age_hours,
        )

    def test_medium_impact_caution_is_fail_closed_at_d05_boundary(self):
        csv_text = CALENDAR_CSV.replace(",HIGH,", ",MEDIUM,").replace(
            "2026-12-10T12:30:00Z", "2026-12-10T12:10:00Z",
        )
        req = request(context(), self._calendar_variant(csv_text))
        packet = build_fundamental_capabilities()[0].run(req)
        self.assertEqual(packet.quality_status, "FAIL")
        self.assertTrue(any("CAUTION_MEDIUM_IMPACT_EVENT" in item for item in packet.limitations))
        result = MGXCore(build_fundamental_capabilities()).run_research(req)
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)
        self.assertFalse(result.execution_allowed)
        self.assertIsNone(result.command)

    def test_stale_calendar_import_fails_closed_through_d05(self):
        req = request(context(), self._calendar_variant(
            max_calendar_age_hours=1,
        ))
        req = ResearchRequest(
            req.request_id, req.instrument_id, req.hall_id, "2026-12-10T13:00:00Z",
            required_departments=req.required_departments,
            minimum_evidence_packets=req.minimum_evidence_packets,
            fundamental_context=req.fundamental_context,
            calendar_context=req.calendar_context,
        )
        packet = build_fundamental_capabilities()[0].run(req)
        self.assertEqual(packet.quality_status, "FAIL")
        self.assertTrue(any("WAIT_CALENDAR_STALE" in item for item in packet.limitations))
        result = MGXCore(build_fundamental_capabilities()).run_research(req)
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_stale_event_observation_fails_closed_through_d05(self):
        csv_text = CALENDAR_CSV.replace(
            "2026-12-10T11:58:00Z,2.7",
            "2026-12-10T09:00:00Z,2.7",
        )
        req = request(context(), self._calendar_variant(
            csv_text, max_event_age_hours=1,
        ))
        req = ResearchRequest(
            req.request_id, req.instrument_id, req.hall_id, "2026-12-10T12:00:00Z",
            required_departments=req.required_departments,
            minimum_evidence_packets=req.minimum_evidence_packets,
            fundamental_context=req.fundamental_context,
            calendar_context=req.calendar_context,
        )
        packet = build_fundamental_capabilities()[0].run(req)
        self.assertEqual(packet.quality_status, "FAIL")
        self.assertTrue(any("WAIT_EVENT_STATUS_STALE" in item for item in packet.limitations))
        result = MGXCore(build_fundamental_capabilities()).run_research(req)
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_cancelled_event_is_not_a_calendar_veto(self):
        csv_text = CALENDAR_CSV.replace(",HIGH,", ",HIGH,").replace(
            ",SCHEDULED,", ",CANCELLED,",
        )
        req = request(context(), self._calendar_variant(csv_text))
        packet = build_fundamental_capabilities()[0].run(req)
        self.assertEqual(packet.quality_status, "PASS")
        self.assertTrue(any("NO_ACTIVE_EVENT_WINDOW" in item for item in packet.limitations))
        result = MGXCore(build_fundamental_capabilities()).run_research(req)
        self.assertEqual(result.canonical_state, CanonicalState.WAIT_HUMAN_REVIEW)
        self.assertFalse(result.execution_allowed)

    def test_calendar_currency_scope_covers_both_pair_currencies(self):
        req = request(context(), self._calendar_variant(currencies=("EUR",)))
        packet = build_fundamental_capabilities()[0].run(req)
        self.assertEqual(packet.quality_status, "FAIL")
        self.assertIn("economic_calendar_currency_scope_must_cover_instrument", packet.limitations[0])
        result = MGXCore(build_fundamental_capabilities()).run_research(req)
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)
        self.assertFalse(result.execution_allowed)

    def test_no_active_event_window_keeps_d05_quality_pass(self):
        csv_text = CALENDAR_CSV.replace(
            "2026-12-10T12:30:00Z", "2026-12-10T18:30:00Z",
        )
        req = request(context(), self._calendar_variant(csv_text))
        packet = build_fundamental_capabilities()[0].run(req)
        self.assertEqual(packet.quality_status, "PASS")
        self.assertTrue(any("NO_ACTIVE_EVENT_WINDOW" in item for item in packet.limitations))
        result = MGXCore(build_fundamental_capabilities()).run_research(req)
        self.assertEqual(result.canonical_state, CanonicalState.WAIT_HUMAN_REVIEW)
        self.assertFalse(result.execution_allowed)


if __name__ == "__main__":
    unittest.main()
