from __future__ import annotations

import unittest

from mgx.economic_calendar import import_economic_calendar_csv
from mgx.data_quality_evidence import (
    BrokerSymbolAlias, CalendarSnapshotEnvelope, CompletenessReview,
    CoverageManifest, CurrencyCodeType, CurrencyDefinition, CurrencyRegistry,
    EvidenceContractError, InstrumentIdentity, InstrumentIdentityRegistry,
    MaintenanceStatus, MaintenanceWindow, resolve_reviewed_broker_instrument,
)
from mgx.instrument_registry import InstrumentContract, InstrumentRegistry, InstrumentStatus
from mgx.session_calendar import SessionDefinition


CSV = """event_id,source_id,source_name,source_url,country,currency,event_name,impact,release_at_utc,status,observed_at_utc
event-1,OFFICIAL_A,Publisher,https://example.org/calendar,US,USD,CPI,HIGH,2026-12-10T13:30:00Z,SCHEDULED,2026-12-09T10:00:00Z
"""
CALENDAR = import_economic_calendar_csv(CSV, imported_at_utc="2026-12-09T10:05:00Z")


def manifest(**overrides):
    values = dict(
        manifest_id="cov-1", broker_server_id="Broker-Demo",
        symbol="EURUSD.a", timeframe="M5",
        effective_from_utc="2026-01-01T00:00:00Z",
        effective_until_utc="2027-01-01T00:00:00Z",
        timezone_name="Europe/London", session_definition_version="v1",
        session_windows=(SessionDefinition(
            session_id="weekday", timezone_name="Europe/London",
            weekdays=(0, 1, 2, 3, 4), open_local="00:00", close_local="23:59",
            version="v1",
        ),),
        holiday_dates=("2026-12-25",), holiday_evidence_refs=("local:holiday-review-1",),
        maintenance_status=MaintenanceStatus.KNOWN,
        maintenance_windows=(MaintenanceWindow(
            "2026-12-12T00:00:00Z", "2026-12-12T01:00:00Z"
        ),),
        expected_bar_cadence_seconds=300, coverage_owner="operator-1",
        declared_at_utc="2026-01-01T00:00:00Z",
        broker_schedule_evidence_refs=("local:broker-schedule-1",),
    )
    values.update(overrides)
    return CoverageManifest(**values)


def envelope(**overrides):
    values = dict(
        snapshot_id="snapshot-1", source_id="OFFICIAL_A",
        publisher_name="Publisher", publisher_snapshot_version="NOT_PUBLISHED",
        publisher_published_at_utc="UNKNOWN",
        captured_at_utc="2026-12-09T10:04:00Z",
        source_url="https://example.org/calendar",
        raw_sha256=CALENDAR.raw_sha256,
        reported_period_start_utc="2026-12-09T00:00:00Z",
        reported_period_end_utc="2026-12-31T23:59:59Z",
        expected_event_count=None, imported_event_count=1,
        pagination_or_page_count="UNKNOWN", revision_reference="NONE_STATED",
        capture_method="MANUAL_DOWNLOAD", operator_id="operator-1",
        completeness_review=CompletenessReview.NOT_REVIEWED,
    )
    values.update(overrides)
    return CalendarSnapshotEnvelope(**values)


class DQ03CoverageManifestTests(unittest.TestCase):
    def test_valid_manifest_remains_operator_declared_unverified(self):
        self.assertEqual(manifest().validate(), "OPERATOR_DECLARED_UNVERIFIED")

    def test_unverified_manifest_never_counts_as_covered(self):
        self.assertFalse(manifest().is_covered("2026-12-09T10:00:00Z"))

    def test_reviewed_schedule_and_holiday_evidence_can_establish_coverage(self):
        item = manifest(
            review_status="REVIEWED", reviewed_by="reviewer-1",
            reviewed_at_utc="2026-12-09T10:06:00Z",
        )
        self.assertEqual(item.validate(), "BROKER_SCHEDULE_AND_HOLIDAYS_REVIEWED")
        self.assertTrue(item.is_covered("2026-12-09T10:00:00Z"))

    def test_future_dated_coverage_review_is_rejected_at_cutoff(self):
        item = manifest(
            review_status="REVIEWED", reviewed_by="reviewer-1",
            reviewed_at_utc="2026-12-10T10:00:00Z",
        )
        with self.assertRaisesRegex(EvidenceContractError, "review_after_evaluation_time"):
            item.is_covered("2026-12-09T10:00:00Z")

    def test_unknown_maintenance_is_not_silently_treated_as_closed_or_open(self):
        item = manifest(maintenance_status=MaintenanceStatus.UNKNOWN, maintenance_windows=())
        self.assertEqual(item.validate(), "OPERATOR_DECLARED_UNVERIFIED")

    def test_unknown_maintenance_cannot_claim_windows(self):
        item = manifest(maintenance_status=MaintenanceStatus.UNKNOWN)
        with self.assertRaisesRegex(EvidenceContractError, "unknown_maintenance_cannot_have_windows"):
            item.validate()

    def test_holiday_dates_require_evidence(self):
        item = manifest(holiday_evidence_refs=())
        with self.assertRaisesRegex(EvidenceContractError, "holiday_evidence_required"):
            item.validate()

    def test_cadence_must_match_timeframe(self):
        item = manifest(expected_bar_cadence_seconds=60)
        with self.assertRaisesRegex(EvidenceContractError, "cadence_does_not_match"):
            item.validate()

    def test_session_timezone_and_version_must_match_manifest(self):
        session = SessionDefinition(
            session_id="wrong", timezone_name="UTC", weekdays=(0,),
            open_local="09:00", close_local="17:00", version="other",
        )
        with self.assertRaisesRegex(EvidenceContractError, "timezone_or_version_mismatch"):
            manifest(session_windows=(session,)).validate()

    def test_invalid_effective_interval_rejected(self):
        item = manifest(effective_until_utc="2025-01-01T00:00:00Z")
        with self.assertRaisesRegex(EvidenceContractError, "effective_interval_invalid"):
            item.validate()


class DQ04CalendarSnapshotTests(unittest.TestCase):
    def test_snapshot_hash_and_count_match_but_completeness_stays_unknown(self):
        self.assertEqual(envelope().validate_against(CALENDAR), "CALENDAR_COMPLETENESS_UNKNOWN")

    def test_reviewed_snapshot_requires_evidence_reviewer_and_time(self):
        item = envelope(completeness_review=CompletenessReview.MATCHED_TO_PUBLISHER)
        with self.assertRaisesRegex(EvidenceContractError, "review_evidence_ref_required"):
            item.validate_against(CALENDAR)

    def test_reviewed_snapshot_with_evidence_is_manual_match_only(self):
        item = envelope(
            completeness_review=CompletenessReview.MATCHED_TO_PUBLISHER,
            review_evidence_ref="local:publisher-comparison-1",
            reviewed_by="reviewer-1", reviewed_at_utc="2026-12-09T10:06:00Z",
        )
        self.assertEqual(item.validate_against(CALENDAR), "MANUALLY_MATCHED_TO_PUBLISHER")

    def test_hash_mismatch_rejected(self):
        with self.assertRaisesRegex(EvidenceContractError, "hash_does_not_match"):
            envelope(raw_sha256="0" * 64).validate_against(CALENDAR)

    def test_count_mismatch_rejected(self):
        with self.assertRaisesRegex(EvidenceContractError, "event_count_mismatch"):
            envelope(imported_event_count=2).validate_against(CALENDAR)

    def test_source_mismatch_rejected(self):
        with self.assertRaisesRegex(EvidenceContractError, "source_id_mismatch"):
            envelope(source_id="OTHER").validate_against(CALENDAR)

    def test_insecure_url_rejected(self):
        with self.assertRaisesRegex(EvidenceContractError, "must_be_https"):
            envelope(source_url="http://example.org/calendar").validate_against(CALENDAR)


class DQ06InstrumentIdentityTests(unittest.TestCase):
    def registry(self):
        currencies = CurrencyRegistry("iso-subset-2026-12", [
            CurrencyDefinition("EUR", CurrencyCodeType.ISO4217_CURRENCY,
                               "Euro", "https://www.iso.org/iso-4217-currency-codes.html", "REVIEWED"),
            CurrencyDefinition("USD", CurrencyCodeType.ISO4217_CURRENCY,
                               "US Dollar", "https://www.iso.org/iso-4217-currency-codes.html", "REVIEWED"),
        ])
        registry = InstrumentIdentityRegistry("instruments-v1", currencies)
        registry.register_instrument(InstrumentIdentity(
            instrument_id="FX.EURUSD.SPOT", instrument_type="FX_SPOT",
            canonical_symbol="EURUSD", base_code="EUR", quote_code="USD",
            registry_version="instruments-v1",
            authority_reference="https://www.iso.org/iso-4217-currency-codes.html",
            review_status="REVIEWED",
        ))
        return registry

    def test_exact_reviewed_alias_resolves(self):
        registry = self.registry()
        registry.register_alias(BrokerSymbolAlias(
            "Broker-Demo", "EURUSD.a", "FX.EURUSD.SPOT",
            "https://broker.example/specs/eurusd", "2026-12-09T10:00:00Z",
            "operator-1", "REVIEWED",
        ))
        self.assertEqual(
            registry.resolve_reviewed_alias("Broker-Demo", "EURUSD.a").canonical_symbol,
            "EURUSD",
        )

    def test_unknown_or_unreviewed_alias_never_resolves(self):
        registry = self.registry()
        registry.register_alias(BrokerSymbolAlias(
            "Broker-Demo", "EURUSD.a", "FX.EURUSD.SPOT", None,
            "2026-12-09T10:00:00Z", "operator-1", "UNVERIFIED",
        ))
        with self.assertRaisesRegex(EvidenceContractError, "unknown_or_unreviewed"):
            registry.resolve_reviewed_alias("Broker-Demo", "EURUSD.a")

    def test_unknown_currency_is_rejected(self):
        currencies = CurrencyRegistry("subset-v1", [])
        registry = InstrumentIdentityRegistry("v1", currencies)
        with self.assertRaisesRegex(EvidenceContractError, "currency_unknown_or_unreviewed"):
            registry.register_instrument(InstrumentIdentity(
                "FX.AAAUSD.SPOT", "FX_SPOT", "AAAUSD", "AAA", "USD",
                "v1", "https://example.org/spec", "REVIEWED",
            ))

    def test_duplicate_broker_alias_rejected(self):
        registry = self.registry()
        alias = BrokerSymbolAlias(
            "Broker-Demo", "EURUSD.a", "FX.EURUSD.SPOT",
            None, "2026-12-09T10:00:00Z", "operator-1", "UNVERIFIED",
        )
        registry.register_alias(alias)
        with self.assertRaisesRegex(EvidenceContractError, "alias_duplicate"):
            registry.register_alias(alias)

    def test_reviewed_alias_requires_primary_broker_spec(self):
        registry = self.registry()
        with self.assertRaisesRegex(EvidenceContractError, "broker_contract_spec_reference_required"):
            registry.register_alias(BrokerSymbolAlias(
                "Broker-Demo", "EURUSD.a", "FX.EURUSD.SPOT", None,
                "2026-12-09T10:00:00Z", "operator-1", "REVIEWED",
            ))

    def test_same_base_and_quote_rejected(self):
        registry = self.registry()
        with self.assertRaisesRegex(EvidenceContractError, "base_and_quote_must_differ"):
            registry.register_instrument(InstrumentIdentity(
                "FX.EUREUR.SPOT", "FX_SPOT", "EUREUR", "EUR", "EUR",
                "instruments-v1", "https://example.org/spec", "REVIEWED",
            ))


if __name__ == "__main__":
    unittest.main()


class DQEvidenceRuntimeIntegrationTests(unittest.TestCase):
    def test_coverage_manifest_evaluates_session_and_maintenance(self):
        item = manifest(
            review_status="REVIEWED", reviewed_by="reviewer-1",
            reviewed_at_utc="2026-12-09T10:06:00Z",
        )
        self.assertTrue(item.is_covered("2026-12-09T10:00:00Z"))
        self.assertFalse(item.is_covered("2026-12-12T00:30:00Z"))

    def test_unknown_maintenance_fails_closed_for_coverage(self):
        item = manifest(maintenance_status=MaintenanceStatus.UNKNOWN, maintenance_windows=())
        self.assertFalse(item.is_covered("2026-12-09T10:00:00Z"))

    def test_manifest_holiday_fails_closed_for_coverage(self):
        item = manifest(holiday_dates=("2026-12-09",))
        self.assertFalse(item.is_covered("2026-12-09T10:00:00Z"))

    def test_calendar_snapshot_url_must_match_each_imported_event(self):
        with self.assertRaisesRegex(EvidenceContractError, "snapshot_source_url_mismatch"):
            envelope(source_url="https://other.example/calendar").validate_against(CALENDAR)

    def test_calendar_event_must_be_inside_reported_period(self):
        with self.assertRaisesRegex(EvidenceContractError, "outside_reported_snapshot_period"):
            envelope(reported_period_end_utc="2026-12-10T00:00:00Z").validate_against(CALENDAR)

    def test_future_publisher_publication_time_rejected(self):
        with self.assertRaisesRegex(EvidenceContractError, "publication_after_capture"):
            envelope(publisher_published_at_utc="2026-12-09T10:10:00Z").validate_against(CALENDAR)

    def test_dq06_resolves_existing_canonical_registry_exact_symbol(self):
        currencies = CurrencyRegistry("iso-subset-2026-12", [
            CurrencyDefinition("EUR", CurrencyCodeType.ISO4217_CURRENCY, "Euro",
                               "https://www.iso.org/iso-4217-currency-codes.html", "REVIEWED"),
            CurrencyDefinition("USD", CurrencyCodeType.ISO4217_CURRENCY, "US Dollar",
                               "https://www.iso.org/iso-4217-currency-codes.html", "REVIEWED"),
        ])
        contract = InstrumentContract(
            instrument_id="FX.EURUSD.SPOT", asset_class="FX", instrument_type="SPOT",
            venue_id="BROKER_A", market_scope="BROKER_A_SPOT", broker_symbol="EURUSD.a",
            base_currency="EUR", quote_currency="USD", price_increment="0.00001",
            pip_size="0.0001", contract_size="100000", lot_minimum="0.01",
            lot_maximum="100", lot_step="0.01", quote_unit="USD per EUR",
            venue_timezone="Europe/London", session_calendar_id="FX_WEEKDAY_V1",
            contract_version="1", status=InstrumentStatus.ACTIVE,
        )
        resolved = resolve_reviewed_broker_instrument(
            InstrumentRegistry([contract]), currencies,
            venue_id="BROKER_A", market_scope="BROKER_A_SPOT",
            exact_broker_symbol="EURUSD.a",
        )
        self.assertEqual(resolved.instrument_id, "FX.EURUSD.SPOT")

    def test_dq06_never_normalizes_or_guesses_symbol_alias(self):
        currencies = CurrencyRegistry("iso-subset-2026-12", [
            CurrencyDefinition("EUR", CurrencyCodeType.ISO4217_CURRENCY, "Euro",
                               "https://www.iso.org/iso-4217-currency-codes.html", "REVIEWED"),
            CurrencyDefinition("USD", CurrencyCodeType.ISO4217_CURRENCY, "US Dollar",
                               "https://www.iso.org/iso-4217-currency-codes.html", "REVIEWED"),
        ])
        with self.assertRaisesRegex(EvidenceContractError, "mapping_unknown_or_unreviewed"):
            resolve_reviewed_broker_instrument(
                InstrumentRegistry(), currencies, venue_id="BROKER_A",
                market_scope="BROKER_A_SPOT", exact_broker_symbol="EURUSD.a",
            )
