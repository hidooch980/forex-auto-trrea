from __future__ import annotations

import csv
import hashlib
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from mgx import mt5_ohlc_live_watch


FIELDS = [
    "schema_version", "source", "broker_server_id", "terminal_instance_id",
    "symbol", "timeframe", "bar_open_utc", "server_utc_offset_seconds",
    "offset_evidence_ref", "offset_verified_at_utc", "offset_valid_from_utc",
    "offset_valid_until_utc", "open", "high", "low", "close", "tick_volume",
    "volume_kind", "bar_closed", "captured_at_utc",
]


class LocalLiveClosedOhlcWatcherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.csv_path = self.root / "closed_ohlc.csv"
        self.output_path = self.root / "technical-report.json"

    def write_closed_bars(self):
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        rows = []
        for symbol, timeframe, minutes in (
            ("EURUSD", "M5", 5),
            ("EURUSD", "H1", 60),
            ("GBPUSD", "M15", 15),
        ):
            for index in range(8):
                stamp = now - timedelta(minutes=minutes * (8 - index))
                base = 1.1 + index * 0.0001 + (0.01 if symbol == "GBPUSD" else 0)
                open_price = base
                close_price = base + (0.00015 if index % 2 else -0.00005)
                rows.append({
                    "schema_version": "2",
                    "source": "MT5_TERMINAL",
                    "broker_server_id": "DemoBroker-Server01",
                    "terminal_instance_id": "terminal-12345678",
                    "symbol": symbol,
                    "timeframe": timeframe,
                    "bar_open_utc": stamp.isoformat().replace("+00:00", "Z"),
                    "server_utc_offset_seconds": "0",
                    "offset_evidence_ref": "demo-broker-server-time-docs",
                    "offset_verified_at_utc": (now - timedelta(days=1)).isoformat().replace("+00:00", "Z"),
                    "offset_valid_from_utc": (now - timedelta(days=1)).isoformat().replace("+00:00", "Z"),
                    "offset_valid_until_utc": (now + timedelta(days=1)).isoformat().replace("+00:00", "Z"),
                    "open": str(open_price),
                    "high": str(max(open_price, close_price) + 0.0002),
                    "low": str(min(open_price, close_price) - 0.0002),
                    "close": str(close_price),
                    "tick_volume": str(100 + index),
                    "volume_kind": "BROKER_TICK",
                    "bar_closed": "true",
                    "captured_at_utc": now.isoformat().replace("+00:00", "Z"),
                })
        with self.csv_path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)

    def test_partial_or_changing_snapshot_is_not_accepted(self):
        self.csv_path.write_bytes(b"header\npartial")
        self.assertIsNone(mt5_ohlc_live_watch._read_stable_snapshot(self.csv_path))
        with self.csv_path.open("ab") as stream:
            stream.write(b"\n")
        snapshot = mt5_ohlc_live_watch._read_stable_snapshot(self.csv_path)
        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot[0], b"header\npartial\n")
        self.assertEqual(len(snapshot[1]), 2)

    def test_live_closed_ohlc_watcher_builds_lines_patterns_and_mtf_bundle(self):
        self.write_closed_bars()
        argv = [
            "mgx-mt5-ohlc-live-watch",
            "--csv", str(self.csv_path),
            "--output", str(self.output_path),
            "--poll-seconds", "1",
            "--max-age-seconds", "7200",
        ]
        sleeps = 0

        def stop_after_first_report(_seconds):
            nonlocal sleeps
            sleeps += 1
            if sleeps >= 2:
                raise KeyboardInterrupt

        with patch.object(sys, "argv", argv), patch.object(
            mt5_ohlc_live_watch.time, "sleep", side_effect=stop_after_first_report
        ):
            self.assertEqual(mt5_ohlc_live_watch.main(), 0)

        report = json.loads(self.output_path.read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "LIVE_OHLC_ANALYSIS_AVAILABLE")
        self.assertEqual(report["report_count"], 3)
        self.assertEqual(report["summary"]["fresh_groups"], 3)
        self.assertTrue(all(x["broker_server_id"] == "DemoBroker-Server01" for x in report["reports"]))
        self.assertTrue(all(x["identity_status"] == "OPERATOR_ASSERTED_UNVERIFIED" for x in report["reports"]))
        self.assertTrue(report["multi_timeframe_candle_context"])
        self.assertIn("trendlines", report["reports"][0])
        self.assertIn("support_resistance_candidates", report["reports"][0])
        self.assertIn("candlestick_patterns", report["reports"][0])
        self.assertEqual(report["trade_signal"], "NO_TRADE")
        self.assertFalse(report["execution_allowed"])

    def test_gap_candidate_groups_are_counted_explicitly_not_as_valid(self):
        report = {
            "broker_server_id": "DemoBroker-Server01",
            "terminal_instance_id": "terminal-12345678",
            "identity_status": "OPERATOR_ASSERTED_UNVERIFIED",
            "symbol": "EURUSD",
            "timeframe": "M5",
            "data_quality": "GAP_CANDIDATE",
            "trendlines": [],
            "support_resistance_candidates": [],
            "candlestick_patterns": [],
            "candlestick_pattern_count": 0,
            "trade_signal": "NO_TRADE",
            "execution_allowed": False,
        }
        with patch.object(
            mt5_ohlc_live_watch,
            "build_reports_from_closed_ohlc_csv",
            return_value=[report],
        ):
            payload = mt5_ohlc_live_watch._bundle(
                self.csv_path,
                now_utc=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                max_age_seconds=7200,
            )
        self.assertEqual(payload["summary"]["valid_groups"], 0)
        self.assertEqual(payload["summary"]["gap_candidate_groups"], 1)
        self.assertEqual(payload["status"], "WAIT_DATA_QUALITY_REVIEW")
        self.assertFalse(payload["execution_allowed"])
        self.assertEqual(payload["trade_signal"], "NO_TRADE")

    def test_source_and_output_paths_must_not_collide(self):
        argv = [
            "mgx-mt5-ohlc-live-watch",
            "--csv", str(self.csv_path),
            "--output", str(self.csv_path),
        ]
        with patch.object(sys, "argv", argv):
            with self.assertRaises(SystemExit):
                mt5_ohlc_live_watch.main()


    def test_existing_csv_prefix_change_is_detected(self):
        self.csv_path.write_bytes(b"first,stable\\n")
        digest = hashlib.sha256(self.csv_path.read_bytes()).hexdigest()
        self.assertTrue(mt5_ohlc_live_watch._prefix_matches(
            self.csv_path, self.csv_path.stat().st_size, digest
        ))
        self.csv_path.write_bytes(b"other,bytes!\\n")
        self.assertFalse(mt5_ohlc_live_watch._prefix_matches(
            self.csv_path, len(b"first,stable\\n"), digest
        ))

    def test_atomic_output_is_valid_json(self):
        target = self.root / "nested" / "report.json"
        mt5_ohlc_live_watch._atomic_json(target, {"execution_allowed": False})
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")),
                         {"execution_allowed": False})


if __name__ == "__main__":
    unittest.main()
