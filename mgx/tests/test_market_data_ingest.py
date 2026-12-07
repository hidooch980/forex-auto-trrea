import csv
import math
from pathlib import Path
import tempfile
import unittest

from mgx.market_data_ingest import ingest_mt5_csv
from mgx.phase3_runtime import Phase3Journal


FIELDS = [
    "schema_version", "source", "broker_server", "symbol", "calc_mode",
    "source_time_msc", "server_utc_offset_seconds", "received_utc", "bid", "ask", "last", "volume",
    "volume_real", "flags", "digits", "point", "tick_size", "quality",
    "capture_mode",
]


def row(**overrides):
    data = {
        "schema_version": "2", "source": "MT5_TERMINAL",
        "broker_server": "Demo-Server", "symbol": "EURUSD", "calc_mode": "0",
        "source_time_msc": "1796385600000", "server_utc_offset_seconds": "0", "received_utc": "2026-12-04T12:00:00Z",
        "bid": "1.10000", "ask": "1.10010", "last": "0", "volume": "0",
        "volume_real": "0", "flags": "6", "digits": "5", "point": "0.00001",
        "tick_size": "0.00001", "quality": "VALID", "capture_mode": "ON_TICK",
    }
    data.update(overrides)
    return data


class MarketDataIngestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.csv_path = Path(self.temp.name) / "quotes.csv"
        self.journal = Phase3Journal.create_new(Path(self.temp.name) / "journal.sqlite")

    def write_rows(self, rows, fields=FIELDS):
        with self.csv_path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)

    def test_valid_quote_is_normalized_and_journaled(self):
        self.write_rows([row()])
        result = ingest_mt5_csv(self.csv_path, self.journal)
        self.assertEqual(result.quotes_accepted, 1)
        self.assertEqual(result.rows_rejected, 0)
        event = self.journal.list_events()[0]
        self.assertEqual(event.event_type, "market_data_quote")
        self.assertEqual(event.payload["symbol"], "EURUSD")
        self.assertAlmostEqual(event.payload["mid_derived"], 1.10005)
        self.assertEqual(event.payload["volume_semantics"],
                         "source_value_only_not_assumed_exchange_volume")
        self.assertTrue(self.journal.verify())

    def test_midpoint_derivation_does_not_overflow_for_large_finite_quotes(self):
        self.write_rows([row(bid="1e308", ask="1.1e308")])
        result = ingest_mt5_csv(self.csv_path, self.journal)
        self.assertEqual(result.quotes_accepted, 1)
        event = self.journal.list_events()[0]
        self.assertTrue(math.isfinite(event.payload["mid_derived"]))
        self.assertAlmostEqual(event.payload["mid_derived"] / 1e308, 1.05)

    def test_broker_server_timestamp_is_normalized_to_utc_before_future_check(self):
        # The broker clock is UTC+3. The server timestamp is 15:00 while the
        # corresponding UTC timestamp is 12:00, matching received_utc.
        self.write_rows([row(
            source_time_msc="1796396400000",
            server_utc_offset_seconds="10800",
            received_utc="2026-12-04T12:00:00Z",
        )])
        result = ingest_mt5_csv(self.csv_path, self.journal)
        self.assertEqual(result.quotes_accepted, 1)
        event = self.journal.list_events()[0]
        self.assertEqual(event.payload["source_time_utc"], "2026-12-04T12:00:00Z")
        self.assertEqual(event.payload["source_time_server_utc_offset_seconds"], 10800)

    def test_broker_server_offset_out_of_range_is_rejected(self):
        self.write_rows([row(server_utc_offset_seconds="90000")])
        result = ingest_mt5_csv(self.csv_path, self.journal)
        self.assertEqual(result.rows_rejected, 1)
        self.assertIn("server_utc_offset_out_of_range", result.rejection_reasons)

    def test_forex_no_leverage_calc_mode_is_accepted(self):
        self.write_rows([row(calc_mode="1")])
        result = ingest_mt5_csv(self.csv_path, self.journal)
        self.assertEqual(result.quotes_accepted, 1)

    def test_timer_sampled_quote_is_normalized_and_journaled(self):
        self.write_rows([row(capture_mode="POLL_LATEST")])
        result = ingest_mt5_csv(self.csv_path, self.journal)
        self.assertEqual(result.quotes_accepted, 1)
        self.assertEqual(result.rows_rejected, 0)
        event = self.journal.list_events()[0]
        self.assertEqual(event.event_type, "market_data_quote")
        self.assertEqual(event.payload["capture_mode"], "POLL_LATEST")

    def test_privacy_minimized_collector_schema_without_broker_identity_is_accepted(self):
        data = row()
        data.pop("broker_server")
        fields = [field for field in FIELDS if field != "broker_server"]
        self.write_rows([data], fields=fields)
        result = ingest_mt5_csv(self.csv_path, self.journal)
        self.assertEqual(result.quotes_accepted, 1)
        event = self.journal.list_events()[0]
        self.assertEqual(event.subject_id, "MT5_TERMINAL:EURUSD")
        self.assertEqual(event.payload["broker_server"], "")

    def test_replay_is_idempotent(self):
        self.write_rows([row()])
        ingest_mt5_csv(self.csv_path, self.journal)
        ingest_mt5_csv(self.csv_path, self.journal)
        self.assertEqual(self.journal.count, 1)

    def test_invalid_crossed_quote_is_quarantined_in_journal(self):
        self.write_rows([row(ask="1.09900")])
        result = ingest_mt5_csv(self.csv_path, self.journal)
        self.assertEqual(result.quotes_accepted, 0)
        self.assertEqual(result.rows_rejected, 1)
        event = self.journal.list_events()[0]
        self.assertEqual(event.event_type, "market_data_rejected")
        self.assertEqual(event.payload["reason"], "crossed_quote")

    def test_future_timestamp_is_rejected(self):
        self.write_rows([row(source_time_msc="1893456000000")])
        result = ingest_mt5_csv(self.csv_path, self.journal)
        self.assertEqual(result.rows_rejected, 1)
        self.assertIn("source_timestamp_too_far_in_future", result.rejection_reasons)

    def test_bounded_checkpointed_read(self):
        self.write_rows([row(symbol="EURUSD"), row(symbol="GBPUSD"), row(symbol="USDJPY")])
        first = ingest_mt5_csv(self.csv_path, self.journal, max_rows=2)
        second = ingest_mt5_csv(self.csv_path, self.journal, after_line=first.next_line, max_rows=2)
        self.assertEqual(first.rows_seen, 2)
        self.assertEqual(second.rows_seen, 1)
        self.assertEqual(self.journal.count, 3)

    def test_untrusted_schema_source_and_capture_mode_are_rejected(self):
        for overrides, expected in (
            ({"schema_version": "1"}, "unsupported_mt5_csv_schema_version"),
            ({"schema_version": "3"}, "unsupported_mt5_csv_schema_version"),
            ({"source": "USER_SUPPLIED"}, "untrusted_mt5_csv_source_label"),
            ({"capture_mode": "TIMER"}, "unsupported_mt5_capture_mode"),
            ({"symbol": "EUR/USD"}, "instrument_symbol_invalid"),
            ({"calc_mode": "2"}, "calc_mode_not_forex"),
            ({"calc_mode": "6"}, "calc_mode_not_forex"),
            ({"calc_mode": "999"}, "calc_mode_not_forex"),
            ({"flags": "-1"}, "tick_flags_out_of_range"),
            ({"broker_server": "=HYPERLINK(\"https://example.invalid\")"}, "broker_server_identity_invalid"),
            ({"broker_server": "Demo-Server\\nInjected"}, "broker_server_identity_invalid"),
        ):
            with self.subTest(overrides=overrides):
                self.write_rows([row(**overrides)])
                result = ingest_mt5_csv(self.csv_path, self.journal)
                self.assertEqual(result.rows_rejected, 1)
                self.assertIn(expected, result.rejection_reasons)

    def test_unknown_sensitive_columns_are_rejected_before_ingest(self):
        data = row()
        data["account_balance"] = "987654.32"
        fields = FIELDS + ["account_balance"]
        self.write_rows([data], fields=fields)
        with self.assertRaisesRegex(ValueError, "mt5_csv_header_contains_unsupported_fields"):
            ingest_mt5_csv(self.csv_path, self.journal)
        self.assertEqual(self.journal.count, 0)

    def test_rejected_rows_do_not_persist_raw_input_values(self):
        self.write_rows([row(ask="1.09900")])
        result = ingest_mt5_csv(self.csv_path, self.journal)
        self.assertEqual(result.rows_rejected, 1)
        payload = self.journal.list_events()[0].payload
        self.assertNotIn("raw_row", payload)
        self.assertNotIn("1.09900", repr(payload))
        self.assertEqual(payload["reason"], "crossed_quote")

    def test_duplicate_csv_headers_are_rejected(self):
        fields = FIELDS + ["symbol"]
        self.write_rows([row()], fields=fields)
        with self.assertRaisesRegex(ValueError, "mt5_csv_header_duplicate_fields"):
            ingest_mt5_csv(self.csv_path, self.journal)
        self.assertEqual(self.journal.count, 0)

    def test_rejected_row_identity_fields_are_not_persisted(self):
        hostile = row(symbol="=HYPERLINK(\"https://evil.invalid\")", broker_server="=CMD()")
        self.write_rows([hostile])
        result = ingest_mt5_csv(self.csv_path, self.journal)
        self.assertEqual(result.rows_rejected, 1)
        event = self.journal.list_events()[0]
        self.assertEqual(event.subject_id, "MT5_TERMINAL:REJECTED")
        self.assertEqual(set(event.payload), {"reason", "raw_row_hash"})
        self.assertNotIn("evil.invalid", repr(event.payload))
        self.assertNotIn("CMD", repr(event.payload))

    def test_extra_csv_cells_are_rejected_and_not_journaled_as_quotes(self):
        with self.csv_path.open("w", newline="", encoding="utf-8") as stream:
            stream.write(",".join(FIELDS) + "\n")
            stream.write(",".join(row().get(field, "") for field in FIELDS) + ",SECRET\\n")
        result = ingest_mt5_csv(self.csv_path, self.journal)
        self.assertEqual(result.quotes_accepted, 0)
        self.assertEqual(result.rows_rejected, 1)
        event = self.journal.list_events()[0]
        self.assertEqual(event.payload["reason"], "mt5_csv_row_shape_invalid")
        self.assertNotIn("SECRET", repr(event.payload))

    def test_missing_csv_cells_are_rejected(self):
        data = row()
        with self.csv_path.open("w", newline="", encoding="utf-8") as stream:
            stream.write(",".join(FIELDS) + "\n")
            stream.write(",".join(data.get(field, "") for field in FIELDS[:-1]) + "\n")
        result = ingest_mt5_csv(self.csv_path, self.journal)
        self.assertEqual(result.quotes_accepted, 0)
        self.assertEqual(result.rows_rejected, 1)
        self.assertEqual(self.journal.list_events()[0].payload["reason"], "mt5_csv_row_shape_invalid")

    def test_bad_receive_time_is_not_journaled_as_quote(self):
        self.write_rows([row(received_utc="not-a-time")])
        result = ingest_mt5_csv(self.csv_path, self.journal)
        self.assertEqual(result.rows_rejected, 1)
        self.assertEqual(self.journal.count, 0)


if __name__ == "__main__":
    unittest.main()
