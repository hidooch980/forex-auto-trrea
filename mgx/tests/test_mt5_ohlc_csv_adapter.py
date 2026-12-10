from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from mgx.gfimac import CostClass, SourceContract, SourceStatus
from mgx.integrated_store import MGXIntegratedStore
from mgx.provider_adapter import ProviderRequest, validate_provider_batch
from mgx.mt5_ohlc_csv_adapter import (
    MT5_OHLC_V2_COLUMNS,
    MT5OHLCAdapterError,
    normalize_mt5_ohlc_csv_v2,
)


def source():
    return SourceContract(
        source_id="mt5-local-terminal", provider_name="Operator supplied MT5 terminal export",
        source_type="local_terminal_export", official_url="https://example.test/mt5-export",
        data_categories=("ohlc_candles",), terms_reference="owner-approved-local-export",
        cost_class=CostClass.FREE, rate_limit_reference="local file export",
        coverage=("EURUSD",), auth_method="local_operator_supplied_file",
        update_cadence_seconds=300, status=SourceStatus.REVIEWED,
        reviewed_at_utc="2026-12-10T09:00:00Z",
    )


def request(**changes):
    values = dict(
        request_id="mt5-eurusd-m15-20261210", symbol="EURUSD",
        asset_class="FX", category="ohlc_candles",
        market_scope="Demo-Server/terminal-01",
        as_of_utc="2026-12-10T10:15:00Z", max_age_seconds=86400,
    )
    values.update(changes)
    return ProviderRequest(**values)


def csv_text(**overrides):
    row = {
        "schema_version": "2", "source": "MT5_TERMINAL",
        "broker_server_id": "Demo-Server", "terminal_instance_id": "terminal-01",
        "symbol": "EURUSD", "timeframe": "M15",
        "bar_open_utc": "2026-12-10T09:45:00Z",
        "server_utc_offset_seconds": "7200",
        "offset_evidence_ref": "operator-record-2026-12-10",
        "offset_verified_at_utc": "2026-12-10T09:00:00Z",
        "offset_valid_from_utc": "2026-12-10T00:00:00Z",
        "offset_valid_until_utc": "2026-12-11T00:00:00Z",
        "open": "1.10000", "high": "1.10100", "low": "1.09900",
        "close": "1.10050", "tick_volume": "120", "volume_kind": "BROKER_TICK",
        "bar_closed": "true", "captured_at_utc": "2026-12-10T10:00:00Z",
    }
    row.update(overrides)
    return ",".join(MT5_OHLC_V2_COLUMNS) + "\n" + ",".join(
        row[key] for key in MT5_OHLC_V2_COLUMNS
    ) + "\n"


class MT5OHLCAdapterTests(unittest.TestCase):
    def normalize(self, text=None, *, source_override=None, request_override=None):
        return normalize_mt5_ohlc_csv_v2(
            csv_text() if text is None else text,
            request=request_override or request(),
            source=source_override or source(), source_revision=1,
            received_at_utc="2026-12-10T10:00:01Z",
            rights_basis="owner-authorized-local-terminal-export",
        )

    def test_valid_closed_bar_normalizes_to_reviewed_provider_batch(self):
        batch = self.normalize()
        self.assertEqual(batch.adapter_id, "mgx.mt5_ohlc_csv")
        self.assertEqual(batch.source_id, "mt5-local-terminal")
        self.assertTrue(batch.complete)
        self.assertEqual(len(batch.records), 1)
        record = batch.records[0]
        self.assertEqual(record.category, "ohlc_candles")
        self.assertEqual(record.value["timeframe"], "M15")
        self.assertEqual(record.value["volume_kind"], "BROKER_TICK")
        self.assertTrue(record.value["bar_closed"])
        self.assertEqual(record.value["identity_authentication"],
                         "OPERATOR_ASSERTED_NOT_CRYPTOGRAPHIC")
        report = validate_provider_batch(
            batch, request=request(), source=source(), expected_source_revision=1,
        )
        self.assertEqual(report.disposition, "ACCEPTED")
        self.assertTrue(report.promotion_eligible)

    def test_validated_csv_ingests_into_canonical_phase3_without_health_promotion(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite3")
            store.sources.register(
                source(), event_id="register-mt5", actor_ref="test-owner",
                recorded_at_utc="2026-12-10T09:00:00Z",
                idempotency_key="register-mt5-idem",
            )
            batch = self.normalize()
            result = store.ingest_provider_batch(
                batch, request=request(), actor_ref="test-owner",
                recorded_at_utc="2026-12-10T10:00:02Z",
            )
            self.assertTrue(result.persisted)
            self.assertTrue(result.validation.promotion_eligible)
            self.assertEqual(result.event.event_type, "market_data_batch")
            self.assertTrue(store.verify())
            loaded = store.load_provider_records(as_of_utc="2026-12-10T10:15:00Z")
            self.assertEqual(len(loaded), 1)
            health = store.sources.health(
                "mt5-local-terminal", as_of_utc="2026-12-10T10:15:00Z",
            )
            self.assertEqual(health.state, "NO_OBSERVATION")

    def test_unreviewed_source_is_rejected(self):
        with self.assertRaisesRegex(MT5OHLCAdapterError, "must_be_reviewed"):
            self.normalize(source_override=replace(source(), status=SourceStatus.REGISTERED_UNVERIFIED,
                                                   reviewed_at_utc=None))

    def test_open_bar_is_rejected(self):
        with self.assertRaisesRegex(MT5OHLCAdapterError, "only_closed_bars"):
            self.normalize(csv_text(bar_closed="false"))

    def test_unverified_or_missing_offset_evidence_is_rejected(self):
        with self.assertRaisesRegex(MT5OHLCAdapterError, "offset_evidence_reference_required"):
            self.normalize(csv_text(offset_evidence_ref=""))

    def test_symbol_and_market_scope_mismatch_are_rejected(self):
        with self.assertRaisesRegex(MT5OHLCAdapterError, "row_symbol"):
            self.normalize(csv_text(symbol="GBPUSD"))
        with self.assertRaisesRegex(MT5OHLCAdapterError, "market_scope"):
            self.normalize(request_override=request(market_scope="OTHER"))

    def test_invalid_ohlc_geometry_and_duplicate_bars_are_rejected(self):
        with self.assertRaisesRegex(MT5OHLCAdapterError, "ohlc_price_geometry"):
            self.normalize(csv_text(high="1.09950"))
        repeated = csv_text() + ",".join(
            ["2", "MT5_TERMINAL", "Demo-Server", "terminal-01", "EURUSD", "M15",
             "2026-12-10T09:45:00Z", "7200", "operator-record-2026-12-10",
             "2026-12-10T09:00:00Z", "2026-12-10T00:00:00Z",
             "2026-12-11T00:00:00Z", "1.10000", "1.10100", "1.09900",
             "1.10050", "120", "BROKER_TICK", "true", "2026-12-10T10:00:00Z"]
        ) + "\n"
        with self.assertRaisesRegex(MT5OHLCAdapterError, "duplicate_symbol_timeframe_bar"):
            self.normalize(repeated)

    def test_ambiguous_volume_and_unknown_schema_fail_closed(self):
        with self.assertRaisesRegex(MT5OHLCAdapterError, "volume_kind"):
            self.normalize(csv_text(volume_kind="UNKNOWN"))
        with self.assertRaisesRegex(MT5OHLCAdapterError, "schema_or_source"):
            self.normalize(csv_text(schema_version="1"))


if __name__ == "__main__":
    unittest.main()
