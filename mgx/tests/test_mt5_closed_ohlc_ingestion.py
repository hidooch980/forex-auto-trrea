import unittest

from mgx.data_pipeline.mt5_closed_ohlc import parse_mt5_closed_ohlc_v2


def row(**overrides):
    value = {
        "schema_version": "2",
        "source": "MT5_TERMINAL",
        "broker_server_id": "BROKER-LIVE-01",
        "terminal_instance_id": "terminal-12345678",
        "symbol": "EURUSD",
        "timeframe": "H1",
        "bar_open_utc": "2026-12-10T10:00:00Z",
        "server_utc_offset_seconds": "7200",
        "offset_evidence_ref": "operator-evidence-2026-12-10",
        "offset_verified_at_utc": "2026-12-10T09:00:00Z",
        "offset_valid_from_utc": "2026-12-10T00:00:00Z",
        "offset_valid_until_utc": "2026-12-11T00:00:00Z",
        "open": "1.0800",
        "high": "1.0850",
        "low": "1.0780",
        "close": "1.0830",
        "tick_volume": "120",
        "volume_kind": "BROKER_TICK",
        "bar_closed": "true",
        "captured_at_utc": "2026-12-10T11:00:05Z",
    }
    value.update(overrides)
    return value


AS_OF = "2026-12-10T11:01:00Z"


class Mt5ClosedOhlcIngestionTests(unittest.TestCase):
    def test_valid_v2_row_normalizes_to_closed_bar(self):
        result = parse_mt5_closed_ohlc_v2(
            [row()], expected_symbol="EURUSD",
            expected_timeframe="H1", as_of_utc=AS_OF,
        )
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["close"], 1.083)
        self.assertEqual(result[0]["tick_volume"], 120)
        self.assertIs(result[0]["bar_closed"], True)

    def test_rejects_empty_batch(self):
        with self.assertRaisesRegex(ValueError, "closed_ohlc_batch_empty"):
            parse_mt5_closed_ohlc_v2(
                [], expected_symbol="EURUSD",
                expected_timeframe="H1", as_of_utc=AS_OF,
            )

    def test_rejects_unclosed_bar(self):
        with self.assertRaisesRegex(ValueError, "not_explicitly_closed"):
            parse_mt5_closed_ohlc_v2(
                [row(bar_closed="false")], expected_symbol="EURUSD",
                expected_timeframe="H1", as_of_utc=AS_OF,
            )

    def test_rejects_symbol_scope_mismatch(self):
        with self.assertRaisesRegex(ValueError, "instrument_scope_mismatch"):
            parse_mt5_closed_ohlc_v2(
                [row()], expected_symbol="GBPUSD",
                expected_timeframe="H1", as_of_utc=AS_OF,
            )

    def test_rejects_capture_before_bar_close(self):
        with self.assertRaisesRegex(ValueError, "capture_time_invalid"):
            parse_mt5_closed_ohlc_v2(
                [row(captured_at_utc="2026-12-10T10:59:59Z")],
                expected_symbol="EURUSD", expected_timeframe="H1",
                as_of_utc=AS_OF,
            )

    def test_rejects_invalid_offset_evidence_window(self):
        with self.assertRaisesRegex(ValueError, "offset_evidence_outside"):
            parse_mt5_closed_ohlc_v2(
                [row(offset_valid_until_utc="2026-12-10T10:30:00Z")],
                expected_symbol="EURUSD", expected_timeframe="H1",
                as_of_utc=AS_OF,
            )

    def test_rejects_invalid_ohlc_relationship(self):
        with self.assertRaisesRegex(ValueError, "ohlc_relationship_invalid"):
            parse_mt5_closed_ohlc_v2(
                [row(high="1.0790")], expected_symbol="EURUSD",
                expected_timeframe="H1", as_of_utc=AS_OF,
            )

    def test_rejects_mixed_terminal_provenance(self):
        with self.assertRaisesRegex(ValueError, "mixed_provenance"):
            parse_mt5_closed_ohlc_v2(
                [row(), row(
                    bar_open_utc="2026-12-10T11:00:00Z",
                    captured_at_utc="2026-12-10T12:00:05Z",
                    terminal_instance_id="terminal-87654321",
                )],
                expected_symbol="EURUSD", expected_timeframe="H1",
                as_of_utc="2026-12-10T12:01:00Z",
            )

    def test_rejects_unknown_fields(self):
        with self.assertRaisesRegex(ValueError, "schema_fields_invalid"):
            parse_mt5_closed_ohlc_v2(
                [row(unreviewed_field="must-not-be-ignored")],
                expected_symbol="EURUSD", expected_timeframe="H1",
                as_of_utc=AS_OF,
            )


if __name__ == "__main__":
    unittest.main()
