import csv
import tempfile
import unittest
from pathlib import Path

from mgx.mt5_ohlc_ingest import (
    EXPECTED_FIELDS, LEGACY_V1_FIELDS, load_closed_ohlc_csv,
    build_reports_from_closed_ohlc_csv, audit_closed_ohlc_csv,
    build_provider_batch_from_closed_ohlc_csv,
)
from mgx.gfimac import CostClass, SourceContract, SourceStatus
from mgx.provider_adapter import ProviderRequest, validate_provider_batch
from mgx.integrated_store import MGXIntegratedStore


def row(**overrides):
    data = {
        "schema_version": "2", "source": "MT5_TERMINAL",
        "broker_server_id": "BrokerA-Live01",
        "terminal_instance_id": "terminal-12345678",
        "symbol": "EURUSD", "timeframe": "H1",
        "bar_open_utc": "2026-01-01T00:00:00Z",
        "server_utc_offset_seconds": "0",
        "offset_evidence_ref": "broker-docs/server-time-policy-v3",
        "offset_verified_at_utc": "2025-12-31T12:00:00Z",
        "offset_valid_from_utc": "2025-01-01T00:00:00Z",
        "offset_valid_until_utc": "2027-01-01T00:00:00Z",
        "open": "1.1000", "high": "1.1020", "low": "1.0990",
        "close": "1.1010", "tick_volume": "120",
        "volume_kind": "BROKER_TICK", "bar_closed": "true",
        "captured_at_utc": "2026-01-01T01:00:00Z",
    }
    data.update(overrides)
    return data


class ClosedOhlcIngestTests(unittest.TestCase):
    def write(self, rows, header=EXPECTED_FIELDS):
        tmp = tempfile.NamedTemporaryFile("w", newline="", encoding="utf-8", delete=False)
        self.addCleanup(lambda: Path(tmp.name).unlink(missing_ok=True))
        writer = csv.DictWriter(tmp, fieldnames=header)
        writer.writeheader()
        writer.writerows(rows)
        tmp.close()
        return tmp.name

    def test_valid_rows_grouped_by_broker_terminal_symbol_timeframe_and_sorted(self):
        older = row()
        newer = row(bar_open_utc="2026-01-01T01:00:00Z",
                     captured_at_utc="2026-01-01T02:00:00Z")
        path = self.write([newer, older])
        result = load_closed_ohlc_csv(path)
        bars = result[("BrokerA-Live01", "terminal-12345678", "EURUSD", "H1")]
        self.assertEqual(len(bars), 2)
        self.assertEqual(bars[0]["timestamp_utc"], "2026-01-01T00:00:00Z")

    def test_canonical_importer_builds_reviewed_gfimac_provider_batch(self):
        path = self.write([row()])
        source = SourceContract(
            source_id="mt5-local-terminal", provider_name="Operator supplied MT5 export",
            source_type="local_terminal_export", official_url="https://example.test/mt5-export",
            data_categories=("ohlc_candles",), terms_reference="owner-approved-local-export",
            cost_class=CostClass.FREE, rate_limit_reference="local file export",
            coverage=("EURUSD",), auth_method="local_operator_supplied_file",
            update_cadence_seconds=3600, status=SourceStatus.REVIEWED,
            reviewed_at_utc="2025-12-31T12:00:00Z",
        )
        request = ProviderRequest(
            request_id="mt5-eurusd-h1", symbol="EURUSD", asset_class="FX",
            category="ohlc_candles", market_scope="BrokerA-Live01/terminal-12345678",
            as_of_utc="2026-01-01T01:00:02Z", max_age_seconds=86400,
        )
        batch = build_provider_batch_from_closed_ohlc_csv(
            path, request=request, source=source, source_revision=1,
            received_at_utc="2026-01-01T01:00:02Z",
            rights_basis="owner-authorized-local-export",
        )
        self.assertEqual(batch.adapter_id, "mgx.mt5_ohlc_ingest")
        self.assertEqual(len(batch.records), 1)
        self.assertEqual(batch.records[0].value["timeframe"], "H1")
        self.assertEqual(batch.records[0].value["volume_kind"], "BROKER_TICK")
        self.assertEqual(batch.records[0].value["historical_coverage"],
                         "NOT_ESTABLISHED_BY_FILE")
        report = validate_provider_batch(
            batch, request=request, source=source, expected_source_revision=1,
        )
        self.assertEqual(report.disposition, "ACCEPTED")
        self.assertTrue(report.promotion_eligible)

    def test_canonical_importer_batch_persists_without_claiming_source_health(self):
        path = self.write([row()])
        source = SourceContract(
            source_id="mt5-local-terminal", provider_name="Operator supplied MT5 export",
            source_type="local_terminal_export", official_url="https://example.test/mt5-export",
            data_categories=("ohlc_candles",), terms_reference="owner-approved-local-export",
            cost_class=CostClass.FREE, rate_limit_reference="local file export",
            coverage=("EURUSD",), auth_method="local_operator_supplied_file",
            update_cadence_seconds=3600, status=SourceStatus.REVIEWED,
            reviewed_at_utc="2025-12-31T12:00:00Z",
        )
        request = ProviderRequest(
            request_id="mt5-eurusd-h1", symbol="EURUSD", asset_class="FX",
            category="ohlc_candles", market_scope="BrokerA-Live01/terminal-12345678",
            as_of_utc="2026-01-01T01:00:02Z", max_age_seconds=86400,
        )
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite3")
            store.sources.register(
                source, event_id="register-mt5", actor_ref="test-owner",
                recorded_at_utc="2025-12-31T12:00:00Z",
                idempotency_key="register-mt5-idem",
            )
            batch = build_provider_batch_from_closed_ohlc_csv(
                path, request=request, source=source, source_revision=1,
                received_at_utc="2026-01-01T01:00:02Z",
                rights_basis="owner-authorized-local-export",
            )
            result = store.ingest_provider_batch(
                batch, request=request, actor_ref="test-owner",
                recorded_at_utc="2026-01-01T01:00:03Z",
            )
            self.assertTrue(result.persisted)
            self.assertTrue(store.verify())
            loaded = store.load_provider_records(as_of_utc="2026-01-01T01:00:04Z")
            self.assertEqual(len(loaded), 1)
            health = store.sources.health(
                "mt5-local-terminal", as_of_utc="2026-01-01T01:00:04Z",
            )
            self.assertEqual(health.state, "NO_OBSERVATION")

    def test_schema_v1_is_quarantined_not_upgraded(self):
        legacy = {
            "schema_version": "1", "source": "MT5_TERMINAL", "symbol": "EURUSD",
            "timeframe": "H1", "bar_open_utc": "2026-01-01T00:00:00Z",
            "server_utc_offset_seconds": "0", "open": "1.1", "high": "1.2",
            "low": "1.0", "close": "1.1", "tick_volume": "10",
            "volume_kind": "BROKER_TICK", "bar_closed": "true",
            "captured_at_utc": "2026-01-01T01:00:00Z",
        }
        path = self.write([legacy], header=LEGACY_V1_FIELDS)
        with self.assertRaisesRegex(ValueError, "schema_v1_legacy_unverified_quarantined"):
            load_closed_ohlc_csv(path)

    def test_brokers_are_never_combined(self):
        second = row(broker_server_id="BrokerB-Live01")
        path = self.write([row(), second])
        result = load_closed_ohlc_csv(path)
        self.assertEqual(len(result), 2)
        self.assertIn(("BrokerA-Live01", "terminal-12345678", "EURUSD", "H1"), result)
        self.assertIn(("BrokerB-Live01", "terminal-12345678", "EURUSD", "H1"), result)

    def test_terminals_are_never_combined(self):
        second = row(terminal_instance_id="terminal-87654321")
        path = self.write([row(), second])
        self.assertEqual(len(load_closed_ohlc_csv(path)), 2)

    def test_exact_duplicates_are_idempotent(self):
        path = self.write([row(), row()])
        self.assertEqual(len(load_closed_ohlc_csv(path)[
            ("BrokerA-Live01", "terminal-12345678", "EURUSD", "H1")]), 1)

    def test_conflicting_duplicate_rejected(self):
        path = self.write([row(), row(close="1.0995")])
        with self.assertRaisesRegex(ValueError, "conflicting_duplicate"):
            load_closed_ohlc_csv(path)

    def test_unclosed_bar_rejected(self):
        path = self.write([row(bar_closed="false")])
        with self.assertRaisesRegex(ValueError, "not_explicitly_closed"):
            load_closed_ohlc_csv(path)

    def test_unknown_or_reordered_header_rejected(self):
        path = self.write([row()], header=tuple(reversed(EXPECTED_FIELDS)))
        with self.assertRaisesRegex(ValueError, "exact_v2_schema"):
            load_closed_ohlc_csv(path)

    def test_naive_timestamp_rejected(self):
        path = self.write([row(bar_open_utc="2026-01-02T00:00:00")])
        with self.assertRaisesRegex(ValueError, "must_be_utc"):
            load_closed_ohlc_csv(path)

    def test_invalid_ohlc_rejected(self):
        path = self.write([row(high="1.0900")])
        with self.assertRaisesRegex(ValueError, "ohlc_high_invalid"):
            load_closed_ohlc_csv(path)

    def test_missing_identity_or_offset_evidence_rejected(self):
        for overrides, code in [
            ({"broker_server_id": ""}, "broker_server_id_invalid"),
            ({"terminal_instance_id": ""}, "terminal_instance_id_invalid"),
            ({"offset_evidence_ref": ""}, "offset_evidence_ref_required"),
        ]:
            with self.subTest(code=code):
                with self.assertRaisesRegex(ValueError, code):
                    load_closed_ohlc_csv(self.write([row(**overrides)]))

    def test_bar_outside_offset_validity_rejected(self):
        path = self.write([row(offset_valid_until_utc="2025-12-31T23:59:59Z")])
        with self.assertRaisesRegex(ValueError, "bar_outside_offset_validity"):
            load_closed_ohlc_csv(path)

    def test_offset_verification_after_capture_rejected(self):
        path = self.write([row(offset_verified_at_utc="2026-01-01T02:00:00Z")])
        with self.assertRaisesRegex(ValueError, "offset_verification_after_capture"):
            load_closed_ohlc_csv(path)

    def test_report_adapter_is_research_only_and_identity_labelled(self):
        rows = []
        for i in range(5):
            rows.append(row(
                bar_open_utc=f"2026-01-01T0{i}:00:00Z",
                captured_at_utc=f"2026-01-01T0{i+1}:00:00Z",
            ))
        path = self.write(rows)
        reports = build_reports_from_closed_ohlc_csv(
            path, as_of_utc="2026-01-01T06:00:00Z",
            max_candle_age_seconds=7200,
        )
        self.assertEqual(len(reports), 1)
        self.assertEqual(reports[0]["broker_server_id"], "BrokerA-Live01")
        self.assertEqual(reports[0]["identity_status"], "OPERATOR_ASSERTED_UNVERIFIED")
        self.assertEqual(reports[0]["trade_signal"], "NO_TRADE")
        self.assertFalse(reports[0]["execution_allowed"])


    def test_quality_audit_marks_unexplained_intraday_gap_without_filling(self):
        rows = [
            row(bar_open_utc="2026-01-01T00:00:00Z"),
            row(bar_open_utc="2026-01-01T03:00:00Z",
                captured_at_utc="2026-01-01T04:00:00Z"),
        ]
        path = self.write(rows)
        audit = audit_closed_ohlc_csv(
            path, as_of_utc="2026-01-01T05:00:00Z", max_candle_age_seconds=7200
        )
        self.assertEqual(audit["status"], "GAP_CANDIDATE")
        self.assertEqual(audit["gap_candidate_groups"], 1)
        self.assertEqual(audit["groups"][0]["gap_count"], 1)
        self.assertEqual(audit["auto_filled_gaps"], 0)

    def test_quality_audit_marks_stale_group(self):
        path = self.write([row()])
        audit = audit_closed_ohlc_csv(
            path, as_of_utc="2026-01-02T00:00:00Z", max_candle_age_seconds=60
        )
        self.assertEqual(audit["status"], "STALE")
        self.assertEqual(audit["stale_groups"], 1)

    def test_quality_audit_marks_future_bar(self):
        path = self.write([row()])
        audit = audit_closed_ohlc_csv(
            path, as_of_utc="2025-12-31T23:00:00Z", max_candle_age_seconds=7200
        )
        self.assertEqual(audit["status"], "FUTURE")
        self.assertEqual(audit["future_groups"], 1)

    def test_quality_audit_marks_conflicting_duplicate(self):
        path = self.write([row(), row(close="1.0995")])
        audit = audit_closed_ohlc_csv(
            path, as_of_utc="2026-01-01T02:00:00Z", max_candle_age_seconds=7200
        )
        self.assertEqual(audit["status"], "CONFLICTED")
        self.assertEqual(audit["conflicted_groups"], 1)

    def test_report_quality_is_gap_and_analysis_waits(self):
        rows = [
            row(bar_open_utc=f"2026-01-01T0{i}:00:00Z",
                captured_at_utc=f"2026-01-01T0{i+1}:00:00Z")
            for i in (0, 1, 3, 4, 5)
        ]
        path = self.write(rows)
        report = build_reports_from_closed_ohlc_csv(
            path, as_of_utc="2026-01-01T07:00:00Z",
            max_candle_age_seconds=7200,
        )[0]
        self.assertEqual(report["data_quality"], "GAP_CANDIDATE")
        self.assertEqual(report["analysis_state"], "WAIT_GAP_REVIEW")
        self.assertEqual(report["trade_signal"], "NO_TRADE")
        self.assertFalse(report["execution_allowed"])

    def test_volume_semantics_not_inferred(self):
        path = self.write([row(volume_kind="REAL_EXCHANGE_VOLUME")])
        with self.assertRaisesRegex(ValueError, "volume_semantics_invalid"):
            load_closed_ohlc_csv(path)

    def test_missing_interval_is_reported_as_candidate_without_fabrication(self):
        rows = [
            row(bar_open_utc=f"2026-01-01T0{i}:00:00Z",
                captured_at_utc=f"2026-01-01T0{i+1}:00:00Z")
            for i in (0, 1, 3, 4, 5)
        ]
        path = self.write(rows)
        reports = build_reports_from_closed_ohlc_csv(
            path, as_of_utc="2026-01-01T07:00:00Z",
            max_candle_age_seconds=7200,
        )
        self.assertEqual(reports[0]["data_quality"], "GAP_CANDIDATE")
        self.assertEqual(reports[0]["quality_audit"]["gap_count"], 1)
        self.assertEqual(reports[0]["quality_audit"]["gap_candidates"][0]["missing_interval_estimate"], 1)
        self.assertEqual(reports[0]["analysis_state"], "WAIT_GAP_REVIEW")
        self.assertEqual(reports[0]["trade_signal"], "NO_TRADE")
        self.assertFalse(reports[0]["execution_allowed"])

    def test_audit_summary_exposes_gap_and_never_fills_it(self):
        rows = [
            row(bar_open_utc=f"2026-01-01T0{i}:00:00Z",
                captured_at_utc=f"2026-01-01T0{i+1}:00:00Z")
            for i in (0, 2, 3, 4, 5)
        ]
        result = audit_closed_ohlc_csv(
            self.write(rows), as_of_utc="2026-01-01T07:00:00Z",
            max_candle_age_seconds=7200,
        )
        self.assertEqual(result["status"], "GAP_CANDIDATE")
        self.assertEqual(result["gap_candidate_groups"], 1)
        self.assertEqual(result["auto_filled_gaps"], 0)
        self.assertFalse(result["execution_allowed"])

    def test_conflicting_duplicate_audit_is_quarantined(self):
        result = audit_closed_ohlc_csv(
            self.write([row(), row(close="1.0995")]),
            as_of_utc="2026-01-01T02:00:00Z",
        )
        self.assertEqual(result["status"], "CONFLICTED")
        self.assertEqual(result["conflicted_groups"], 1)
        self.assertEqual(result["auto_filled_gaps"], 0)

    def test_stale_group_is_explicitly_waiting(self):
        rows = [
            row(bar_open_utc=f"2026-01-01T0{i}:00:00Z",
                captured_at_utc=f"2026-01-01T0{i+1}:00:00Z")
            for i in range(5)
        ]
        path = self.write(rows)
        reports = build_reports_from_closed_ohlc_csv(
            path, as_of_utc="2026-01-02T12:00:00Z",
            max_candle_age_seconds=7200,
        )
        self.assertEqual(reports[0]["data_quality"], "STALE")
        self.assertEqual(reports[0]["analysis_state"], "WAIT_STALE_OHLC")

    def test_conflicting_offset_evidence_windows_are_rejected(self):
        first = row(
            offset_valid_from_utc="2025-12-31T00:00:00Z",
            offset_valid_until_utc="2026-01-02T00:00:00Z",
        )
        second = row(
            bar_open_utc="2026-01-01T02:00:00Z",
            captured_at_utc="2026-01-01T03:00:00Z",
            server_utc_offset_seconds="3600",
            offset_evidence_ref="broker-docs/dst-transition-v4",
            offset_valid_from_utc="2026-01-01T01:00:00Z",
            offset_valid_until_utc="2026-01-03T00:00:00Z",
        )
        with self.assertRaisesRegex(ValueError, "offset_validity_overlap_conflict"):
            load_closed_ohlc_csv(self.write([first, second]))

    def test_non_overlapping_offset_evidence_windows_are_allowed(self):
        first = row(
            offset_valid_from_utc="2025-12-31T00:00:00Z",
            offset_valid_until_utc="2026-01-01T00:59:59Z",
        )
        second = row(
            bar_open_utc="2026-01-01T02:00:00Z",
            captured_at_utc="2026-01-01T03:00:00Z",
            server_utc_offset_seconds="3600",
            offset_evidence_ref="broker-docs/dst-transition-v4",
            offset_valid_from_utc="2026-01-01T01:00:00Z",
            offset_valid_until_utc="2026-01-03T00:00:00Z",
        )
        result = load_closed_ohlc_csv(self.write([first, second]))
        self.assertEqual(len(result), 1)
        self.assertEqual(len(next(iter(result.values()))), 2)

    def test_offset_validity_end_is_exclusive(self):
        path = self.write([row(offset_valid_until_utc="2026-01-01T00:00:00Z")])
        with self.assertRaisesRegex(ValueError, "bar_outside_offset_validity"):
            load_closed_ohlc_csv(path)

    def test_adjacent_offset_windows_allow_exact_transition_boundary(self):
        first = row(
            offset_valid_from_utc="2025-12-31T00:00:00Z",
            offset_valid_until_utc="2026-01-01T01:00:00Z",
        )
        second = row(
            bar_open_utc="2026-01-01T01:00:00Z",
            captured_at_utc="2026-01-01T02:00:00Z",
            server_utc_offset_seconds="3600",
            offset_evidence_ref="broker-docs/dst-transition-v4",
            offset_valid_from_utc="2026-01-01T01:00:00Z",
            offset_valid_until_utc="2026-01-03T00:00:00Z",
        )
        result = load_closed_ohlc_csv(self.write([first, second]))
        self.assertEqual(len(next(iter(result.values()))), 2)

    def test_offset_conflict_is_detected_across_symbols(self):
        first = row(symbol="EURUSD")
        second = row(
            symbol="GBPUSD",
            server_utc_offset_seconds="3600",
            offset_evidence_ref="broker-docs/contradictory-offset-v2",
        )
        with self.assertRaisesRegex(ValueError, "offset_validity_overlap_conflict"):
            load_closed_ohlc_csv(self.write([first, second]))


if __name__ == "__main__":
    unittest.main()
