import csv
import tempfile
import unittest
from pathlib import Path

from mgx.mt5_ohlc_ingest import EXPECTED_FIELDS, load_closed_ohlc_csv, build_reports_from_closed_ohlc_csv


def row(**overrides):
    data = {
        "schema_version": "1", "source": "MT5_TERMINAL", "symbol": "EURUSD",
        "timeframe": "H1", "bar_open_utc": "2026-01-01T00:00:00Z",
        "server_utc_offset_seconds": "0", "open": "1.1000", "high": "1.1020",
        "low": "1.0990", "close": "1.1010", "tick_volume": "120",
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

    def test_valid_rows_grouped_and_sorted(self):
        older = row()
        newer = row(bar_open_utc="2026-01-01T01:00:00Z",
                     captured_at_utc="2026-01-01T02:00:00Z")
        path = self.write([newer, older])
        result = load_closed_ohlc_csv(path)
        bars = result[("EURUSD", "H1")]
        self.assertEqual(len(bars), 2)
        self.assertEqual(bars[0]["timestamp_utc"], "2026-01-01T00:00:00Z")

    def test_exact_duplicates_are_idempotent(self):
        path = self.write([row(), row()])
        self.assertEqual(len(load_closed_ohlc_csv(path)[("EURUSD", "H1")]), 1)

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
        with self.assertRaisesRegex(ValueError, "exact_schema"):
            load_closed_ohlc_csv(path)

    def test_future_or_naive_timestamp_rejected(self):
        path = self.write([row(bar_open_utc="2026-01-02T00:00:00")])
        with self.assertRaisesRegex(ValueError, "must_be_utc"):
            load_closed_ohlc_csv(path)

    def test_invalid_ohlc_rejected(self):
        path = self.write([row(high="1.0900")])
        with self.assertRaisesRegex(ValueError, "ohlc_high_invalid"):
            load_closed_ohlc_csv(path)

    def test_report_adapter_is_research_only(self):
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
        self.assertEqual(reports[0]["trade_signal"], "NO_TRADE")
        self.assertFalse(reports[0]["execution_allowed"])

\n    def test_volume_semantics_not_inferred(self):
        path = self.write([row(volume_kind="REAL_EXCHANGE_VOLUME")])
        with self.assertRaisesRegex(ValueError, "volume_semantics_invalid"):
            load_closed_ohlc_csv(path)


if __name__ == "__main__":
    unittest.main()
