"""Acceptance tests for the local MT5 quote watcher.

These tests exercise local file polling, checkpoint persistence, journal ingestion,
freshness reporting and graceful operator shutdown without network or trading.
"""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from mgx import live_report_watch
from mgx.phase3_runtime import Phase3Journal


FIELDS = [
    "schema_version", "source", "symbol", "calc_mode", "source_time_msc",
    "server_utc_offset_seconds", "received_utc", "bid", "ask", "last",
    "volume", "volume_real", "flags", "digits", "point", "tick_size",
    "quality", "capture_mode",
]


class LocalLiveReportWatchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.csv_path = self.root / "quotes.csv"
        self.journal_path = self.root / "journal.sqlite"
        self.report_path = self.root / "report.json"
        self.checkpoint_path = self.root / "checkpoint.json"

    def write_quote_csv(self):
        now = datetime.now(timezone.utc)
        row = {
            "schema_version": "2",
            "source": "MT5_TERMINAL",
            "symbol": "EURUSD",
            "calc_mode": "0",
            "source_time_msc": str(int(now.timestamp() * 1000)),
            "server_utc_offset_seconds": "0",
            "received_utc": now.isoformat().replace("+00:00", "Z"),
            "bid": "1.10000",
            "ask": "1.10010",
            "last": "0",
            "volume": "0",
            "volume_real": "0",
            "flags": "6",
            "digits": "5",
            "point": "0.00001",
            "tick_size": "0.00001",
            "quality": "VALID",
            "capture_mode": "ON_TICK",
        }
        with self.csv_path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerow(row)

    def test_checkpoint_defaults_and_round_trip(self):
        self.assertEqual(
            live_report_watch._read_checkpoint(self.checkpoint_path, self.csv_path),
            (0, 0, None),
        )
        live_report_watch._atomic_json(self.checkpoint_path, {
            "csv_path": str(self.csv_path),
            "next_line": 4,
            "last_size_bytes": 512,
            "file_identity": {"device": 1, "inode": 2},
        })
        self.assertEqual(
            live_report_watch._read_checkpoint(self.checkpoint_path, self.csv_path),
            (4, 512, {"device": 1, "inode": 2}),
        )

    def test_checkpoint_rejects_path_mismatch_and_invalid_offsets(self):
        live_report_watch._atomic_json(self.checkpoint_path, {
            "csv_path": str(self.root / "other.csv"),
            "next_line": 0,
            "last_size_bytes": 0,
        })
        with self.assertRaisesRegex(ValueError, "checkpoint_csv_path_mismatch"):
            live_report_watch._read_checkpoint(self.checkpoint_path, self.csv_path)

        live_report_watch._atomic_json(self.checkpoint_path, {
            "csv_path": str(self.csv_path),
            "next_line": True,
            "last_size_bytes": 0,
        })
        with self.assertRaisesRegex(ValueError, "checkpoint_fields_invalid"):
            live_report_watch._read_checkpoint(self.checkpoint_path, self.csv_path)


    def test_partial_csv_row_is_not_accepted_as_stable_snapshot(self):
        self.csv_path.write_bytes(b"schema_version,source\n2,MT5_TERMINAL")
        self.assertIsNone(live_report_watch._read_stable_csv_snapshot(self.csv_path))
        with self.csv_path.open("ab") as stream:
            stream.write(b"\n")
        snapshot = live_report_watch._read_stable_csv_snapshot(self.csv_path)
        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot[0], b"schema_version,source\n2,MT5_TERMINAL\n")
        self.assertIn("inode", snapshot[1])
        self.assertIn("device", snapshot[1])

    def test_output_paths_must_be_distinct(self):
        with self.assertRaisesRegex(ValueError, "output_path_collision:csv:report"):
            live_report_watch._validate_distinct_paths(
                self.csv_path, self.journal_path, self.csv_path, self.checkpoint_path
            )
        with self.assertRaisesRegex(ValueError, "output_path_collision:journal:checkpoint"):
            live_report_watch._validate_distinct_paths(
                self.csv_path, self.journal_path, self.report_path, self.journal_path
            )


    def test_checkpoint_rejects_invalid_file_identity(self):
        live_report_watch._atomic_json(self.checkpoint_path, {
            "csv_path": str(self.csv_path),
            "next_line": 0,
            "last_size_bytes": 0,
            "file_identity": {"device": -1, "inode": 2},
        })
        with self.assertRaisesRegex(ValueError, "checkpoint_file_identity_invalid"):
            live_report_watch._read_checkpoint(self.checkpoint_path, self.csv_path)

    def test_checkpoint_must_be_json_object(self):
        self.checkpoint_path.write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "checkpoint_object_required"):
            live_report_watch._read_checkpoint(self.checkpoint_path, self.csv_path)

    def test_local_watcher_ingests_quote_writes_report_and_stops_cleanly(self):
        self.write_quote_csv()
        Phase3Journal.create_new(self.journal_path)
        argv = [
            "mgx-live-report-watch",
            "--csv", str(self.csv_path),
            "--journal", str(self.journal_path),
            "--report", str(self.report_path),
            "--checkpoint", str(self.checkpoint_path),
            "--poll-seconds", "1",
            "--max-age-seconds", "60",
        ]
        sleeps = 0

        def stop_after_first_report(_seconds):
            nonlocal sleeps
            sleeps += 1
            if sleeps >= 2:
                raise KeyboardInterrupt

        with patch.object(sys, "argv", argv), patch.object(
            live_report_watch.time, "sleep", side_effect=stop_after_first_report
        ):
            self.assertEqual(live_report_watch.main(), 0)

        report = json.loads(self.report_path.read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "LIVE_QUOTES_AVAILABLE")
        self.assertEqual(report["summary"]["fresh_symbols"], 1)
        self.assertEqual(report["quotes"][0]["symbol"], "EURUSD")
        self.assertFalse(report["execution_allowed"])
        checkpoint = json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
        self.assertGreaterEqual(checkpoint["next_line"], 1)
        self.assertIn("device", checkpoint["file_identity"])
        self.assertIn("inode", checkpoint["file_identity"])
        journal = Phase3Journal(self.journal_path)
        self.assertTrue(journal.verify())
        self.assertEqual(journal.count, 1)


if __name__ == "__main__":
    unittest.main()
