from __future__ import annotations

import unittest
from dataclasses import replace

from mgx.gfimac import CostClass, DataRecord, DataStatus, FreshnessPolicy, GFIMACError, SourceContract, SourceRegistry, SourceStatus
from mgx.instrument_registry import (
    InstrumentContract, InstrumentRegistry, InstrumentStatus, replay_as_of,
)


def instrument(instrument_id="FX.EURUSD.SPOT", **kwargs):
    values = dict(
        instrument_id=instrument_id, asset_class="FX", instrument_type="SPOT",
        venue_id="BROKER_A", market_scope="BROKER_A_SPOT",
        broker_symbol="EURUSD", base_currency="EUR", quote_currency="USD",
        price_increment="0.00001", pip_size="0.0001", contract_size="100000",
        lot_minimum="0.01", lot_maximum="100", lot_step="0.01",
        quote_unit="USD per EUR", venue_timezone="Europe/London",
        session_calendar_id="FX_WEEKDAY_V1", contract_version="1",
        status=InstrumentStatus.ACTIVE,
    )
    values.update(kwargs)
    return InstrumentContract(**values)


def source():
    return SourceContract(
        source_id="src-a", provider_name="Example", source_type="quote",
        official_url="https://example.com", data_categories=("spot_quote",),
        terms_reference="https://example.com/terms", cost_class=CostClass.FREE,
        rate_limit_reference="published", coverage=("EURUSD",), auth_method="none",
        update_cadence_seconds=1, status=SourceStatus.REVIEWED,
        reviewed_at_utc="2026-12-04T09:00:00Z",
    )


def record(record_id="r1", **kwargs):
    values = dict(
        record_id=record_id, source_id="src-a", source_version="1",
        symbol="EURUSD", asset_class="FX", category="spot_quote",
        event_time_utc="2026-12-04T09:59:58Z",
        receive_time_utc="2026-12-04T09:59:59Z",
        processing_time_utc="2026-12-04T10:00:00Z",
        timezone_name="UTC", value=1.1, unit="price",
        quality_status=DataStatus.VALID, confidence_metadata={},
        version="1", market_scope="BROKER_A_SPOT", rights_basis="public_terms",
    )
    values.update(kwargs)
    return DataRecord(**values)


class InstrumentRegistryTests(unittest.TestCase):
    def test_register_and_resolve_exact_venue_symbol_mapping(self):
        registry = InstrumentRegistry([instrument()])
        self.assertEqual(registry.resolve(
            venue_id="BROKER_A", market_scope="BROKER_A_SPOT",
            broker_symbol="EURUSD",
        ).instrument_id, "FX.EURUSD.SPOT")

    def test_duplicate_canonical_id_rejected(self):
        with self.assertRaisesRegex(GFIMACError, "instrument_id_already"):
            InstrumentRegistry([instrument(), instrument()])

    def test_duplicate_venue_symbol_mapping_rejected(self):
        other = instrument("FX.EURUSD.CFD", instrument_type="CFD")
        with self.assertRaisesRegex(GFIMACError, "mapping_already"):
            InstrumentRegistry([instrument(), other])

    def test_unknown_mapping_never_guesses(self):
        with self.assertRaisesRegex(GFIMACError, "mapping_not_registered"):
            InstrumentRegistry().resolve(venue_id="X", market_scope="X", broker_symbol="EURUSD")

    def test_invalid_tick_or_lot_contract_rejected(self):
        with self.assertRaisesRegex(GFIMACError, "finite_positive"):
            replace(instrument(), price_increment="0").validate()
        with self.assertRaisesRegex(GFIMACError, "lot_minimum_exceeds"):
            replace(instrument(), lot_minimum="2", lot_maximum="1").validate()

    def test_snapshot_hash_is_stable_and_order_independent(self):
        a, b = instrument(), instrument("FX.GBPUSD.SPOT", broker_symbol="GBPUSD")
        self.assertEqual(InstrumentRegistry([a, b]).snapshot_hash,
                         InstrumentRegistry([b, a]).snapshot_hash)


class HistoricalReplayTests(unittest.TestCase):
    def test_future_and_late_arriving_records_are_excluded(self):
        early = record()
        future = record("future", event_time_utc="2026-12-04T10:01:00Z",
                        receive_time_utc="2026-12-04T10:01:01Z",
                        processing_time_utc="2026-12-04T10:01:02Z")
        late = record("late", event_time_utc="2026-12-04T09:59:00Z",
                      receive_time_utc="2026-12-04T10:00:02Z",
                      processing_time_utc="2026-12-04T10:00:03Z")
        result = replay_as_of(
            [future, late, early], as_of_utc="2026-12-04T10:00:00Z",
            policies={"spot_quote": FreshnessPolicy("spot_quote", 10)},
            sources=SourceRegistry([source()]),
            source_health_by_id={"src-a": "RECENT_SUCCESS_REPORTED"},
        )
        self.assertEqual(result.eligible_record_ids, ("r1",))
        self.assertEqual(result.evidence_status, "VALID")

    def test_replay_requires_source_health_snapshot_by_default(self):
        result = replay_as_of(
            [record()], as_of_utc="2026-12-04T10:00:00Z",
            policies={"spot_quote": FreshnessPolicy("spot_quote", 10)},
            sources=SourceRegistry([source()]),
        )
        self.assertEqual(result.evidence_status, "INSUFFICIENT_DATA")

    def test_replay_is_deterministic_and_input_order_independent(self):
        a, b = record("a"), record("b", event_time_utc="2026-12-04T09:59:57Z",
                                receive_time_utc="2026-12-04T09:59:58Z",
                                processing_time_utc="2026-12-04T09:59:59Z")
        kwargs = dict(as_of_utc="2026-12-04T10:00:00Z",
                      policies={"spot_quote": FreshnessPolicy("spot_quote", 10)},
                      sources=SourceRegistry([source()]),
                      source_health_by_id={"src-a": "RECENT_SUCCESS_REPORTED"})
        first = replay_as_of([a, b], **kwargs)
        second = replay_as_of([b, a], **kwargs)
        self.assertEqual(first.snapshot_hash, second.snapshot_hash)
        self.assertEqual(first.evidence_hash, second.evidence_hash)

    def test_missing_source_contract_does_not_create_valid_replay(self):
        result = replay_as_of(
            [record()], as_of_utc="2026-12-04T10:00:00Z",
            policies={"spot_quote": FreshnessPolicy("spot_quote", 10)},
            sources=SourceRegistry(),
        )
        self.assertEqual(result.evidence_status, "INSUFFICIENT_DATA")


if __name__ == "__main__":
    unittest.main()
