from __future__ import annotations

import unittest

from mgx.data_quality_evidence import (
    BrokerSymbolAlias, CalendarSnapshotEnvelope, CompletenessReview,
    CoverageManifest, CurrencyCodeType, CurrencyDefinition, CurrencyRegistry,
    InstrumentIdentity, InstrumentIdentityRegistry, MaintenanceStatus,
    MaintenanceWindow,
)
from mgx.dq_decision_gate import final_decision_with_dq_evidence
from mgx.economic_calendar import import_economic_calendar_csv
from mgx.instrument_registry import InstrumentContract, InstrumentRegistry, InstrumentStatus
from mgx.mieds import DataVerdict, FinalDecision, OpportunityScore
from mgx.session_calendar import SessionDefinition


CSV = """event_id,source_id,source_name,source_url,country,currency,event_name,impact,release_at_utc,status,observed_at_utc
event-1,OFFICIAL_A,Publisher,https://example.org/calendar,US,USD,CPI,HIGH,2026-12-10T13:30:00Z,SCHEDULED,2026-12-09T10:00:00Z
"""
CALENDAR = import_economic_calendar_csv(CSV, imported_at_utc="2026-12-09T10:05:00Z")


def fixtures(*, holiday_dates=(), completeness=CompletenessReview.MATCHED_TO_PUBLISHER,
             alias_status="REVIEWED"):
    currencies = CurrencyRegistry("iso-subset-2026-12", [
        CurrencyDefinition("EUR", CurrencyCodeType.ISO4217_CURRENCY, "Euro",
                           "https://www.iso.org/iso-4217-currency-codes.html", "REVIEWED"),
        CurrencyDefinition("USD", CurrencyCodeType.ISO4217_CURRENCY, "US Dollar",
                           "https://www.iso.org/iso-4217-currency-codes.html", "REVIEWED"),
    ])
    manifest = CoverageManifest(
        manifest_id="coverage-1", broker_server_id="Broker-Demo",
        symbol="EURUSD.a", timeframe="M5",
        effective_from_utc="2026-01-01T00:00:00Z",
        effective_until_utc="2027-01-01T00:00:00Z",
        timezone_name="Europe/London", session_definition_version="v1",
        session_windows=(SessionDefinition(
            "weekday", "Europe/London", (0, 1, 2, 3, 4), "00:00", "23:59", "v1"
        ),),
        holiday_dates=tuple(holiday_dates), holiday_evidence_refs=("local:holiday-calendar-reviewed",),
        maintenance_status=MaintenanceStatus.KNOWN,
        maintenance_windows=(MaintenanceWindow("2026-12-12T00:00:00Z", "2026-12-12T01:00:00Z"),),
        review_status="REVIEWED", reviewed_by="reviewer-1",
        reviewed_at_utc="2026-12-09T09:59:00Z",
        expected_bar_cadence_seconds=300, coverage_owner="operator-1",
        declared_at_utc="2026-01-01T00:00:00Z",
        broker_schedule_evidence_refs=("local:broker-schedule",),
    )
    snapshot = CalendarSnapshotEnvelope(
        snapshot_id="snapshot-1", source_id="OFFICIAL_A",
        publisher_name="Publisher", publisher_snapshot_version="v1",
        publisher_published_at_utc="2026-12-09T10:00:00Z",
        captured_at_utc="2026-12-09T10:04:00Z",
        source_url="https://example.org/calendar", raw_sha256=CALENDAR.raw_sha256,
        reported_period_start_utc="2026-12-09T00:00:00Z",
        reported_period_end_utc="2026-12-31T23:59:59Z",
        expected_event_count=1, imported_event_count=1,
        pagination_or_page_count="1", revision_reference="NONE",
        capture_method="MANUAL_DOWNLOAD", operator_id="operator-1",
        completeness_review=completeness,
        review_evidence_ref="local:publisher-comparison" if completeness == CompletenessReview.MATCHED_TO_PUBLISHER else None,
        reviewed_by="reviewer-1" if completeness == CompletenessReview.MATCHED_TO_PUBLISHER else None,
        reviewed_at_utc="2026-12-09T10:06:00Z" if completeness == CompletenessReview.MATCHED_TO_PUBLISHER else None,
    )
    contract = InstrumentContract(
        instrument_id="FX.EURUSD.SPOT", asset_class="FX", instrument_type="SPOT",
        venue_id="Broker-Demo", market_scope="SPOT_FX", broker_symbol="EURUSD.a",
        base_currency="EUR", quote_currency="USD", price_increment="0.00001",
        pip_size="0.0001", contract_size="100000", lot_minimum="0.01",
        lot_maximum="100", lot_step="0.01", quote_unit="USD per EUR",
        venue_timezone="Europe/London", session_calendar_id="FX_WEEKDAY_V1",
        contract_version="1", status=InstrumentStatus.ACTIVE,
    )
    instruments = InstrumentRegistry([contract])
    return manifest, snapshot, currencies, instruments


def run_gate(manifest, snapshot, currencies, instruments, **kwargs):
    values = dict(
        as_of_utc="2026-12-09T10:10:00Z",
        coverage_manifest=manifest, calendar_snapshot=snapshot,
        calendar=CALENDAR, instrument_registry=instruments,
        currency_registry=currencies, venue_id="Broker-Demo",
        market_scope="SPOT_FX", exact_broker_symbol="EURUSD.a",
        data_verdict=DataVerdict.PASS,
        score=OpportunityScore(75, "UNVALIDATED_BASELINE", ()),
        trigger_confirmed=True, risk_gate="APPROVED",
        prop_gate="APPROVED", material_conflict=False,
    )
    values.update(kwargs)
    return final_decision_with_dq_evidence(**values)


class MIEDSDQDecisionGateTests(unittest.TestCase):
    def test_all_three_dq_gates_pass_but_decision_remains_review_only(self):
        manifest, snapshot, currencies, instruments = fixtures()
        result = run_gate(manifest, snapshot, currencies, instruments)
        self.assertEqual(result.dq03_status, "COVERED")
        self.assertEqual(result.dq04_status, "MANUALLY_MATCHED_TO_PUBLISHER")
        self.assertEqual(result.dq06_status, "INSTRUMENT_MAPPING_REVIEWED")
        self.assertEqual(result.decision, FinalDecision.WAIT)
        self.assertFalse(result.execution_allowed)

    def test_unverified_calendar_completeness_blocks_decision(self):
        manifest, snapshot, currencies, instruments = fixtures(
            completeness=CompletenessReview.NOT_REVIEWED
        )
        result = run_gate(manifest, snapshot, currencies, instruments)
        self.assertEqual(result.decision, FinalDecision.INSUFFICIENT_DATA)
        self.assertEqual(result.dq04_status, "CALENDAR_COMPLETENESS_UNKNOWN")

    def test_market_holiday_returns_no_trade(self):
        manifest, snapshot, currencies, instruments = fixtures(holiday_dates=("2026-12-09",))
        result = run_gate(manifest, snapshot, currencies, instruments)
        self.assertEqual(result.decision, FinalDecision.NO_TRADE)
        self.assertEqual(result.dq03_status, "NOT_COVERED")

    def test_unknown_broker_symbol_mapping_blocks_decision(self):
        manifest, snapshot, currencies, instruments = fixtures()
        empty_registry = InstrumentRegistry()
        result = run_gate(manifest, snapshot, currencies, empty_registry)
        self.assertEqual(result.decision, FinalDecision.INSUFFICIENT_DATA)
        self.assertEqual(result.dq06_status, "INSTRUMENT_MAPPING_UNKNOWN")

    def test_venue_identity_mismatch_blocks_decision(self):
        manifest, snapshot, currencies, instruments = fixtures()
        result = run_gate(manifest, snapshot, currencies, instruments, venue_id="OTHER")
        self.assertEqual(result.decision, FinalDecision.INSUFFICIENT_DATA)
        self.assertTrue(result.reasons[0].startswith("DQ03:"))

    def test_calendar_imported_after_evaluation_cutoff_is_rejected(self):
        manifest, snapshot, currencies, instruments = fixtures()
        result = run_gate(
            manifest, snapshot, currencies, instruments,
            as_of_utc="2026-12-09T10:02:00Z",
        )
        self.assertEqual(result.decision, FinalDecision.INSUFFICIENT_DATA)
        self.assertTrue(any("calendar_import_after_evaluation_time" in item for item in result.reasons))

    def test_risk_veto_still_wins_after_dq_pass(self):
        manifest, snapshot, currencies, instruments = fixtures()
        result = run_gate(manifest, snapshot, currencies, instruments, risk_gate="VETO")
        self.assertEqual(result.decision, FinalDecision.REJECT)


if __name__ == "__main__":
    unittest.main()
